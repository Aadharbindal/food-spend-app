"""SQL over an order's children (its items and charges) that every writer of them shares.

Ingest (``app.db.ingest``) and the user's corrections (``app.db.corrections``) both recompute
the order's totals here, so the totals always follow one rule whoever changed the children.
"""

from __future__ import annotations

import uuid
from typing import LiteralString

from app.db.pool import Conn
from app.parsers.models import ChargeKind
from app.parsers.validation import UNCOUNTED_LINE_KINDS

__all__ = ["recompute_order_totals"]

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
