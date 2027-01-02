"""The conflict rule between an invoice and its order's source, and the review fields it sets
(M2 design 7.3): one rule for ingest and for the rebuild after a source invoice is deleted. An
invoice is compared only with the source of its own part of the order (``OrderPart``).

When an invoice and the order's source are both ``parsed`` but disagree on a field both print
(the order date, the merchant, the amounts), the invoice is ``needs_review`` with
only ``conflicting_invoice``, and its confidence drops accordingly.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, LiteralString

from app.db.order_children import CurrentSource, OrderFacts, OrderPart, part_of
from app.db.pool import Conn
from app.parsers.models import ChargeKind, DocKind, ParsedInvoice, ReviewReason
from app.parsers.timeutil import IST, Precision
from app.parsers.validation import (
    UNCOUNTED_LINE_KINDS,
    compute_confidence,
    counted_item_total,
)

__all__ = [
    "InvoiceStatus",
    "SourceFields",
    "conflict_checked",
    "read_source_fields",
    "review_confidence",
    "review_status",
]

# The email's prices are rounded to the rupee or to the paisa, each line on its own.
_RUPEE = 100

type InvoiceStatus = Literal["parsed", "needs_review"]


def review_status(reasons: list[ReviewReason]) -> InvoiceStatus:
    return "needs_review" if reasons else "parsed"


def review_confidence(invoice: ParsedInvoice, reasons: list[ReviewReason]) -> float:
    """The parse's confidence, lowered to match when a merge changed its review reasons."""
    return invoice.confidence if reasons == invoice.review_reasons else compute_confidence(reasons)


@dataclass(frozen=True)
class _Amounts:
    """What an invoice adds up to: its items, all of the food (the items, packaging and the tax on
    them), its discounts, and all its charges."""

    items: int
    food: int
    discount: int
    charges: int


@dataclass(frozen=True)
class SourceFields:
    """What the source invoice of one part of an order set, as far as the conflict check compares
    it. The amounts are the source's own, not the order's totals."""

    doc_kind: str
    ordered_at: datetime
    ordered_at_precision: Precision
    merchant_id: uuid.UUID | None
    amounts: _Amounts


_SOURCE_FIELDS: LiteralString = """
select ordered_at, ordered_at_precision::text, merchant_id,
  (select coalesce(sum(line_total), 0)::bigint from public.order_items
   where source_invoice_id = %(source_id)s and user_id = %(user_id)s
     and line_kind <> all(%(uncounted)s::public.line_kind[])),
  (select coalesce(sum(amount) filter (where kind = %(packaging)s::public.charge_kind
      or (kind = %(tax)s::public.charge_kind and taxed_charge_kind is null)), 0)::bigint
   from public.order_charges where source_invoice_id = %(source_id)s and user_id = %(user_id)s),
  (select coalesce(sum(amount) filter (where kind = %(discount)s::public.charge_kind), 0)::bigint
   from public.order_charges where source_invoice_id = %(source_id)s and user_id = %(user_id)s),
  (select coalesce(sum(amount), 0)::bigint
   from public.order_charges where source_invoice_id = %(source_id)s and user_id = %(user_id)s)
from public.orders
where id = %(order_id)s and user_id = %(user_id)s
"""


def read_source_fields(
    conn: Conn, order_id: uuid.UUID, user_id: uuid.UUID, source: CurrentSource
) -> SourceFields:
    """The ``SourceFields`` of one of the order's sources (the caller holds the order's lock)."""
    params = {
        "order_id": order_id,
        "user_id": user_id,
        "source_id": source.invoice_id,
        "uncounted": sorted(kind.value for kind in UNCOUNTED_LINE_KINDS),
        "packaging": ChargeKind.PACKAGING.value,
        "tax": ChargeKind.TAX.value,
        "discount": ChargeKind.DISCOUNT.value,
    }
    [(ordered_at, precision, merchant_id, items, with_food, discount, charges)] = conn.execute(
        _SOURCE_FIELDS, params
    )
    amounts = _Amounts(items, items + with_food, discount, charges)
    return SourceFields(source.doc_kind, ordered_at, Precision(precision), merchant_id, amounts)


def _amounts_agree(kind: str, amounts: _Amounts, other_kind: str, other: _Amounts) -> bool:
    """Whether two invoices of one part agree on the amounts both print. Two fee bills: their
    whole total. An order's summary and an invoice: the items, as only the summary has a discount
    the restaurant did not give, or all of the food to the rupee, as the prices in Swiggy's email
    have the tax in them. Two invoices with the food: also the discount, which the parser
    takes from the merchant table (a fee or its tax may be on either of Zomato's tables)."""
    if _bills_only_fees(kind):
        return amounts.charges == other.charges
    same_items = amounts.items == other.items
    if (kind == DocKind.ORDER_SUMMARY) != (other_kind == DocKind.ORDER_SUMMARY):
        return same_items or abs(amounts.food - other.food) < _RUPEE
    return same_items and amounts.discount == other.discount


def _bills_only_fees(doc_kind: str) -> bool:
    return doc_kind == DocKind.FEE_INVOICE or part_of(doc_kind) is not OrderPart.MAIN


def conflict_checked(
    reasons: list[ReviewReason],
    parsed_source: SourceFields | None,
    invoice: ParsedInvoice,
    facts: OrderFacts,
    merchant_id: uuid.UUID | None,
) -> list[ReviewReason]:
    """The invoice's review reasons after the conflict check: ``[conflicting_invoice]`` when
    the invoice (with ``reasons``) is parsed and disagrees with the order's source, else
    ``reasons``. ``parsed_source`` is None when the source is not ``parsed``: then nothing is
    checked."""
    if review_status(reasons) != "parsed" or parsed_source is None:
        return reasons
    if _disagrees(parsed_source, invoice, facts, merchant_id):
        return [ReviewReason.CONFLICTING_INVOICE]
    return reasons


def _disagrees(
    source: SourceFields, invoice: ParsedInvoice, facts: OrderFacts, merchant_id: uuid.UUID | None
) -> bool:
    """True if the invoice and the source of its part differ on a field both print: the amounts,
    and for the main part the order date and the merchant (its GSTIN, or FSSAI when
    unregistered, through its id). A merchant with neither key has no id and cannot be compared,
    so it never disagrees on its own (as ``take_source_fields`` keeps the known merchant). The
    order's date is the main part's, so a fee bill is not held against it. Fees alone and an
    invoice with the food have nothing to compare: the one says nothing the other should."""
    kind = invoice.doc_kind.value
    if _bills_only_fees(source.doc_kind) != _bills_only_fees(kind):
        return False
    if not _amounts_agree(source.doc_kind, source.amounts, kind, _invoice_amounts(invoice)):
        return True
    if _bills_only_fees(kind):
        return False
    both_keyed = source.merchant_id is not None and merchant_id is not None
    return (both_keyed and source.merchant_id != merchant_id) or not _same_moment(
        source.ordered_at,
        source.ordered_at_precision,
        facts.ordered_at,
        facts.ordered_at_precision,
    )


def _same_moment(a: datetime, a_precision: Precision, b: datetime, b_precision: Precision) -> bool:
    """Equal to the minute when both print a time; otherwise on the same IST date (a date-only
    invoice is midnight IST, which says nothing about the time of day)."""
    if a_precision is Precision.MINUTE and b_precision is Precision.MINUTE:
        return a == b
    return a.astimezone(IST).date() == b.astimezone(IST).date()


def _invoice_amounts(invoice: ParsedInvoice) -> _Amounts:
    """The invoice's amounts, as ``read_source_fields`` reads them once it is stored."""
    items = counted_item_total(invoice.items)
    with_food = sum(
        c.amount
        for c in invoice.charges
        if c.kind is ChargeKind.PACKAGING
        or (c.kind is ChargeKind.TAX and c.taxed_charge_kind is None)
    )
    discount = sum(c.amount for c in invoice.charges if c.kind is ChargeKind.DISCOUNT)
    charges = sum(c.amount for c in invoice.charges)
    return _Amounts(items, items + with_food, discount, charges)
