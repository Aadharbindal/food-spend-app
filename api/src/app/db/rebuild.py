"""Rebuilding an order's children from another of its invoices (M2c-1 spec 7.8 and 7.11).

When the source invoice of a part of the order (``OrderPart``) is deleted, the next source is
chosen among the part's other invoices by the ingest ranking (``source_rank``, ties keep the
earliest), and the part's children are
written again from it:

- from its snapshot, replayed through the parser (M2 design 7.2), read here; or
- from its PDF while it is held, which the API decrypts and parses in the sandbox outside any
  transaction (``app.api.invoice_deletion``).

Deleting an invoice about the whole order (``covers_order``) does this for every part. With no
other invoice of the part, its lines go and the order keeps its other parts
(``remove_part``).

The caller then applies the rebuild in one transaction (``rebuild_order``) after re-checking,
under the profile and order locks, that the order is as it was when the source was chosen
(``read_order_state``). M2c-2's re-parse (``app.db.reparse``) reuses the same helpers.

Snapshot and ``pdf_held_until`` reads run as ``fsa_api`` with an explicit ``user_id`` predicate
(global constraints). Nothing here logs: order contents are the user's personal data.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import LiteralString

from app.crypto.envelope import InvoiceBlob
from app.crypto.keys import UserKey, open_invoice_blob
from app.db.conflicts import conflict_checked, read_source_fields, review_confidence, review_status
from app.db.merchants import find_invoice_merchant, upsert_invoice_merchant
from app.db.order_children import (
    OrderFacts,
    OrderPart,
    clear_corrected,
    clear_merchant,
    covers_order,
    current_sources,
    delete_children,
    order_facts,
    order_fields,
    part_of,
    parts_billed,
    source_rank,
    summarise_order,
    take_source_fields,
    write_children,
)
from app.db.pool import Conn, require_read_committed_transaction
from app.parsers.document import ExtractedDocument
from app.parsers.models import FileKind, ParsedInvoice, ReviewReason
from app.parsers.pipeline import parse_document
from app.parsers.registry import default_registry

__all__ = [
    "Candidate",
    "NextSource",
    "OrderState",
    "SnapshotReplayFailed",
    "fits_order",
    "read_order_state",
    "rebuild_candidates",
    "remove_part",
    "recheck_against_source",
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
    """An invoice its ``part`` of the order can be rebuilt from: it has a snapshot, or a held file
    (``pdf_path``, set only while it is held; ``file_kind`` says how to read it).
    ``comparable`` says whether its own parse was ``parsed`` (it is, or only the conflict check
    flagged it), so the conflict check applies to it when another invoice becomes the source."""

    invoice_id: uuid.UUID
    has_snapshot: bool
    pdf_path: str | None
    comparable: bool
    part: OrderPart
    file_kind: FileKind


@dataclass(frozen=True)
class NextSource:
    """A rebuild of one part: the new source invoice and what it parses to today, and the part's
    other comparable invoices (``Candidate.comparable``) with what they parse to, to check against
    the new source. Every invoice here fits the order (``fits_order``)."""

    source_id: uuid.UUID
    invoice: ParsedInvoice
    peers: tuple[tuple[uuid.UUID, ParsedInvoice], ...]


class SnapshotReplayFailed(Exception):
    """A stored snapshot no longer parses to an invoice (a parser regression, most likely)."""

    def __init__(self) -> None:
        super().__init__("a stored snapshot did not parse to an invoice")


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
  case when public.pdf_held_until(i.id, i.user_id, %(now)s) is not null then i.storage_path end,
  i.status = 'parsed' or i.review_reasons = %(conflict_only)s::public.review_reason[],
  i.file_kind::text
from public.invoices i
left join public.invoice_snapshots s on s.invoice_id = i.id and s.user_id = i.user_id
where i.order_id = %(order_id)s and i.user_id = %(user_id)s
  and (%(excluding)s::uuid is null or i.id <> %(excluding)s::uuid)
  and i.status in ('parsed', 'needs_review')
order by i.created_at, i.id
"""


def rebuild_candidates(
    conn: Conn,
    user_id: uuid.UUID,
    state: OrderState,
    excluding: uuid.UUID | None,
    now: datetime,
    part: OrderPart | None = None,
) -> list[Candidate]:
    """The order's parsed and needs-review invoices (other than ``excluding``, if given) that
    have a snapshot or a PDF held at ``now``, best source first (``source_rank``, then the
    earliest created, then by id); only those of ``part``, if given."""
    params = {
        "order_id": state.order_id,
        "user_id": user_id,
        "excluding": excluding,
        "now": now,
        "conflict_only": [ReviewReason.CONFLICTING_INVOICE.value],
    }
    rows = conn.execute(_CANDIDATES, params).fetchall()
    usable = [row for row in rows if row[3] or row[4] is not None]
    # sorted is stable with reverse=True too: equals keep their oldest-first order.
    best_first = sorted(usable, key=lambda row: source_rank(row[1], row[2]), reverse=True)
    candidates = [
        Candidate(row[0], bool(row[3]), row[4], bool(row[5]), part_of(row[1]), FileKind(row[6]))
        for row in best_first
    ]
    return [c for c in candidates if part is None or c.part is part]


_SNAPSHOT: LiteralString = """
select ciphertext from public.invoice_snapshots where invoice_id = %s and user_id = %s
"""


def replay_snapshot(
    conn: Conn, user_id: uuid.UUID, invoice_id: uuid.UUID, key: UserKey
) -> ParsedInvoice | None:
    """The invoice its stored snapshot parses to today, or None when it has no snapshot (any
    more). A snapshot that exists but no longer parses raises: ``DecryptError`` if it does not
    open under ``key``, ``SnapshotFormatError`` if it is not a known snapshot format and
    ``SnapshotReplayFailed`` if the parse fails. None of these may count as "cannot rebuild":
    that would delete the order over a fault."""
    row = conn.execute(_SNAPSHOT, (invoice_id, user_id)).fetchone()
    if row is None:
        return None
    plaintext = open_invoice_blob(key, InvoiceBlob.SNAPSHOT, invoice_id, user_id, row[0])
    document = ExtractedDocument.from_json(plaintext.decode())
    invoice = parse_document(document, default_registry()).invoice
    if invoice is None:
        raise SnapshotReplayFailed
    return invoice


def _source_facts(invoice: ParsedInvoice, state: OrderState) -> OrderFacts | None:
    """The invoice's order fields if it can be the order's source: it names the order's ID
    and has every field an order needs; None otherwise."""
    facts = order_facts(invoice)
    if facts is None or facts.external_order_id != state.external_order_id:
        return None
    return facts


def fits_order(invoice: ParsedInvoice, state: OrderState, part: OrderPart) -> bool:
    """True if the invoice can be the source of the order's ``part``: it bills that part (see also
    ``_source_facts``)."""
    return part_of(invoice.doc_kind) is part and _source_facts(invoice, state) is not None


def rebuild_order(
    conn: Conn,
    *,
    user_id: uuid.UUID,
    state: OrderState,
    source: NextSource,
) -> None:
    """Makes ``source.source_id`` the source of the parts of the order it bills, in the caller's
    READ COMMITTED transaction, which must hold the profile and order locks:

    - the parts' old children go and the source's are written; for the main part the order takes
      every field from it (from one about the whole order, which may print less of the merchant than
      a bill, every field it prints). ``corrected_at`` is cleared unless another part's lines,
      which the user may have corrected, stay. The order is summarised again (``summarise_order``);
    - the source's row takes its fresh parse's status, review reasons and confidence (never
      ``conflicting_invoice``: it is the order's source now);
    - each peer is checked against the new source as ingest would check it: it is flagged
      ``conflicting_invoice`` (or cleared) to match.

    Every invoice in ``source`` must fit the order (``fits_order``); otherwise ``ValueError``."""
    require_read_committed_transaction(conn, "rebuild_order")
    invoice = source.invoice
    facts = _fitting_facts(invoice, state)
    peers = [(peer_id, peer, _fitting_facts(peer, state)) for peer_id, peer in source.peers]
    merchant_id = upsert_invoice_merchant(conn, invoice, user_id)
    fields = order_fields(user_id, invoice, facts, merchant_id)
    order_id = state.order_id
    part = part_of(invoice.doc_kind)
    delete_children(conn, order_id, user_id, parts_billed(invoice.doc_kind))
    if not current_sources(conn, user_id, order_id):
        clear_corrected(conn, order_id, user_id)
    write_children(
        conn, order_id=order_id, user_id=user_id, invoice_id=source.source_id, invoice=invoice
    )
    if part is OrderPart.MAIN:
        keep = covers_order(invoice.doc_kind)
        take_source_fields(conn, fields | {"order_id": order_id}, keep_known_merchant=keep)
    summarise_order(conn, order_id, user_id)
    _recheck_reviews(conn, user_id, order_id, source, peers)


def remove_part(conn: Conn, user_id: uuid.UUID, order_id: uuid.UUID, part: OrderPart) -> None:
    """Takes a part whose last usable invoice is being deleted out of the order, which keeps its
    other parts (it must have one), in the caller's transaction, under the order's lock. Without
    the food's bill the order has no restaurant; it keeps its date."""
    delete_children(conn, order_id, user_id, (part,))
    if part is OrderPart.MAIN:
        clear_merchant(conn, order_id, user_id)
    summarise_order(conn, order_id, user_id)


_SET_REVIEW: LiteralString = """
update public.invoices set
  status = %(status)s,
  review_reasons = %(review_reasons)s::public.review_reason[],
  confidence = %(confidence)s
where id = %(invoice_id)s and user_id = %(user_id)s
"""


def _fitting_facts(invoice: ParsedInvoice, state: OrderState) -> OrderFacts:
    facts = _source_facts(invoice, state)
    if facts is None:
        raise ValueError("an invoice cannot be part of this order's rebuild")
    return facts


def _recheck_reviews(
    conn: Conn,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
    source: NextSource,
    peers: list[tuple[uuid.UUID, ParsedInvoice, OrderFacts]],
) -> None:
    """The review fields of the new source and its peers, as if they had been ingested
    against the new source (M2b conflict rule, ``app.db.conflicts``)."""
    own = [r for r in source.invoice.review_reasons if r is not ReviewReason.CONFLICTING_INVOICE]
    _set_review(conn, user_id, source.source_id, source.invoice, own)
    _recheck_peers(conn, user_id, order_id, peers, part_of(source.invoice.doc_kind))


def recheck_against_source(
    conn: Conn,
    *,
    user_id: uuid.UUID,
    state: OrderState,
    peers: tuple[tuple[uuid.UUID, ParsedInvoice], ...],
    part: OrderPart,
) -> None:
    """Checks each new parse of ``part``'s peers against that part's source as it stands (its
    children and order fields are not changed), as ingest would check it: flagged
    ``conflicting_invoice`` or cleared to match (a source that needs review is checked against
    nothing). Every peer must fit the order (``fits_order``); otherwise ``ValueError``. Runs in
    the caller's READ COMMITTED transaction, which must hold the profile and order locks."""
    require_read_committed_transaction(conn, "recheck_against_source")
    fitting = [(peer_id, peer, _fitting_facts(peer, state)) for peer_id, peer in peers]
    _recheck_peers(conn, user_id, state.order_id, fitting, part)


def _recheck_peers(
    conn: Conn,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
    peers: list[tuple[uuid.UUID, ParsedInvoice, OrderFacts]],
    part: OrderPart,
) -> None:
    """The peers' review fields after the conflict check against the source of their part."""
    source = current_sources(conn, user_id, order_id).get(part)
    parsed_source = None
    if source is not None and source.status == "parsed":
        parsed_source = read_source_fields(conn, order_id, user_id, source)
    for peer_id, peer, facts in peers:
        merchant_id = find_invoice_merchant(conn, peer)
        own_reasons = list(peer.review_reasons)
        reasons = conflict_checked(own_reasons, parsed_source, peer, facts, merchant_id)
        _set_review(conn, user_id, peer_id, peer, reasons)


def _set_review(
    conn: Conn,
    user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    invoice: ParsedInvoice,
    reasons: list[ReviewReason],
) -> None:
    params = {
        "status": review_status(reasons),
        "review_reasons": [reason.value for reason in reasons],
        "confidence": review_confidence(invoice, reasons),
        "invoice_id": invoice_id,
        "user_id": user_id,
    }
    conn.execute(_SET_REVIEW, params)
