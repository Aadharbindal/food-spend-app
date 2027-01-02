"""Ingest one parsed invoice into the user's orders, in the caller's transaction (M2 design 7.3).

Steps, in order, each followed by its fault point (``FAULT_POINTS``, for fault-injection tests):

1. Lock the user's profile and refuse a tombstoned user (``Tombstoned``), through
   ``app.db.profiles.lock_live_profile``, which also requires the caller's READ COMMITTED
   transaction.
2. ``merchant``: upsert the merchant and the user's name report (``app.db.merchants``).
3. ``order``: find or create the order, decide whether this invoice becomes the order's *source*
   (the one invoice the lines of its part of the order come from) or is flagged as conflicting,
   and write the invoice row and the profile's ``last_active_at``.
4. ``children``: when this invoice becomes the source, replace its part's items and charges and,
   for the main part, take the order's date and merchant from it.
5. ``totals``: when the children changed, recompute the order totals from them, and its
   completeness and brand from its source invoices (``app.db.order_children``).
6. ``snapshot``: store the encrypted redacted snapshot, only if the outcome has one.

The invoice row is written before the children and the snapshot because the database demands
it: a child's source foreign key needs the invoice's ``order_id``, and the
``snapshot_requires_stored_status`` trigger needs its ``snapshot_status``.

Parts: Swiggy Limited bills one order in up to three PDFs (the food, the delivery, its own fee).
Each is its own part of the order (``app.db.order_children.OrderPart``) with its own source, so they
can arrive in any order and add up, and a second copy of one never counts twice. Everything
below is about the invoices of one part. The email of such an order is about all of it: it takes
the place of every part's lines, and a fee bill that comes later is attached and adds nothing. An
order whose food bill is missing has the date of its first fee bill and no merchant.

Source ranking (``source_rank``): the order's summary (``order_summary``), which alone has the total
that was paid, over the food with its fees (``combined``), that over the food alone, and that over
Zomato's fees alone (``fee_invoice``); then ``parsed`` over ``needs_review``; between equals the
first stays. When this invoice and the source are both ``parsed`` but disagree on a field both
print, this one is ``needs_review`` with ``conflicting_invoice`` and replaces nothing, unless it is
the summary of an order that had none: that is flagged too, but the order's total is what was paid.

A corrected order (``orders.corrected_at`` set, M2c-1 spec 7.11) keeps its children as the user
left them: a new invoice of a part it has attaches to the order with its own status, but never
becomes its source and is not checked for conflicts (the user, not the source invoice, is the
authority). The first invoice of a part it does not have adds that part's lines and changes no
line and no field the user could have corrected. An order with only a ``fee_invoice`` does not have
its food yet: the first file with the food takes the place of the fees, which it also has.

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
from typing import Final, LiteralString

from app.crypto.envelope import InvoiceBlob, invoice_aad, seal
from app.crypto.keys import UserKey
from app.db.conflicts import (
    InvoiceStatus,
    SourceFields,
    conflict_checked,
    read_source_fields,
    review_status,
)
from app.db.invoice_fields import PARSE_FIELD_ASSIGNMENTS, parse_field_params
from app.db.merchants import upsert_invoice_merchant
from app.db.order_children import (
    OrderPart,
    SourceRank,
    covers_order,
    current_sources,
    delete_children,
    enum_value,
    fill_merchant,
    kinds_of,
    order_facts,
    order_fields,
    part_of,
    parts_billed,
    source_rank,
    summarise_order,
    take_source_fields,
    write_children,
)
from app.db.pool import Conn
from app.db.profiles import Tombstoned, lock_live_profile, touch_profile
from app.parsers.document import SNAPSHOT_SCHEMA_VERSION, ExtractedDocument
from app.parsers.models import DocKind, ParsedInvoice, ReviewReason
from app.parsers.pipeline import ParseOutcome

__all__ = [
    "FAULT_POINTS",
    "PDF_RETENTION",
    "ClaimLost",
    "IngestResult",
    "Tombstoned",
    "ingest",
    "store_snapshot",
]

FAULT_POINTS: Final = ("merchant", "order", "children", "totals", "snapshot")
# How long the encrypted PDF is kept after upload (global constraints).
PDF_RETENTION: Final = timedelta(days=30)


class ClaimLost(Exception):
    """The invoice row is no longer this attempt's: it is not ``processing`` with the
    ``uploaded_at`` this attempt claimed it at (another upload claimed it again, or it was
    marked failed or finished meanwhile), or the claim has gone stale by the database clock (so
    ``reset-stuck`` and ``sweep-orphans`` may already treat the attempt as dead). Nothing may be
    written over it."""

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
    """The current source invoice of the invoice's part of an existing order: its rank, and what
    the conflict check compares."""

    rank: SourceRank
    fields: SourceFields
    covers_order: bool


@dataclass(frozen=True)
class _FoundOrder:
    """The invoice's order, locked until commit: the current source of the invoice's part (None
    when the order has no lines of it), whether the user corrected the order, and whether another
    invoice of that part is attached to it (one with the food, if this one has it)."""

    order_id: uuid.UUID
    source: _Source | None = None
    corrected: bool = False
    has_part: bool = False
    # The invoice is a fee bill, and the order's source is about the whole order.
    covered: bool = False


@dataclass(frozen=True)
class _Adoption:
    """The invoice becomes the source of its part: the order, what ``take_source_fields`` sets on
    it (``order_fields`` with the ``order_id``), and whether the user corrected the order."""

    order_id: uuid.UUID
    fields: dict[str, object]
    corrected: bool


@dataclass(frozen=True)
class _Placement:
    """Where the invoice goes: its order (if any) and its review reasons after the merge.
    ``adopt`` is set when the invoice becomes the order's source; it is None otherwise. ``fill``
    (``order_fields`` with the ``order_id``) is set when it only tells the merchant's details that
    the order's source, which is about the whole order, may not print."""

    order_id: uuid.UUID | None
    review_reasons: list[ReviewReason]
    adopt: _Adoption | None = None
    fill: dict[str, object] | None = None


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
    stale_after: timedelta,
    fault: Callable[[str], None] = lambda _: None,
) -> IngestResult:
    """Writes a parsed (or needs-review) outcome for the user's existing invoice row.

    Runs inside the caller's READ COMMITTED transaction and never commits; on any exception the
    caller rolls back and nothing of it remains. ``storage_path`` is where the encrypted PDF was
    put (None if none is kept); ``now`` sets ``pdf_expires_at`` and ``last_active_at``.
    ``claimed_at`` is the ``uploaded_at`` the upload claimed the row at: unless the row is still
    ``processing`` with it, and the claim is younger than ``stale_after``
    (``stale_processing_seconds``) by the database clock, ``ClaimLost`` is raised and the
    caller's transaction must roll back. The age check makes the invariant ``sweep-orphans``
    relies on hold in code: an unnamed blob older than the stale window can never be named by an
    ingest that commits later.
    ``fault(name)`` is called after each step, also after a step that had nothing to do.
    """
    invoice = _invoice_of(outcome)
    lock_live_profile(conn, user_id)

    merchant_id = upsert_invoice_merchant(conn, invoice, user_id)
    fault("merchant")

    placement = _place(conn, user_id, invoice, merchant_id)
    claim = _Claim(claimed_at, stale_after)
    _record_invoice(conn, user_id, invoice_id, outcome, placement, storage_path, now, claim)
    fault("order")

    adopt = placement.adopt
    if adopt is not None:
        _adopt_children(conn, adopt, user_id, invoice_id, invoice)
    elif placement.fill is not None:
        fill_merchant(conn, placement.fill)
    fault("children")

    if adopt is not None:
        summarise_order(conn, adopt.order_id, user_id)
    fault("totals")

    if outcome.snapshot is not None:
        store_snapshot(conn, user_id, invoice_id, outcome.snapshot, key)
    fault("snapshot")

    # Last, right before the caller commits: a claim that went stale while this transaction
    # waited (on a lock, say) after the row was written is lost too.
    _require_fresh_claim(conn, invoice_id, claim)

    return IngestResult(
        status=review_status(placement.review_reasons),
        review_reasons=[reason.value for reason in placement.review_reasons],
        order_id=placement.order_id,
    )


def _invoice_of(outcome: ParseOutcome) -> ParsedInvoice:
    """The outcome's invoice; a failed outcome has none and is recorded by the caller."""
    if outcome.invoice is None:
        raise ValueError("a failed parse outcome cannot be ingested")
    return outcome.invoice


def _with_reason(reasons: list[ReviewReason], reason: ReviewReason) -> list[ReviewReason]:
    return reasons if reason in reasons else [*reasons, reason]


# --- 3. order and placement ----------------------------------------------------------------

# The totals start at zero and are recomputed from the children in the totals step.
_CREATE_ORDER: LiteralString = """
insert into public.orders (
  user_id, platform, external_order_id, currency, merchant_id, merchant_name_raw, merchant_city,
  ordered_at, ordered_at_precision, completeness, brand, item_total, discount_total, fee_total,
  tax_total, grand_total
)
values (
  %(user_id)s, %(platform)s, %(external_order_id)s, %(currency)s, %(merchant_id)s,
  %(merchant_name_raw)s, %(merchant_city)s, %(ordered_at)s, %(ordered_at_precision)s,
  %(completeness)s, %(brand)s, 0, 0, 0, 0, 0
)
on conflict (user_id, platform, external_order_id) do nothing
returning id
"""
_LOCK_ORDER: LiteralString = """
select id, corrected_at is not null
from public.orders
where user_id = %(user_id)s and platform = %(platform)s
  and external_order_id = %(external_order_id)s
for no key update
"""
_HAS_PART: LiteralString = """
select exists (
  select from public.invoices
  where order_id = %(order_id)s and user_id = %(user_id)s
    and doc_kind = any(%(kinds)s::public.doc_kind[])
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
    order = _find_or_create_order(conn, user_id, params, invoice.doc_kind)
    order_id, source = order.order_id, order.source
    if order.corrected and order.has_part:  # the user's corrections stand: attach only (7.11)
        return _Placement(order_id, reasons)
    if order.covered:  # its fee is among the lines of the order's source already
        return _Placement(order_id, reasons)
    fields = params | {"order_id": order_id}
    adopt = _Adoption(order_id, fields, order.corrected)
    if source is None:
        return _Placement(order_id, reasons, adopt)
    parsed_source = source.fields if source.rank[1] else None
    checked = conflict_checked(reasons, parsed_source, invoice, facts, merchant_id)
    if checked != reasons and invoice.doc_kind is not DocKind.ORDER_SUMMARY:
        return _Placement(order_id, checked)  # it disagrees with the source: it replaces nothing
    rank = source_rank(invoice.doc_kind.value, review_status(checked))
    if rank > source.rank:
        return _Placement(order_id, checked, adopt)
    agrees = review_status(checked) == "parsed"
    return _Placement(order_id, checked, fill=fields if agrees and source.covers_order else None)


def _find_or_create_order(
    conn: Conn, user_id: uuid.UUID, params: dict[str, object], doc_kind: DocKind
) -> _FoundOrder:
    """The order, locked until commit. Under READ COMMITTED a concurrent creator's insert makes
    ours wait and then do nothing, and the select (a new statement, so a new snapshot) reads
    its row."""
    created = conn.execute(_CREATE_ORDER, params).fetchall()
    if created:
        [(order_id,)] = created
        return _FoundOrder(order_id)
    [(order_id, corrected)] = conn.execute(_LOCK_ORDER, params)
    ids = {"order_id": order_id, "user_id": user_id}
    part = part_of(doc_kind)
    kinds = [k for k in kinds_of(part) if k == doc_kind or k != DocKind.FEE_INVOICE]
    [(has_part,)] = conn.execute(_HAS_PART, ids | {"kinds": kinds})
    sources = current_sources(conn, user_id, order_id)
    current, main = sources.get(part), sources.get(OrderPart.MAIN)
    if current is None:  # no invoice of this part, or only one with no items and no charges
        covered = main is not None and covers_order(main.doc_kind)
        return _FoundOrder(order_id, None, corrected, has_part, covered)
    fields = read_source_fields(conn, order_id, user_id, current)
    source = _Source(current.rank, fields, covers_order(current.doc_kind))
    return _FoundOrder(order_id, source, corrected, has_part)


# Whether the claim is still fresh by the database's wall clock. ``clock_timestamp()``, not
# ``now()``: ``now()`` is the transaction's start, so a transaction that waited on a lock after
# it started would still pass. The row is already this transaction's (``_RECORD_INVOICE``
# locked it), so only its age can have changed.
_FRESH_CLAIM: LiteralString = """
select uploaded_at > clock_timestamp() - %(stale_after)s from public.invoices where id = %(id)s
"""


@dataclass(frozen=True)
class _Claim:
    """This attempt's claim on the invoice row: its token and how long it stays valid."""

    claimed_at: datetime
    stale_after: timedelta


_RECORD_INVOICE: LiteralString = (
    "update public.invoices set"
    + PARSE_FIELD_ASSIGNMENTS
    + """,
  error_code = null,
  snapshot_status = %(snapshot_status)s,
  order_id = %(order_id)s,
  storage_path = %(storage_path)s,
  pdf_expires_at = %(pdf_expires_at)s
where id = %(invoice_id)s and user_id = %(user_id)s
  and status = 'processing' and uploaded_at = %(claimed_at)s
  and uploaded_at > clock_timestamp() - %(stale_after)s
returning id
"""
)


def _record_invoice(
    conn: Conn,
    user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    outcome: ParseOutcome,
    placement: _Placement,
    storage_path: str | None,
    now: datetime,
    claim: _Claim,
) -> None:
    """Writes the parse result to the invoice row and marks the user active. A merge that added
    a review reason lowers the confidence accordingly. Only the row this attempt claimed, while
    the claim is not stale, is written (``ClaimLost`` otherwise)."""
    params = parse_field_params(_invoice_of(outcome), placement.review_reasons) | {
        "snapshot_status": enum_value(outcome.snapshot_status),
        "order_id": placement.order_id,
        "storage_path": storage_path,
        "pdf_expires_at": None if storage_path is None else now + PDF_RETENTION,
        "invoice_id": invoice_id,
        "user_id": user_id,
        "claimed_at": claim.claimed_at,
        "stale_after": claim.stale_after,
    }
    if not conn.execute(_RECORD_INVOICE, params).fetchall():
        raise ClaimLost
    touch_profile(conn, user_id, now)


def _require_fresh_claim(conn: Conn, invoice_id: uuid.UUID, claim: _Claim) -> None:
    """Raises ``ClaimLost`` once the claim is ``stale_after`` old by the database clock."""
    [(fresh,)] = conn.execute(
        _FRESH_CLAIM, {"id": invoice_id, "stale_after": claim.stale_after}
    ).fetchall()
    if not fresh:
        raise ClaimLost


# --- 4. children ---------------------------------------------------------------------------


def _adopt_children(
    conn: Conn,
    adopt: _Adoption,
    user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    invoice: ParsedInvoice,
) -> None:
    """Makes the invoice the source of the parts it bills: its items and charges replace their old
    ones. The food's bill also gives the order its date and merchant, or, once the user corrected
    the order, only the merchant it did not know."""
    delete_children(conn, adopt.order_id, user_id, parts_billed(invoice.doc_kind))
    write_children(
        conn, order_id=adopt.order_id, user_id=user_id, invoice_id=invoice_id, invoice=invoice
    )
    if part_of(invoice.doc_kind) is not OrderPart.MAIN:
        return
    if adopt.corrected:
        fill_merchant(conn, adopt.fields)
    else:
        take_source_fields(conn, adopt.fields, keep_known_merchant=True)


# --- 6. snapshot ---------------------------------------------------------------------------

_INSERT_SNAPSHOT: LiteralString = """
insert into public.invoice_snapshots (invoice_id, user_id, ciphertext, schema_version)
values (%s, %s, %s, %s)
"""


def store_snapshot(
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
