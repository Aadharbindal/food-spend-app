"""Ingest one parsed invoice into the user's orders, in the caller's transaction (M2 design 7.3).

Steps, in order, each followed by its fault point (``FAULT_POINTS``, for fault-injection tests):

1. Lock the user's profile and refuse a tombstoned user (``Tombstoned``), through
   ``app.db.profiles.lock_live_profile``, which also requires the caller's READ COMMITTED
   transaction.
2. ``merchant``: upsert the merchant and the user's name report (``app.db.merchants``).
3. ``order``: find or create the order, decide whether this invoice becomes the order's *source*
   (the one invoice its items and charges come from) or is flagged as conflicting, and write the
   invoice row and the profile's ``last_active_at``.
4. ``children``: when this invoice becomes the source, replace the order's items and charges and
   take the order's date and merchant from it.
5. ``totals``: when the children changed, recompute the order totals from them in SQL
   (``app.db.order_children``, shared with the user's corrections).
6. ``snapshot``: store the encrypted redacted snapshot, only if the outcome has one.

The invoice row is written before the children and the snapshot because the database demands
it: a child's source foreign key needs the invoice's ``order_id``, and the
``snapshot_requires_stored_status`` trigger needs its ``snapshot_status``.

Source ranking: ``combined`` over any other doc kind, then ``parsed`` over ``needs_review``;
between equals the first stays. When this invoice and the source are both ``parsed`` but
disagree on a field both print, this one is ``needs_review`` with ``conflicting_invoice`` and
replaces nothing, whatever its rank.

A corrected order (``orders.corrected_at`` set, M2c-1 spec 7.11) keeps its children as the user
left them: a new invoice of it attaches to the order with its own status, but never becomes its
source and is not checked for conflicts (the user, not the source invoice, is the authority).

Concurrency: the profile lock (``FOR NO KEY UPDATE``, see ``app.db.profiles``) makes two
ingests by one user run one after the other. It and the merchant row lock (taken only when a
name may be published) are held until the caller commits, so keep the transaction short.

Nothing here logs: order contents are the user's personal data.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, Literal, LiteralString

from app.crypto.envelope import InvoiceBlob, invoice_aad, seal
from app.crypto.keys import UserKey
from app.db.merchants import upsert_invoice_merchant
from app.db.order_children import (
    OrderFacts,
    SourceRank,
    delete_children,
    enum_value,
    order_facts,
    order_fields,
    recompute_order_totals,
    source_rank,
    take_source_fields,
    write_children,
)
from app.db.pool import Conn
from app.db.profiles import Tombstoned, lock_live_profile
from app.parsers.document import SNAPSHOT_SCHEMA_VERSION, ExtractedDocument
from app.parsers.models import ChargeKind, ParsedInvoice, ReviewReason
from app.parsers.pipeline import ParseOutcome
from app.parsers.timeutil import IST, Precision
from app.parsers.validation import compute_confidence, counted_item_total

__all__ = ["FAULT_POINTS", "PDF_RETENTION", "ClaimLost", "IngestResult", "Tombstoned", "ingest"]

FAULT_POINTS: Final = ("merchant", "order", "children", "totals", "snapshot")
# How long the encrypted PDF is kept after upload (global constraints).
PDF_RETENTION: Final = timedelta(days=30)

type InvoiceStatus = Literal["parsed", "needs_review"]


class ClaimLost(Exception):
    """The invoice row is no longer this attempt's: it is not ``processing`` with the
    ``uploaded_at`` this attempt claimed it at (another upload claimed it again, or it was
    marked failed or finished meanwhile). Nothing may be written over it."""

    def __init__(self) -> None:
        super().__init__("the invoice row is no longer held by this upload attempt")


@dataclass(frozen=True)
class IngestResult:
    status: InvoiceStatus
    review_reasons: list[str]
    # None when the invoice creates no order (it lacks an order ID, a date or a grand total).
    order_id: uuid.UUID | None


@dataclass(frozen=True)
class _Source:
    """An existing order as its current source invoice left it: the source's rank, and the
    order fields the conflict check compares."""

    rank: SourceRank
    ordered_at: datetime
    ordered_at_precision: Precision
    merchant_id: uuid.UUID | None
    item_total: int
    discount_total: int


@dataclass(frozen=True)
class _FoundOrder:
    """The invoice's order, locked until commit: its current source (None for a new order, or
    one without children), and whether the user corrected it."""

    order_id: uuid.UUID
    source: _Source | None
    corrected: bool


@dataclass(frozen=True)
class _Adoption:
    """The invoice becomes its order's source: the order, and what ``take_source_fields``
    sets on it (``order_fields`` with the ``order_id``)."""

    order_id: uuid.UUID
    fields: dict[str, object]


@dataclass(frozen=True)
class _Placement:
    """Where the invoice goes: its order (if any) and its review reasons after the merge.
    ``adopt`` is set when the invoice becomes the order's source; it is None otherwise."""

    order_id: uuid.UUID | None
    review_reasons: list[ReviewReason]
    adopt: _Adoption | None = None


def ingest(
    conn: Conn,
    *,
    user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    outcome: ParseOutcome,
    key: UserKey,
    storage_path: str | None,
    now: datetime,
    claimed_at: datetime,
    fault: Callable[[str], None] = lambda _: None,
) -> IngestResult:
    """Writes a parsed (or needs-review) outcome for the user's existing invoice row.

    Runs inside the caller's READ COMMITTED transaction and never commits; on any exception the
    caller rolls back and nothing of it remains. ``storage_path`` is where the encrypted PDF was
    put (None if none is kept); ``now`` sets ``pdf_expires_at`` and ``last_active_at``.
    ``claimed_at`` is the ``uploaded_at`` the upload claimed the row at: unless the row is still
    ``processing`` with it, ``ClaimLost`` is raised and the caller's transaction must roll back.
    ``fault(name)`` is called after each step, also after a step that had nothing to do.
    """
    invoice = _invoice_of(outcome)
    lock_live_profile(conn, user_id)

    merchant_id = upsert_invoice_merchant(conn, invoice, user_id)
    fault("merchant")

    placement = _place(conn, user_id, invoice, merchant_id)
    _record_invoice(conn, user_id, invoice_id, outcome, placement, storage_path, now, claimed_at)
    fault("order")

    adopt = placement.adopt
    if adopt is not None:
        _adopt_children(conn, adopt, user_id, invoice_id, invoice)
    fault("children")

    if adopt is not None:
        recompute_order_totals(conn, adopt.order_id, user_id)
    fault("totals")

    if outcome.snapshot is not None:
        _store_snapshot(conn, user_id, invoice_id, outcome.snapshot, key)
    fault("snapshot")

    return IngestResult(
        status=_status(placement.review_reasons),
        review_reasons=[reason.value for reason in placement.review_reasons],
        order_id=placement.order_id,
    )


def _invoice_of(outcome: ParseOutcome) -> ParsedInvoice:
    """The outcome's invoice; a failed outcome has none and is recorded by the caller."""
    if outcome.invoice is None:
        raise ValueError("a failed parse outcome cannot be ingested")
    return outcome.invoice


def _status(reasons: list[ReviewReason]) -> InvoiceStatus:
    return "needs_review" if reasons else "parsed"


def _with_reason(reasons: list[ReviewReason], reason: ReviewReason) -> list[ReviewReason]:
    return reasons if reason in reasons else [*reasons, reason]


# --- 3. order and placement ----------------------------------------------------------------

# The totals start at zero and are recomputed from the children in the totals step.
_CREATE_ORDER: LiteralString = """
insert into public.orders (
  user_id, platform, external_order_id, currency, merchant_id, merchant_name_raw, ordered_at,
  ordered_at_precision, completeness, item_total, discount_total, fee_total, tax_total,
  grand_total
)
values (
  %(user_id)s, %(platform)s, %(external_order_id)s, %(currency)s, %(merchant_id)s,
  %(merchant_name_raw)s, %(ordered_at)s, %(ordered_at_precision)s, %(completeness)s, 0, 0, 0, 0, 0
)
on conflict (user_id, platform, external_order_id) do nothing
returning id
"""
_LOCK_ORDER: LiteralString = """
select id, ordered_at, ordered_at_precision, merchant_id, item_total, discount_total,
  corrected_at is not null
from public.orders
where user_id = %(user_id)s and platform = %(platform)s
  and external_order_id = %(external_order_id)s
for no key update
"""
# The source is the invoice every child row of the order names (there is only one).
_SOURCE: LiteralString = """
select doc_kind, status from public.invoices
where user_id = %(user_id)s and id = (
  select source_invoice_id from public.order_items
  where order_id = %(order_id)s and user_id = %(user_id)s
  union all
  select source_invoice_id from public.order_charges
  where order_id = %(order_id)s and user_id = %(user_id)s
  limit 1
)
"""


def _place(
    conn: Conn, user_id: uuid.UUID, invoice: ParsedInvoice, merchant_id: uuid.UUID | None
) -> _Placement:
    """Finds or creates the invoice's order and decides the invoice's part in it."""
    reasons = list(invoice.review_reasons)
    facts = order_facts(invoice)
    if facts is None:
        return _Placement(None, _with_reason(reasons, ReviewReason.MISSING_FIELD))
    params = order_fields(user_id, invoice, facts, merchant_id)
    order = _find_or_create_order(conn, params)
    order_id, source = order.order_id, order.source
    if order.corrected:  # the user's corrections stand: attach only (spec 7.11)
        return _Placement(order_id, reasons)
    adopt = _Adoption(order_id, params | {"order_id": order_id})
    if source is None:
        return _Placement(order_id, reasons, adopt)
    rank = source_rank(invoice.doc_kind.value, _status(reasons))
    both_parsed = rank[1] and source.rank[1]
    if both_parsed and _disagrees(source, invoice, facts, merchant_id):
        return _Placement(order_id, [ReviewReason.CONFLICTING_INVOICE])
    return _Placement(order_id, reasons, adopt if rank > source.rank else None)


def _find_or_create_order(conn: Conn, params: dict[str, object]) -> _FoundOrder:
    """The order, locked until commit. Under READ COMMITTED a concurrent creator's insert makes
    ours wait and then do nothing, and the select (a new statement, so a new snapshot) reads
    its row."""
    created = conn.execute(_CREATE_ORDER, params).fetchall()
    if created:
        [(order_id,)] = created
        return _FoundOrder(order_id, None, corrected=False)
    [(order_id, ordered_at, precision, merchant_id, item_total, discount_total, corrected)] = (
        conn.execute(_LOCK_ORDER, params)
    )
    sources = conn.execute(_SOURCE, {"user_id": params["user_id"], "order_id": order_id}).fetchall()
    if not sources:  # only an invoice with no items and no charges leaves an order like this
        return _FoundOrder(order_id, None, corrected)
    [(doc_kind, status)] = sources
    source = _Source(
        source_rank(doc_kind, status),
        ordered_at,
        Precision(precision),
        merchant_id,
        item_total,
        discount_total,
    )
    return _FoundOrder(order_id, source, corrected)


def _disagrees(
    source: _Source, invoice: ParsedInvoice, facts: OrderFacts, merchant_id: uuid.UUID | None
) -> bool:
    """True if the invoice and the order's source differ on a field both print: the order
    date, the merchant (its GSTIN, or FSSAI when unregistered, through its id) or the
    merchant-table totals. A merchant with neither key has no id and cannot be compared, so it
    never disagrees on its own (as ``take_source_fields`` keeps the known merchant)."""
    both_keyed = source.merchant_id is not None and merchant_id is not None
    return (
        not _same_moment(
            source.ordered_at,
            source.ordered_at_precision,
            facts.ordered_at,
            facts.ordered_at_precision,
        )
        or (both_keyed and source.merchant_id != merchant_id)
        or (source.item_total, source.discount_total) != _merchant_table_totals(invoice)
    )


def _same_moment(a: datetime, a_precision: Precision, b: datetime, b_precision: Precision) -> bool:
    """Equal to the minute when both print a time; otherwise on the same IST date (a date-only
    invoice is midnight IST, which says nothing about the time of day)."""
    if a_precision is Precision.MINUTE and b_precision is Precision.MINUTE:
        return a == b
    return a.astimezone(IST).date() == b.astimezone(IST).date()


def _merchant_table_totals(invoice: ParsedInvoice) -> tuple[int, int]:
    """(item total, discount total): the amounts the parser takes from the merchant table alone
    (a fee or its tax may come from either table), as the totals step stores them."""
    discount = sum(c.amount for c in invoice.charges if c.kind is ChargeKind.DISCOUNT)
    return counted_item_total(invoice.items), discount


_RECORD_INVOICE: LiteralString = """
update public.invoices set
  status = %(status)s,
  error_code = null,
  platform = %(platform)s,
  doc_kind = %(doc_kind)s,
  external_order_id = %(external_order_id)s,
  parser_version = %(parser_version)s,
  layout_fingerprint = %(layout_fingerprint)s,
  confidence = %(confidence)s,
  review_reasons = %(review_reasons)s::public.review_reason[],
  snapshot_status = %(snapshot_status)s,
  order_id = %(order_id)s,
  storage_path = %(storage_path)s,
  pdf_expires_at = %(pdf_expires_at)s
where id = %(invoice_id)s and user_id = %(user_id)s
  and status = 'processing' and uploaded_at = %(claimed_at)s
returning id
"""
_TOUCH_PROFILE: LiteralString = "update public.profiles set last_active_at = %s where id = %s"


def _record_invoice(
    conn: Conn,
    user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    outcome: ParseOutcome,
    placement: _Placement,
    storage_path: str | None,
    now: datetime,
    claimed_at: datetime,
) -> None:
    """Writes the parse result to the invoice row and marks the user active. A merge that added
    a review reason lowers the confidence accordingly. Only the row this attempt claimed is
    written (``ClaimLost`` otherwise)."""
    invoice = _invoice_of(outcome)
    reasons = placement.review_reasons
    changed = reasons != invoice.review_reasons
    params = {
        "status": _status(reasons),
        "platform": invoice.platform.value,
        "doc_kind": invoice.doc_kind.value,
        "external_order_id": invoice.external_order_id or None,
        "parser_version": invoice.parser_version,
        "layout_fingerprint": invoice.layout_fingerprint,
        "confidence": compute_confidence(reasons) if changed else invoice.confidence,
        "review_reasons": [reason.value for reason in reasons],
        "snapshot_status": enum_value(outcome.snapshot_status),
        "order_id": placement.order_id,
        "storage_path": storage_path,
        "pdf_expires_at": None if storage_path is None else now + PDF_RETENTION,
        "invoice_id": invoice_id,
        "user_id": user_id,
        "claimed_at": claimed_at,
    }
    if not conn.execute(_RECORD_INVOICE, params).fetchall():
        raise ClaimLost
    conn.execute(_TOUCH_PROFILE, (now, user_id))


# --- 4. children ---------------------------------------------------------------------------


def _adopt_children(
    conn: Conn,
    adopt: _Adoption,
    user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    invoice: ParsedInvoice,
) -> None:
    """Makes the invoice the order's source: its items and charges replace the old ones, and
    the order takes its date, merchant and completeness (``adopt``)."""
    delete_children(conn, adopt.order_id, user_id)
    write_children(
        conn, order_id=adopt.order_id, user_id=user_id, invoice_id=invoice_id, invoice=invoice
    )
    take_source_fields(conn, adopt.fields, keep_known_merchant=True)


# --- 6. snapshot ---------------------------------------------------------------------------

_INSERT_SNAPSHOT: LiteralString = """
insert into public.invoice_snapshots (invoice_id, user_id, ciphertext, schema_version)
values (%s, %s, %s, %s)
"""


def _store_snapshot(
    conn: Conn,
    user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    snapshot: ExtractedDocument,
    key: UserKey,
) -> None:
    """The redacted snapshot, sealed under the user's DEK and bound to the invoice by its AAD."""
    aad = invoice_aad(InvoiceBlob.SNAPSHOT, invoice_id, user_id, key.dek_id)
    ciphertext = seal(key.dek, snapshot.to_json().encode(), aad)
    conn.execute(_INSERT_SNAPSHOT, (invoice_id, user_id, ciphertext, SNAPSHOT_SCHEMA_VERSION))
