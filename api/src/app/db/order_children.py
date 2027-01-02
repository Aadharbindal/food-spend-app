"""An order's children (its items and charges) and the order fields its source invoice sets:
the SQL every writer of them shares.

- Ingest (``app.db.ingest``) makes a new or better-ranked invoice the order's source.
- The rebuild (``app.db.rebuild``) makes the next invoice the source when the source invoice is
  deleted (and M2c-2's re-parse rebuilds from the same source).
- The user's corrections (``app.db.corrections``) recompute the totals after an edit.

So the children are written, ranked and totalled by one rule, whoever changed them.

An order has parts (``OrderPart``): the food, the delivery and the platform's own fee. Each
of Zomato's files is about the whole order, so its orders have only the main part, and the best
file is its source. Swiggy Limited bills each
in a PDF of its own; each part then has its own source invoice, and ranking, conflicts and
rebuilds work within a part. The order's date and merchant are the main part's; its totals add
up all parts. An invoice about the whole order (``covers_order``: Swiggy's email) is the source of
all of it: then no other part has lines, or its fees would count twice.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import LiteralString

from app.db.pool import Conn
from app.parsers.models import ChargeKind, DocKind, ParsedInvoice
from app.parsers.timeutil import Precision
from app.parsers.validation import UNCOUNTED_LINE_KINDS

__all__ = [
    "Completeness",
    "CurrentSource",
    "OrderFacts",
    "OrderPart",
    "SourceRank",
    "clear_corrected",
    "clear_merchant",
    "covers_order",
    "current_sources",
    "delete_children",
    "enum_value",
    "fill_merchant",
    "kinds_of",
    "order_facts",
    "order_fields",
    "part_of",
    "parts_billed",
    "recompute_order_totals",
    "source_rank",
    "summarise_order",
    "take_source_fields",
    "write_children",
]

# (how much the doc kind says of the order, status is parsed): tuples compare element by element, so
# the summary outranks every invoice, also when it needs review: only it has the total that was paid
# (a restaurant's own packaging, say, is on no invoice of Zomato's). Then the food with its fees
# outranks the food alone, and that the fees alone; then parsed outranks needs review.
type SourceRank = tuple[int, bool]
_EXTENT: Mapping[str, int] = {
    DocKind.ORDER_SUMMARY: 3,
    DocKind.COMBINED: 2,
    DocKind.FEE_INVOICE: 0,
}
_FOOD_ALONE = 1
_WHOLE_ORDER = (DocKind.COMBINED, DocKind.ORDER_SUMMARY)


def source_rank(doc_kind: str, status: str) -> SourceRank:
    """How good a source an invoice of this doc kind and status is (higher is better)."""
    return (_EXTENT.get(doc_kind, _FOOD_ALONE), status == "parsed")


class OrderPart(StrEnum):
    """What of an order an invoice bills."""

    MAIN = "main"  # the food, with every fee the same PDF bills; any file of a Zomato order
    DELIVERY = "delivery"
    FEE = "fee"  # the platform's own


_FEE_PARTS: Mapping[str, OrderPart] = {
    DocKind.DELIVERY_FEE_INVOICE: OrderPart.DELIVERY,
    DocKind.PLATFORM_FEE_INVOICE: OrderPart.FEE,
}


def part_of(doc_kind: str) -> OrderPart:
    """The part an invoice of this doc kind bills."""
    return _FEE_PARTS.get(doc_kind, OrderPart.MAIN)


def covers_order(doc_kind: str) -> bool:
    """Whether an invoice of this doc kind is about the whole order, every fee included."""
    return doc_kind in _WHOLE_ORDER


def parts_billed(doc_kind: str) -> tuple[OrderPart, ...]:
    """The parts whose lines come from an invoice of this doc kind once it is a source; the main
    one first."""
    return tuple(OrderPart) if covers_order(doc_kind) else (part_of(doc_kind),)


def kinds_of(part: OrderPart) -> list[str]:
    """The doc kinds that bill the part."""
    return [kind.value for kind in DocKind if part_of(kind) is part]


# The invoices the order's child rows name: one for each part it has.
_CURRENT_SOURCES: LiteralString = """
select id, doc_kind::text, status::text, brand::text from public.invoices
where user_id = %(user_id)s and id in (
  select source_invoice_id from public.order_items
  where order_id = %(order_id)s and user_id = %(user_id)s
  union
  select source_invoice_id from public.order_charges
  where order_id = %(order_id)s and user_id = %(user_id)s
)
"""


@dataclass(frozen=True)
class CurrentSource:
    """The source invoice of one part of the order, as its row has it."""

    invoice_id: uuid.UUID
    doc_kind: str
    status: str
    brand: str | None

    @property
    def rank(self) -> SourceRank:
        return source_rank(self.doc_kind, self.status)


def current_sources(
    conn: Conn, user_id: uuid.UUID, order_id: uuid.UUID
) -> dict[OrderPart, CurrentSource]:
    """The source invoice of each part the order has children of."""
    rows = conn.execute(_CURRENT_SOURCES, {"user_id": user_id, "order_id": order_id}).fetchall()
    return {part_of(row[1]): CurrentSource(*row) for row in rows}


# --- the order fields a source sets ------------------------------------------------------------


@dataclass(frozen=True)
class OrderFacts:
    """The invoice fields an order cannot exist without, all present."""

    external_order_id: str
    ordered_at: datetime
    ordered_at_precision: Precision
    grand_total: int


def order_facts(invoice: ParsedInvoice) -> OrderFacts | None:
    """The fields an order needs, or None if any is missing."""
    if (
        invoice.external_order_id == ""
        or invoice.ordered_at is None
        or invoice.ordered_at_precision is None
        or invoice.grand_total is None
    ):
        return None
    return OrderFacts(
        invoice.external_order_id,
        invoice.ordered_at,
        invoice.ordered_at_precision,
        invoice.grand_total,
    )


class Completeness(StrEnum):
    """Which of an order's bills are here."""

    COMPLETE = "complete"
    MERCHANT_ONLY = "merchant_only"  # the food, without a bill for the delivery
    FEES_ONLY = "fees_only"  # the food bill is missing


def _completeness(doc_kinds: Collection[str]) -> Completeness:
    """From the doc kinds of the order's source invoices."""
    parts = {part_of(kind) for kind in doc_kinds}
    if OrderPart.MAIN not in parts or DocKind.FEE_INVOICE in doc_kinds:
        return Completeness.FEES_ONLY
    if any(map(covers_order, doc_kinds)) or OrderPart.DELIVERY in parts:
        return Completeness.COMPLETE
    return Completeness.MERCHANT_ONLY


def order_fields(
    user_id: uuid.UUID,
    invoice: ParsedInvoice,
    facts: OrderFacts,
    merchant_id: uuid.UUID | None,
) -> dict[str, object]:
    """The order's key, and the fields it takes from its source invoice."""
    return {
        "user_id": user_id,
        "platform": invoice.platform.value,
        "external_order_id": facts.external_order_id,
        "currency": invoice.currency,
        "merchant_id": merchant_id,
        "merchant_name_raw": None if invoice.merchant is None else invoice.merchant.name_raw,
        "merchant_city": None if invoice.merchant is None else invoice.merchant.city,
        "ordered_at": facts.ordered_at,
        "ordered_at_precision": facts.ordered_at_precision.value,
        "completeness": _completeness({invoice.doc_kind}).value,
        "brand": enum_value(invoice.brand),
    }


# A source that prints no merchant (its header did not read) keeps the merchant the order knew
# when ingest adopts it: a missing merchant is not a different one. A rebuild takes every field
# from its new source instead.
_TAKE_SOURCE_FIELDS: LiteralString = """
update public.orders set
  merchant_id = case when %(keep_known_merchant)s::boolean
    then coalesce(%(merchant_id)s::uuid, merchant_id) else %(merchant_id)s::uuid end,
  merchant_name_raw = case when %(keep_known_merchant)s::boolean
    then coalesce(%(merchant_name_raw)s::text, merchant_name_raw)
    else %(merchant_name_raw)s::text end,
  merchant_city = case when %(keep_known_merchant)s::boolean
    then coalesce(%(merchant_city)s::text, merchant_city) else %(merchant_city)s::text end,
  currency = %(currency)s,
  ordered_at = %(ordered_at)s,
  ordered_at_precision = %(ordered_at_precision)s,
  completeness = %(completeness)s
where id = %(order_id)s and user_id = %(user_id)s
"""


def take_source_fields(
    conn: Conn, adopt: Mapping[str, object], *, keep_known_merchant: bool
) -> None:
    """Sets the order's date, merchant, currency and completeness from the source invoice of its
    main part: ``adopt`` is ``order_fields`` with the ``order_id``. ``keep_known_merchant``
    (ingest) keeps the order's merchant when the source prints none; without it (a rebuild)
    every field is the source's."""
    conn.execute(_TAKE_SOURCE_FIELDS, {**adopt, "keep_known_merchant": keep_known_merchant})


_FILL_MERCHANT: LiteralString = """
update public.orders set
  merchant_id = coalesce(merchant_id, %(merchant_id)s::uuid),
  merchant_name_raw = coalesce(merchant_name_raw, %(merchant_name_raw)s::text),
  merchant_city = coalesce(merchant_city, %(merchant_city)s::text)
where id = %(order_id)s and user_id = %(user_id)s
"""
_CLEAR_MERCHANT: LiteralString = """
update public.orders set merchant_id = null, merchant_name_raw = null, merchant_city = null
where id = %(order_id)s and user_id = %(user_id)s
"""
_CLEAR_CORRECTED: LiteralString = """
update public.orders set corrected_at = null where id = %(order_id)s and user_id = %(user_id)s
"""


def fill_merchant(conn: Conn, adopt: Mapping[str, object]) -> None:
    """Sets only what the order does not know of its merchant: from the food bill of an order the
    user corrected while only its fee bills were here (what the user typed stays), or of one whose
    source, its email, prints less."""
    conn.execute(_FILL_MERCHANT, adopt)


def clear_merchant(conn: Conn, order_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """The order's food bill is gone, and the restaurant with it."""
    conn.execute(_CLEAR_MERCHANT, {"order_id": order_id, "user_id": user_id})


def clear_corrected(conn: Conn, order_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """The lines the user corrected are gone (M2c-1 spec 7.11): the corrections stay only as the
    audit trail."""
    conn.execute(_CLEAR_CORRECTED, {"order_id": order_id, "user_id": user_id})


_SUMMARISE: LiteralString = """
update public.orders set completeness = %(completeness)s, brand = %(brand)s
where id = %(order_id)s and user_id = %(user_id)s
"""


def summarise_order(conn: Conn, order_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """After the order's children changed: its totals, and what its source invoices together say
    (completeness and brand). An order without children keeps what its invoice said."""
    recompute_order_totals(conn, order_id, user_id)
    sources = current_sources(conn, user_id, order_id).values()
    if not sources:
        return
    params = {
        "completeness": _completeness({source.doc_kind for source in sources}).value,
        "brand": next((source.brand for source in sources if source.brand), None),
        "order_id": order_id,
        "user_id": user_id,
    }
    conn.execute(_SUMMARISE, params)


# --- items and charges ---------------------------------------------------------------------

_OF_THE_PART: LiteralString = """
where order_id = %(order_id)s and user_id = %(user_id)s and source_invoice_id in (
  select id from public.invoices
  where order_id = %(order_id)s and user_id = %(user_id)s
    and doc_kind = any(%(kinds)s::public.doc_kind[])
)
"""
_DELETE_ITEMS: LiteralString = "delete from public.order_items" + _OF_THE_PART  # noqa: S608 - constants
_DELETE_CHARGES: LiteralString = (
    "delete from public.order_charges" + _OF_THE_PART  # noqa: S608 - constants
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


def enum_value(member: StrEnum | None) -> str | None:
    """The member's stored text, or None."""
    return None if member is None else member.value


def delete_children(
    conn: Conn, order_id: uuid.UUID, user_id: uuid.UUID, parts: Collection[OrderPart]
) -> None:
    """Deletes the items and charges of these parts of the order, in the caller's transaction."""
    kinds = [kind for part in parts for kind in kinds_of(part)]
    params = {"order_id": order_id, "user_id": user_id, "kinds": kinds}
    conn.execute(_DELETE_ITEMS, params)
    conn.execute(_DELETE_CHARGES, params)


def write_children(
    conn: Conn,
    *,
    order_id: uuid.UUID,
    user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    invoice: ParsedInvoice,
) -> None:
    """Inserts the invoice's items and charges as the order's children, naming the invoice as
    their source, in the caller's transaction. The order must have no children of the parts it
    bills (``parts_billed``) left."""
    owner = {"order_id": order_id, "user_id": user_id, "source_invoice_id": invoice_id}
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
                    "tax_component": enum_value(charge.tax_component),
                    "taxed_charge_kind": enum_value(charge.taxed_charge_kind),
                    "discount_funder": enum_value(charge.discount_funder),
                }
                for charge in invoice.charges
            ],
        )


# --- totals --------------------------------------------------------------------------------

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


def recompute_order_totals(conn: Conn, order_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Sets the order's totals from its current children, in the caller's transaction. The
    ``orders`` checks (``item_total >= 0``, ``discount_total <= 0``, ``grand_total >= 0``)
    apply to the result, and a sum past the ``bigint`` range fails with 22003."""
    conn.execute(
        _RECOMPUTE_TOTALS,
        {
            "order_id": order_id,
            "user_id": user_id,
            "uncounted": sorted(kind.value for kind in UNCOUNTED_LINE_KINDS),
            "discount": ChargeKind.DISCOUNT.value,
            "tax": ChargeKind.TAX.value,
        },
    )
