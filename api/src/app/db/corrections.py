"""``PATCH /v1/orders/{id}`` writes: the user's corrections of an order, audited per field
(M2c-1 spec 7.4 and 7.11, M2 design 7.9).

The user is the authority, so the parser's arithmetic rule does not bind, but the table checks
do (``quantity > 0``, ``line_total >= 0``, a discount is never positive, the order totals stay
non-negative). A value they refuse rolls the whole correction back (``InvalidCorrection``).

Each changed field is updated in place and writes one ``order_corrections`` row with its old
and new value as JSON. Then the order is marked corrected (``orders.corrected_at``), so ingest
and reparse never replace its children (spec 7.11), its totals are recomputed from the
children with the aggregate ingest uses, and the user is marked active (``touch_profile``).
Lines are neither added nor removed (v1).

``merchant_name_reports`` and ``merchants`` are never written: a published merchant name comes
from parsed invoices only (ruling R21), never from what a user typed.

Nothing here logs: order contents are the user's personal data.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Final, LiteralString

from psycopg import errors, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.db.errors import NotFound
from app.db.order_children import recompute_order_totals
from app.db.pool import Conn, read_committed_transaction
from app.db.profiles import lock_live_profile, touch_profile

__all__ = [
    "CHARGE_FIELDS",
    "ITEM_FIELDS",
    "MAX_AMOUNT_PAISE",
    "ORDER_FIELDS",
    "InvalidCorrection",
    "LineChange",
    "OrderChanges",
    "correct_order",
]

# The fields a user may correct, by table (M2 design 7.9); each is also its column's name.
ORDER_FIELDS: Final = ("ordered_at", "merchant_name_raw")
ITEM_FIELDS: Final = ("raw_name", "variant_raw", "quantity", "unit_price", "line_total", "is_veg")
CHARGE_FIELDS: Final = ("kind", "amount")

# The largest amount a correction may set, in paise (₹1 crore; the API refuses more): far above
# any food order, and small enough that the sums of an order's lines stay inside bigint, so the
# table checks, not an overflow, decide what a correction may be.
MAX_AMOUNT_PAISE: Final = 1_000_000_000


@dataclass(frozen=True)
class LineChange:
    """New values for some fields of one item or charge of the order."""

    line_id: uuid.UUID
    fields: Mapping[str, object]


@dataclass(frozen=True)
class OrderChanges:
    """New values for the order's own fields and for its lines. Each line appears once."""

    order: Mapping[str, object]
    items: Sequence[LineChange] = ()
    charges: Sequence[LineChange] = ()


class InvalidCorrection(Exception):
    """A table check refused a corrected value, or a value is out of its column's range.
    Nothing was written. ``sqlstate`` says which (23514 or 22003); the database's message is
    not kept, as it quotes the row."""

    def __init__(self, sqlstate: str | None) -> None:
        super().__init__(f"the correction was refused by the database ({sqlstate})")
        self.sqlstate = sqlstate


@dataclass(frozen=True)
class _Table:
    """A table whose rows a correction changes: its correctable fields, and the prefix of its
    rows' field paths (``items.<id>.quantity``; None for the order's own fields)."""

    name: str
    fields: tuple[str, ...]
    path_prefix: str | None


_ORDERS = _Table("orders", ORDER_FIELDS, None)
_ITEMS = _Table("order_items", ITEM_FIELDS, "items")
_CHARGES = _Table("order_charges", CHARGE_FIELDS, "charges")

_MARK_CORRECTED: LiteralString = """
update public.orders set corrected_at = %(now)s
where id = %(order_id)s and user_id = %(user_id)s
"""
_AUDIT: LiteralString = """
insert into public.order_corrections (user_id, order_id, field_path, old_value, new_value, at)
values (%(user_id)s, %(order_id)s, %(field_path)s, %(old_value)s, %(new_value)s, %(now)s)
"""


def correct_order(
    conn: Conn,
    *,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
    changes: OrderChanges,
    now: datetime,
) -> int:
    """Applies the user's changes to their order and returns how many fields changed (0 when
    every new value equals the stored one: then nothing is written, not even ``corrected_at``).

    Runs in its own READ COMMITTED transaction on ``conn`` (idle, autocommit), after the
    profile lock that orders it against uploads and the account deletion. Writes nothing when
    it raises:

    - ``Tombstoned``: the account is being deleted;
    - ``NotFound``: the user has no such order, or a line ID is not one of its lines;
    - ``InvalidCorrection``: a table check or a column's range refused a new value;
    - ``ValueError``: a field that cannot be corrected (a caller's bug, never the user's).
    """
    _require_correctable(_ORDERS, changes.order)
    for table, lines in ((_ITEMS, changes.items), (_CHARGES, changes.charges)):
        for line in lines:
            _require_correctable(table, line.fields)

    audit = {"user_id": user_id, "order_id": order_id, "now": now}
    try:
        with read_committed_transaction(conn):
            lock_live_profile(conn, user_id)
            # Locks the order row as ingest does (FOR NO KEY UPDATE), then reads its lines.
            order = _rows(conn, _ORDERS, audit).get(order_id)
            if order is None:
                raise NotFound
            items = _rows(conn, _ITEMS, audit)
            charges = _rows(conn, _CHARGES, audit)
            if any(item.line_id not in items for item in changes.items) or any(
                charge.line_id not in charges for charge in changes.charges
            ):
                raise NotFound

            changed = _apply(conn, _ORDERS, order_id, order, changes.order, audit)
            for item in changes.items:
                changed += _apply(
                    conn, _ITEMS, item.line_id, items[item.line_id], item.fields, audit
                )
            for charge in changes.charges:
                changed += _apply(
                    conn, _CHARGES, charge.line_id, charges[charge.line_id], charge.fields, audit
                )
            if changed:
                conn.execute(_MARK_CORRECTED, audit)
                recompute_order_totals(conn, order_id, user_id)
                touch_profile(conn, user_id, now)
    except (errors.CheckViolation, errors.NumericValueOutOfRange) as error:
        raise InvalidCorrection(error.sqlstate) from None
    return changed


def _require_correctable(table: _Table, fields: Mapping[str, object]) -> None:
    """Only whitelisted fields reach the SQL: their names become column identifiers."""
    unknown = set(fields) - set(table.fields)
    if unknown:
        raise ValueError(f"fields of {table.name} that cannot be corrected: {sorted(unknown)}")


def _rows(
    conn: Conn, table: _Table, audit: Mapping[str, object]
) -> dict[uuid.UUID, dict[str, Any]]:
    """The order's rows of ``table`` by ID, with their correctable columns. The order row
    itself is locked until commit."""
    is_order = table.path_prefix is None
    query = sql.SQL(
        "select id, {columns} from {table}"
        " where {key} = %(order_id)s and user_id = %(user_id)s{lock}"
    ).format(
        columns=sql.SQL(", ").join(sql.Identifier(name) for name in table.fields),
        table=sql.Identifier("public", table.name),
        key=sql.Identifier("id" if is_order else "order_id"),
        lock=sql.SQL(" for no key update" if is_order else ""),
    )
    with conn.cursor(row_factory=dict_row) as cursor:
        return {row["id"]: row for row in cursor.execute(query, audit)}


def _apply(
    conn: Conn,
    table: _Table,
    row_id: uuid.UUID,
    stored: Mapping[str, Any],
    fields: Mapping[str, object],
    audit: Mapping[str, object],
) -> int:
    """Updates each field of the row whose new value differs from the stored one, with one
    audit row per field; returns how many changed."""
    changed = 0
    for name, new_value in fields.items():
        old_value = stored[name]
        if old_value == new_value:
            continue
        update = sql.SQL(
            "update {table} set {column} = %(value)s where id = %(id)s and user_id = %(user_id)s"
        ).format(table=sql.Identifier("public", table.name), column=sql.Identifier(name))
        conn.execute(update, {"value": new_value, "id": row_id, "user_id": audit["user_id"]})
        conn.execute(
            _AUDIT,
            {
                **audit,
                "field_path": _field_path(table, row_id, name),
                "old_value": Jsonb(_json_value(old_value)),
                "new_value": Jsonb(_json_value(new_value)),
            },
        )
        changed += 1
    return changed


def _field_path(table: _Table, row_id: uuid.UUID, name: str) -> str:
    """``ordered_at`` for the order's own fields, ``items.<id>.quantity`` for a line's."""
    return name if table.path_prefix is None else f"{table.path_prefix}.{row_id}.{name}"


def _json_value(value: object) -> object:
    """A value as the audit stores it: integers, booleans, text and null as they are; a
    quantity as its decimal string (a JSON number could round it); a time in ISO 8601."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value
