"""Ingest one parsed invoice into the user's orders, in the caller's transaction (M2 design 7.3).

Steps, in order, each followed by its fault point (``FAULT_POINTS``, for fault-injection tests):

1. Lock the user's profile and refuse a tombstoned user (``Tombstoned``).
2. ``merchant``: upsert the merchant and the user's name report (``app.db.merchants``).
3. ``order``: find or create the order, decide whether this invoice becomes the order's *source*
   (the one invoice its items and charges come from) or is flagged as conflicting, and write the
   invoice row and the profile's ``last_active_at``.
4. ``children``: when this invoice becomes the source, replace the order's items and charges and
   take the order's date and merchant from it.
5. ``totals``: when the children changed, recompute the order totals from them in SQL.
6. ``snapshot``: store the encrypted redacted snapshot, only if the outcome has one.

The invoice row is written before the children and the snapshot because the database demands
it: a child's source foreign key needs the invoice's ``order_id``, and the
``snapshot_requires_stored_status`` trigger needs its ``snapshot_status``.

Source ranking: ``combined`` over any other doc kind, then ``parsed`` over ``needs_review``;
between equals the first stays. When this invoice and the source are both ``parsed`` but
disagree on a field both print, this one is ``needs_review`` with ``conflicting_invoice`` and
replaces nothing, whatever its rank.

Concurrency: the profile row is locked ``FOR NO KEY UPDATE`` (not ``FOR SHARE``), so two
ingests by one user run one after the other. With ``FOR SHARE`` both would pass the check and
then deadlock on their ``last_active_at`` updates. The lock and the merchant row lock (taken only
when a name may be published) are held until the caller commits, so keep the transaction short.

Nothing here logs: order contents are the user's personal data.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final, Literal, LiteralString

from app.crypto.envelope import invoice_aad, seal
from app.crypto.keys import UserKey
from app.db.merchants import upsert_merchant
from app.db.pool import Conn, require_read_committed_transaction
from app.parsers.document import SNAPSHOT_SCHEMA_VERSION, ExtractedDocument
from app.parsers.models import ChargeKind, DocKind, ParsedInvoice, ReviewReason
from app.parsers.pipeline import ParseOutcome
from app.parsers.timeutil import IST, Precision
from app.parsers.validation import UNCOUNTED_LINE_KINDS, compute_confidence, counted_item_total

__all__ = ["FAULT_POINTS", "PDF_RETENTION", "ClaimLost", "IngestResult", "Tombstoned", "ingest"]

FAULT_POINTS: Final = ("merchant", "order", "children", "totals", "snapshot")
# How long the encrypted PDF is kept after upload (global constraints).
PDF_RETENTION: Final = timedelta(days=30)

type InvoiceStatus = Literal["parsed", "needs_review"]
# (doc kind is combined, status is parsed): tuples compare element by element.
type _Rank = tuple[bool, bool]


class Tombstoned(Exception):
    """The user's account is being deleted (or has no profile): nothing may be added to it."""

    def __init__(self) -> None:
        super().__init__("the user's profile is tombstoned or missing")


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
class _OrderFacts:
    """The invoice fields an order cannot exist without, all present."""

    external_order_id: str
    ordered_at: datetime
    ordered_at_precision: Precision
    grand_total: int


@dataclass(frozen=True)
class _Source:
    """An existing order as its current source invoice left it: the source's rank, and the
    order fields the conflict check compares."""

    rank: _Rank
    ordered_at: datetime
    ordered_at_precision: Precision
    merchant_id: uuid.UUID | None
    item_total: int
    discount_total: int


@dataclass(frozen=True)
class _Placement:
    """Where the invoice goes: its order (if any) and its review reasons after the merge.
    ``adopt`` holds the order's key and the fields it takes from this invoice when the invoice
    becomes its source (see ``_order_params``); it is None otherwise."""

    order_id: uuid.UUID | None
    review_reasons: list[ReviewReason]
    adopt: dict[str, object] | None = None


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
    require_read_committed_transaction(conn, "ingest")
    _lock_live_profile(conn, user_id)

    merchant_id = _upsert_merchant(conn, invoice, user_id)
    fault("merchant")

    placement = _place(conn, user_id, invoice, merchant_id)
    _record_invoice(conn, user_id, invoice_id, outcome, placement, storage_path, now, claimed_at)
    fault("order")

    adopt = placement.adopt
    if adopt is not None:
        _replace_children(conn, adopt, invoice_id, invoice)
    fault("children")

    if adopt is not None:
        _recompute_totals(conn, adopt)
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


# --- 1. profile ----------------------------------------------------------------------------

# FOR NO KEY UPDATE, not FOR SHARE: see the module docstring (same-user deadlock).
_LOCK_PROFILE: LiteralString = (
    "select tombstoned_at from public.profiles where id = %s for no key update"
)


def _lock_live_profile(conn: Conn, user_id: uuid.UUID) -> None:
    """Locks the profile until commit, so a tombstone set meanwhile waits for this ingest."""
    rows = conn.execute(_LOCK_PROFILE, (user_id,)).fetchall()
    if not rows or rows[0][0] is not None:
        raise Tombstoned


# --- 2. merchant ---------------------------------------------------------------------------


def _upsert_merchant(conn: Conn, invoice: ParsedInvoice, user_id: uuid.UUID) -> uuid.UUID | None:
    if invoice.merchant is None:
        return None
    return upsert_merchant(conn, invoice.platform, invoice.merchant, user_id)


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
select id, ordered_at, ordered_at_precision, merchant_id, item_total, discount_total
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


def _order_facts(invoice: ParsedInvoice) -> _OrderFacts | None:
    """The fields an order needs, or None if any is missing."""
    if (
        invoice.external_order_id == ""
        or invoice.ordered_at is None
        or invoice.ordered_at_precision is None
        or invoice.grand_total is None
    ):
        return None
    return _OrderFacts(
        invoice.external_order_id,
        invoice.ordered_at,
        invoice.ordered_at_precision,
        invoice.grand_total,
    )


def _rank(doc_kind: str, status: str) -> _Rank:
    return (doc_kind == DocKind.COMBINED.value, status == "parsed")


def _order_params(
    user_id: uuid.UUID,
    invoice: ParsedInvoice,
    facts: _OrderFacts,
    merchant_id: uuid.UUID | None,
) -> dict[str, object]:
    """The order's key, and the fields it takes from its source invoice."""
    completeness = "complete" if invoice.doc_kind is DocKind.COMBINED else "merchant_only"
    return {
        "user_id": user_id,
        "platform": invoice.platform.value,
        "external_order_id": facts.external_order_id,
        "currency": invoice.currency,
        "merchant_id": merchant_id,
        "merchant_name_raw": None if invoice.merchant is None else invoice.merchant.name_raw,
        "ordered_at": facts.ordered_at,
        "ordered_at_precision": facts.ordered_at_precision.value,
        "completeness": completeness,
    }


def _place(
    conn: Conn, user_id: uuid.UUID, invoice: ParsedInvoice, merchant_id: uuid.UUID | None
) -> _Placement:
    """Finds or creates the invoice's order and decides the invoice's part in it."""
    reasons = list(invoice.review_reasons)
    facts = _order_facts(invoice)
    if facts is None:
        return _Placement(None, _with_reason(reasons, ReviewReason.MISSING_FIELD))
    params = _order_params(user_id, invoice, facts, merchant_id)
    order_id, source = _find_or_create_order(conn, params)
    adopt = params | {"order_id": order_id}
    if source is None:
        return _Placement(order_id, reasons, adopt)
    rank = _rank(invoice.doc_kind.value, _status(reasons))
    both_parsed = rank[1] and source.rank[1]
    if both_parsed and _disagrees(source, invoice, facts, merchant_id):
        return _Placement(order_id, [ReviewReason.CONFLICTING_INVOICE])
    return _Placement(order_id, reasons, adopt if rank > source.rank else None)


def _find_or_create_order(
    conn: Conn, params: dict[str, object]
) -> tuple[uuid.UUID, _Source | None]:
    """The order's id, locked until commit, and its current source (None for a new order, or
    one without children). Under READ COMMITTED a concurrent creator's insert makes ours wait
    and then do nothing, and the select (a new statement, so a new snapshot) reads its row."""
    created = conn.execute(_CREATE_ORDER, params).fetchall()
    if created:
        [(order_id,)] = created
        return order_id, None
    [(order_id, ordered_at, precision, merchant_id, item_total, discount_total)] = conn.execute(
        _LOCK_ORDER, params
    )
    sources = conn.execute(_SOURCE, {"user_id": params["user_id"], "order_id": order_id}).fetchall()
    if not sources:  # only an invoice with no items and no charges leaves an order like this
        return order_id, None
    [(doc_kind, status)] = sources
    source = _Source(
        _rank(doc_kind, status),
        ordered_at,
        Precision(precision),
        merchant_id,
        item_total,
        discount_total,
    )
    return order_id, source


def _disagrees(
    source: _Source, invoice: ParsedInvoice, facts: _OrderFacts, merchant_id: uuid.UUID | None
) -> bool:
    """True if the invoice and the order's source differ on a field both print: the order
    date, the merchant (its GSTIN, or FSSAI when unregistered, through its id) or the
    merchant-table totals."""
    return (
        not _same_moment(
            source.ordered_at,
            source.ordered_at_precision,
            facts.ordered_at,
            facts.ordered_at_precision,
        )
        or source.merchant_id != merchant_id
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
        "snapshot_status": _value(outcome.snapshot_status),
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

_DELETE_ITEMS: LiteralString = "delete from public.order_items where order_id = %s and user_id = %s"
_DELETE_CHARGES: LiteralString = (
    "delete from public.order_charges where order_id = %s and user_id = %s"
)
_INSERT_ITEM: LiteralString = """
insert into public.order_items (
  id, order_id, user_id, source_invoice_id, line_no, line_kind, parent_item_id, raw_name,
  variant_raw, is_veg, quantity, quantity_unit, unit_price, line_total
)
values (
  %(id)s, %(order_id)s, %(user_id)s, %(source_invoice_id)s, %(line_no)s, %(line_kind)s,
  %(parent_item_id)s, %(raw_name)s, %(variant_raw)s, %(is_veg)s, %(quantity)s,
  %(quantity_unit)s, %(unit_price)s, %(line_total)s
)
"""
_INSERT_CHARGE: LiteralString = """
insert into public.order_charges (
  order_id, user_id, source_invoice_id, kind, label_raw, amount, tax_component, tax_rate_bp,
  taxed_charge_kind, discount_funder
)
values (
  %(order_id)s, %(user_id)s, %(source_invoice_id)s, %(kind)s, %(label_raw)s, %(amount)s,
  %(tax_component)s, %(tax_rate_bp)s, %(taxed_charge_kind)s, %(discount_funder)s
)
"""
# A source that prints no merchant (its header did not read) keeps the merchant the order knew:
# a missing merchant is not a different one.
_TAKE_SOURCE_FIELDS: LiteralString = """
update public.orders set
  merchant_id = coalesce(%(merchant_id)s, merchant_id),
  merchant_name_raw = coalesce(%(merchant_name_raw)s, merchant_name_raw),
  ordered_at = %(ordered_at)s,
  ordered_at_precision = %(ordered_at_precision)s,
  completeness = %(completeness)s
where id = %(order_id)s and user_id = %(user_id)s
"""


def _value(member: StrEnum | None) -> str | None:
    return None if member is None else member.value


def _replace_children(
    conn: Conn, adopt: dict[str, object], invoice_id: uuid.UUID, invoice: ParsedInvoice
) -> None:
    """Makes the invoice the order's source: its items and charges replace the old ones, and
    the order takes its date, merchant and completeness (``adopt``)."""
    key = (adopt["order_id"], adopt["user_id"])
    conn.execute(_DELETE_ITEMS, key)
    conn.execute(_DELETE_CHARGES, key)
    owner = {"order_id": key[0], "user_id": key[1], "source_invoice_id": invoice_id}
    # Ids are made here so an add-on can name its parent's; parents are inserted first.
    item_ids = {item.line_no: uuid.uuid4() for item in invoice.items}
    parents_first = sorted(invoice.items, key=lambda i: (i.parent_line_no is not None, i.line_no))
    with conn.cursor() as cursor:
        cursor.executemany(
            _INSERT_ITEM,
            [
                owner
                | item.model_dump(exclude={"parent_line_no"})
                | {
                    "id": item_ids[item.line_no],
                    "line_kind": item.line_kind.value,
                    "parent_item_id": None
                    if item.parent_line_no is None
                    else item_ids[item.parent_line_no],
                }
                for item in parents_first
            ],
        )
        cursor.executemany(
            _INSERT_CHARGE,
            [
                owner
                | charge.model_dump()
                | {
                    "kind": charge.kind.value,
                    "tax_component": _value(charge.tax_component),
                    "taxed_charge_kind": _value(charge.taxed_charge_kind),
                    "discount_funder": _value(charge.discount_funder),
                }
                for charge in invoice.charges
            ],
        )
    conn.execute(_TAKE_SOURCE_FIELDS, adopt)


# --- 5. totals -----------------------------------------------------------------------------

# One statement over the children. The buckets follow the parser's arithmetic check
# (app.parsers.validation): items leave out UNCOUNTED_LINE_KINDS, and the grand total is the
# items plus every charge (discounts are negative); fees are every charge that is neither a
# discount nor a tax.
_RECOMPUTE_TOTALS: LiteralString = """
with items as (
  select coalesce(sum(line_total) filter (
    where line_kind <> all(%(uncounted)s::public.line_kind[])), 0) as item_total
  from public.order_items
  where order_id = %(order_id)s and user_id = %(user_id)s
), charges as (
  select
    coalesce(sum(amount) filter (where kind = %(discount)s::public.charge_kind), 0) as discount,
    coalesce(sum(amount) filter (where kind = %(tax)s::public.charge_kind), 0) as tax,
    coalesce(sum(amount) filter (
      where kind not in (%(discount)s::public.charge_kind, %(tax)s::public.charge_kind)), 0)
      as fee
  from public.order_charges
  where order_id = %(order_id)s and user_id = %(user_id)s
)
update public.orders o set
  item_total = items.item_total,
  discount_total = charges.discount,
  fee_total = charges.fee,
  tax_total = charges.tax,
  grand_total = items.item_total + charges.discount + charges.fee + charges.tax
from items, charges
where o.id = %(order_id)s and o.user_id = %(user_id)s
"""


def _recompute_totals(conn: Conn, adopt: dict[str, object]) -> None:
    conn.execute(
        _RECOMPUTE_TOTALS,
        {
            "order_id": adopt["order_id"],
            "user_id": adopt["user_id"],
            "uncounted": sorted(kind.value for kind in UNCOUNTED_LINE_KINDS),
            "discount": ChargeKind.DISCOUNT.value,
            "tax": ChargeKind.TAX.value,
        },
    )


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
    aad = invoice_aad(invoice_id, user_id, key.dek_id)
    ciphertext = seal(key.dek, snapshot.to_json().encode(), aad)
    conn.execute(_INSERT_SNAPSHOT, (invoice_id, user_id, ciphertext, SNAPSHOT_SCHEMA_VERSION))
