"""The conflict rule between an invoice and its order's source, and the review fields it sets
(M2 design 7.3): one rule for ingest and for the rebuild after a source invoice is deleted.

When an invoice and the order's source are both ``parsed`` but disagree on a field both print
(the order date, the merchant, the merchant-table totals), the invoice is ``needs_review`` with
only ``conflicting_invoice``, and its confidence drops accordingly.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, LiteralString

from app.db.order_children import OrderFacts
from app.db.pool import Conn
from app.parsers.models import ChargeKind, ParsedInvoice, ReviewReason
from app.parsers.timeutil import IST, Precision
from app.parsers.validation import compute_confidence, counted_item_total

__all__ = [
    "InvoiceStatus",
    "SourceFields",
    "conflict_checked",
    "read_source_fields",
    "review_confidence",
    "review_status",
]

type InvoiceStatus = Literal["parsed", "needs_review"]


def review_status(reasons: list[ReviewReason]) -> InvoiceStatus:
    return "needs_review" if reasons else "parsed"


def review_confidence(invoice: ParsedInvoice, reasons: list[ReviewReason]) -> float:
    """The parse's confidence, lowered to match when a merge changed its review reasons."""
    return invoice.confidence if reasons == invoice.review_reasons else compute_confidence(reasons)


@dataclass(frozen=True)
class SourceFields:
    """The order fields its source invoice set that the conflict check compares."""

    ordered_at: datetime
    ordered_at_precision: Precision
    merchant_id: uuid.UUID | None
    item_total: int
    discount_total: int


_SOURCE_FIELDS: LiteralString = """
select ordered_at, ordered_at_precision::text, merchant_id, item_total, discount_total
from public.orders
where id = %(order_id)s and user_id = %(user_id)s
"""


def read_source_fields(conn: Conn, order_id: uuid.UUID, user_id: uuid.UUID) -> SourceFields:
    """The order's ``SourceFields`` as stored (the caller holds the order's lock)."""
    params = {"order_id": order_id, "user_id": user_id}
    [(ordered_at, precision, merchant_id, item_total, discount_total)] = conn.execute(
        _SOURCE_FIELDS, params
    )
    return SourceFields(ordered_at, Precision(precision), merchant_id, item_total, discount_total)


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
