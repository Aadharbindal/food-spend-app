"""An order's children (its items and charges) and the order fields its source invoice sets:
the SQL every writer of them shares.

- Ingest (``app.db.ingest``) makes a new or better-ranked invoice the order's source.
- The rebuild (``app.db.rebuild``) makes the next invoice the source when the source invoice is
  deleted (and M2c-2's re-parse rebuilds from the same source).
- The user's corrections (``app.db.corrections``) recompute the totals after an edit.

So the children are written, ranked and totalled by one rule, whoever changed them.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import LiteralString

from app.db.pool import Conn
from app.parsers.models import ChargeKind, DocKind, ParsedInvoice
from app.parsers.timeutil import Precision
from app.parsers.validation import UNCOUNTED_LINE_KINDS

__all__ = [
    "CurrentSource",
    "OrderFacts",
    "SourceRank",
    "current_source",
    "delete_children",
    "enum_value",
    "order_facts",
    "order_fields",
    "recompute_order_totals",
    "source_rank",
    "take_source_fields",
    "write_children",
]

# (doc kind is combined, status is parsed): tuples compare element by element, so a combined
# invoice outranks any other kind, then a parsed one outranks one that needs review.
type SourceRank = tuple[bool, bool]


def source_rank(doc_kind: str, status: str) -> SourceRank:
    """How good a source an invoice of this doc kind and status is (higher is better)."""
    return (doc_kind == DocKind.COMBINED.value, status == "parsed")


# The source is the invoice every child row of the order names (there is only one).
_CURRENT_SOURCE: LiteralString = """
select id, doc_kind::text, status::text from public.invoices
where user_id = %(user_id)s and id = (
  select source_invoice_id from public.order_items
  where order_id = %(order_id)s and user_id = %(user_id)s
  union all
  select source_invoice_id from public.order_charges
  where order_id = %(order_id)s and user_id = %(user_id)s
  limit 1
)
"""


@dataclass(frozen=True)
class CurrentSource:
    """The order's current source invoice and its rank, from its stored doc kind and status."""

    invoice_id: uuid.UUID
    rank: SourceRank


def current_source(conn: Conn, user_id: uuid.UUID, order_id: uuid.UUID) -> CurrentSource | None:
    """The order's current source invoice, or None when the order has no children (so no
    source)."""
    row = conn.execute(_CURRENT_SOURCE, {"user_id": user_id, "order_id": order_id}).fetchone()
    return None if row is None else CurrentSource(row[0], source_rank(row[1], row[2]))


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


def order_fields(
    user_id: uuid.UUID,
    invoice: ParsedInvoice,
    facts: OrderFacts,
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
        "merchant_city": None if invoice.merchant is None else invoice.merchant.city,
        "ordered_at": facts.ordered_at,
        "ordered_at_precision": facts.ordered_at_precision.value,
        "completeness": completeness,
    }


# A source that prints no merchant (its header did not read) keeps the merchant the order knew
# when ingest adopts it: a missing merchant is not a different one. A rebuild takes every field
# from its new source instead, and clears ``corrected_at``: the user's corrections were made on
# the deleted source invoice (M2c-1 spec 7.11), and stay only as the audit trail.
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
  completeness = %(completeness)s,
  corrected_at = case when %(keep_known_merchant)s::boolean then corrected_at end
where id = %(order_id)s and user_id = %(user_id)s
"""


def take_source_fields(
    conn: Conn, adopt: Mapping[str, object], *, keep_known_merchant: bool
) -> None:
    """Sets the order's date, merchant, currency and completeness from its source invoice:
    ``adopt`` is ``order_fields`` with the ``order_id``. ``keep_known_merchant`` (ingest)
    keeps the order's merchant when the source prints none; without it (a rebuild) every field
    is the source's and ``corrected_at`` is cleared."""
    conn.execute(_TAKE_SOURCE_FIELDS, {**adopt, "keep_known_merchant": keep_known_merchant})


# --- items and charges ---------------------------------------------------------------------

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


def enum_value(member: StrEnum | None) -> str | None:
    """The member's stored text, or None."""
    return None if member is None else member.value


def delete_children(conn: Conn, order_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Deletes the order's items and charges, in the caller's transaction."""
    conn.execute(_DELETE_ITEMS, (order_id, user_id))
    conn.execute(_DELETE_CHARGES, (order_id, user_id))


def write_children(
    conn: Conn,
    *,
    order_id: uuid.UUID,
    user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    invoice: ParsedInvoice,
) -> None:
    """Inserts the invoice's items and charges as the order's children, naming the invoice as
    their source, in the caller's transaction. The order must have no children left."""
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
