"""Reads of one of the user's orders with its items and charges, as the user (``as_user``), so
row-level security hides every other user's rows as well as the ``user_id`` predicate does.

The views hold the columns the API returns; the queries select exactly the views' fields, so
adding a column to the answer is one field here.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, fields
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, LiteralString

from psycopg import sql
from psycopg.rows import class_row, dict_row

from app.db.pool import Conn, as_user
from app.identity import Caller
from app.parsers.models import ChargeKind, LineKind

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

__all__ = ["ChargeView", "ItemView", "OrderView", "read_order"]


@dataclass(frozen=True)
class ItemView:
    id: uuid.UUID
    line_no: int
    line_kind: LineKind
    parent_item_id: uuid.UUID | None
    raw_name: str
    variant_raw: str | None
    is_veg: bool | None
    quantity: Decimal
    quantity_unit: str | None
    unit_price: int
    line_total: int

    def __post_init__(self) -> None:
        # The row holds the enum's text; the view holds the enum.
        object.__setattr__(self, "line_kind", LineKind(self.line_kind))


@dataclass(frozen=True)
class ChargeView:
    id: uuid.UUID
    kind: ChargeKind
    label_raw: str
    amount: int
    tax_component: str | None
    tax_rate_bp: int | None
    taxed_charge_kind: str | None
    discount_funder: str | None

    def __post_init__(self) -> None:
        # The row holds the enum's text; the view holds the enum.
        object.__setattr__(self, "kind", ChargeKind(self.kind))


@dataclass(frozen=True)
class OrderView:
    id: uuid.UUID
    platform: str
    brand: str | None
    external_order_id: str
    merchant_name_raw: str | None
    ordered_at: datetime
    ordered_at_precision: str
    currency: str
    completeness: str
    item_total: int
    discount_total: int
    fee_total: int
    tax_total: int
    grand_total: int
    corrected_at: datetime | None
    items: tuple[ItemView, ...]
    charges: tuple[ChargeView, ...]


# OrderView fields that are not columns of the order row.
_CHILDREN = ("items", "charges")


def _select(
    view: type[DataclassInstance], table: LiteralString, key: LiteralString
) -> sql.Composed:
    """``select <the view's columns> from public.<table>`` for one order of one user."""
    columns = [field.name for field in fields(view) if field.name not in _CHILDREN]
    return sql.SQL(
        "select {columns} from {table} where {key} = %(order_id)s and user_id = %(user_id)s"
    ).format(
        columns=sql.SQL(", ").join(sql.Identifier(name) for name in columns),
        table=sql.Identifier("public", table),
        key=sql.Identifier(key),
    )


_ORDER = _select(OrderView, "orders", "id")
_ITEMS = _select(ItemView, "order_items", "order_id") + sql.SQL(" order by line_no")
# Charges have no printed position; creation time, then ID, keeps their order stable.
_CHARGES = _select(ChargeView, "order_charges", "order_id") + sql.SQL(" order by created_at, id")


def read_order(conn: Conn, caller: Caller, order_id: uuid.UUID) -> OrderView | None:
    """The caller's order with its items (by line number) and charges, or None when the caller
    has no such order (another user's is the same None). ``conn`` must be idle and in
    autocommit mode."""
    params = {"order_id": order_id, "user_id": caller.user_id}
    with as_user(conn, caller):
        with conn.cursor(row_factory=dict_row) as cursor:
            order = cursor.execute(_ORDER, params).fetchone()
        if order is None:
            return None
        with conn.cursor(row_factory=class_row(ItemView)) as cursor:
            items = tuple(cursor.execute(_ITEMS, params))
        with conn.cursor(row_factory=class_row(ChargeView)) as cursor:
            charges = tuple(cursor.execute(_CHARGES, params))
    return OrderView(**order, items=items, charges=charges)
