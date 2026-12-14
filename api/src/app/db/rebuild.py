"""Rebuilding an order's children from another of its invoices (M2c-1 spec 7.8 and 7.11).

When the order's source invoice is deleted, the next source is chosen among the order's other
invoices by the ingest ranking (``source_rank``: combined over other kinds, parsed over
needs_review, ties keep the earliest), and the children are written again from it:

- from its snapshot, replayed through the parser (M2 design 7.2), read here; or
- from its PDF while it is held, which the API decrypts and parses in the sandbox outside any
  transaction (``app.api.invoice_deletion``).

The caller then applies the rebuild in one transaction (``rebuild_order``) after re-checking,
under the profile and order locks, that the order is as it was when the source was chosen
(``read_order_state``). M2c-2's re-parse reuses the same helpers.

Snapshot and ``pdf_held_until`` reads run as ``fsa_api`` with an explicit ``user_id`` predicate
(global constraints). Nothing here logs: order contents are the user's personal data.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import LiteralString

from app.crypto.envelope import InvoiceBlob, invoice_aad, open_sealed
from app.crypto.keys import UserKey
from app.db.merchants import upsert_invoice_merchant
from app.db.order_children import (
    OrderFacts,
    delete_children,
    order_facts,
    order_fields,
    recompute_order_totals,
    source_rank,
    take_source_fields,
    write_children,
)
from app.db.pool import Conn, require_read_committed_transaction
from app.parsers.document import ExtractedDocument
from app.parsers.models import ParsedInvoice
from app.parsers.pipeline import parse_document
from app.parsers.registry import default_registry

__all__ = [
    "Candidate",
    "OrderState",
    "fits_order",
    "read_order_state",
    "rebuild_candidates",
    "rebuild_order",
    "replay_snapshot",
]


@dataclass(frozen=True)
class OrderState:
    """What a rebuild decision depends on: the order and each of its invoices' (id, status,
    ``uploaded_at``). An upload that adds or re-claims an invoice of the order changes it."""

    order_id: uuid.UUID
    external_order_id: str
    invoices: frozenset[tuple[uuid.UUID, str, datetime]]


@dataclass(frozen=True)
class Candidate:
    """An invoice the order can be rebuilt from: it has a snapshot, or a held PDF
    (``pdf_path``, set only while the PDF is held)."""

    invoice_id: uuid.UUID
    has_snapshot: bool
    pdf_path: str | None


_ORDER_STATE: LiteralString = """
select o.external_order_id, i.id, i.status::text, i.uploaded_at
from public.orders o
left join public.invoices i on i.order_id = o.id and i.user_id = o.user_id
where o.id = %(order_id)s and o.user_id = %(user_id)s
"""


def read_order_state(conn: Conn, user_id: uuid.UUID, order_id: uuid.UUID) -> OrderState | None:
    """The order's state, or None when the user has no such order."""
    rows = conn.execute(_ORDER_STATE, {"order_id": order_id, "user_id": user_id}).fetchall()
    if not rows:
        return None
    invoices = frozenset(
        (invoice_id, status, uploaded_at)
        for (_, invoice_id, status, uploaded_at) in rows
        if invoice_id is not None
    )
    return OrderState(order_id, rows[0][0], invoices)


# Oldest first, so the stable sort by rank below keeps the earliest of equals first.
_CANDIDATES: LiteralString = """
select i.id, i.doc_kind::text, i.status::text, s.invoice_id is not null,
  case when public.pdf_held_until(i.id, i.user_id, %(now)s) is not null then i.storage_path end
from public.invoices i
left join public.invoice_snapshots s on s.invoice_id = i.id and s.user_id = i.user_id
where i.order_id = %(order_id)s and i.user_id = %(user_id)s and i.id <> %(excluding)s
  and i.status in ('parsed', 'needs_review')
order by i.created_at, i.id
"""


def rebuild_candidates(
    conn: Conn, user_id: uuid.UUID, state: OrderState, excluding: uuid.UUID, now: datetime
) -> list[Candidate]:
    """The order's parsed and needs-review invoices other than ``excluding`` that have a
    snapshot or a PDF held at ``now``, best source first (``source_rank``, then the earliest
    created, then by id)."""
    params = {
        "order_id": state.order_id,
        "user_id": user_id,
        "excluding": excluding,
        "now": now,
    }
    rows = conn.execute(_CANDIDATES, params).fetchall()
    usable = [row for row in rows if row[3] or row[4] is not None]
    # sorted is stable with reverse=True too: equals keep their oldest-first order.
    best_first = sorted(usable, key=lambda row: source_rank(row[1], row[2]), reverse=True)
    return [Candidate(row[0], bool(row[3]), row[4]) for row in best_first]


_SNAPSHOT: LiteralString = """
select ciphertext from public.invoice_snapshots where invoice_id = %s and user_id = %s
"""


def replay_snapshot(
    conn: Conn, user_id: uuid.UUID, invoice_id: uuid.UUID, key: UserKey
) -> ParsedInvoice | None:
    """The invoice its stored snapshot parses to today, or None when it has no snapshot (any
    more) or the parse fails. Raises ``DecryptError`` if the snapshot does not open under
    ``key``, and ``SnapshotFormatError`` if it is not a known snapshot format."""
    row = conn.execute(_SNAPSHOT, (invoice_id, user_id)).fetchone()
    if row is None:
        return None
    aad = invoice_aad(InvoiceBlob.SNAPSHOT, invoice_id, user_id, key.dek_id)
    document = ExtractedDocument.from_json(open_sealed(key.dek, row[0], aad).decode())
    return parse_document(document, default_registry()).invoice


def _source_facts(invoice: ParsedInvoice, state: OrderState) -> OrderFacts | None:
    """The invoice's order fields if it can be the order's source: it names the order's ID
    and has every field an order needs; None otherwise."""
    facts = order_facts(invoice)
    if facts is None or facts.external_order_id != state.external_order_id:
        return None
    return facts


def fits_order(invoice: ParsedInvoice, state: OrderState) -> bool:
    """True if the invoice can be the order's source (see ``_source_facts``)."""
    return _source_facts(invoice, state) is not None


def rebuild_order(
    conn: Conn,
    *,
    user_id: uuid.UUID,
    state: OrderState,
    source_id: uuid.UUID,
    invoice: ParsedInvoice,
) -> None:
    """Makes ``source_id`` (an invoice of the order, parsed to ``invoice``) the order's source,
    in the caller's READ COMMITTED transaction, which must hold the profile and order locks:
    the old children go, the source's children are written, the order takes every field from
    it (``corrected_at`` is cleared) and its totals are recomputed. ``invoice`` must fit the
    order (``fits_order``); otherwise ``ValueError``."""
    require_read_committed_transaction(conn, "rebuild_order")
    facts = _source_facts(invoice, state)
    if facts is None:
        raise ValueError("the invoice cannot be this order's source")
    merchant_id = upsert_invoice_merchant(conn, invoice, user_id)
    fields = order_fields(user_id, invoice, facts, merchant_id)
    order_id = state.order_id
    delete_children(conn, order_id, user_id)
    write_children(conn, order_id=order_id, user_id=user_id, invoice_id=source_id, invoice=invoice)
    take_source_fields(conn, fields | {"order_id": order_id}, keep_known_merchant=False)
    recompute_order_totals(conn, order_id, user_id)
