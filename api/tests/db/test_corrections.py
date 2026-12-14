"""`correct_order` (M2c-1 spec 7.4) against the real database, as the API role.

Each test's order is made by ingesting a synthetic fixture (`tests/order_support.py`): one
item (quantity 1) with a discount, a fee and its taxes. Each test owns its users.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
from app.api.routers.orders import MAX_AMOUNT_PAISE
from app.db.corrections import InvalidCorrection, LineChange, OrderChanges, correct_order
from tests.db_harness import MakeUser, Stack, TestUser, admin_rows
from tests.order_support import (
    COMBINED,
    NOW,
    charges_of,
    child_sums,
    ingested_order,
    items_of,
    new_order_id,
    order_row,
    order_totals,
    outcome_of,
)
from tests.upload_support import Uploader

from app.db.errors import NotFound
from app.db.pool import Conn
from app.parsers.models import Merchant

pytestmark = pytest.mark.db


@dataclass(frozen=True)
class Order:
    """A test's order as ingest left it: its ID, its one item, and its charges by kind (the
    first one of each kind)."""

    id: uuid.UUID
    item: dict[str, Any]
    charges: dict[str, dict[str, Any]]


def ingested(
    stack: Stack, conn: Conn, user: TestUser, merchant: Merchant, name: str = COMBINED
) -> Order:
    order_id, _ = ingested_order(stack, conn, user, outcome_of(name, merchant, new_order_id()))
    [item] = items_of(stack, order_id)
    charges: dict[str, dict[str, Any]] = {}
    for charge in charges_of(stack, order_id):
        charges.setdefault(charge["kind"], charge)
    return Order(order_id, item, charges)


@pytest.fixture
def user(uploader: Uploader) -> TestUser:
    return uploader()


@pytest.fixture
def order(
    stack: Stack, api_conn: Conn, user: TestUser, printed_merchant: Callable[[], Merchant]
) -> Order:
    return ingested(stack, api_conn, user, printed_merchant())


def correct(conn: Conn, user: TestUser, order_id: uuid.UUID, changes: OrderChanges) -> int:
    return correct_order(conn, user_id=user.id, order_id=order_id, changes=changes, now=NOW)


def corrections(stack: Stack, order_id: uuid.UUID) -> list[tuple[str, Any, Any]]:
    """(field path, old value, new value) of the order's audit rows, by field path."""
    rows = admin_rows(
        stack,
        "select field_path, old_value, new_value from public.order_corrections"
        " where order_id = %s order by field_path",
        (order_id,),
    )
    return [(path, old, new) for path, old, new in rows]


def snapshot(stack: Stack, order_id: uuid.UUID) -> tuple[Any, ...]:
    """Everything a refused correction must leave as it was: the order row and its lines."""
    return (order_row(stack, order_id), items_of(stack, order_id), charges_of(stack, order_id))


def fee_of(order: Order) -> dict[str, Any]:
    """A charge that is neither a discount nor a tax."""
    return next(c for kind, c in order.charges.items() if kind not in ("discount", "tax"))


def item_change(order: Order, **fields: object) -> LineChange:
    return LineChange(uuid.UUID(order.item["id"]), fields)


def charge_change(charge: dict[str, Any], **fields: object) -> LineChange:
    return LineChange(uuid.UUID(charge["id"]), fields)


# --- the golden path -----------------------------------------------------------------------


def test_each_changed_field_writes_one_audit_row(
    stack: Stack, api_conn: Conn, user: TestUser, order: Order
) -> None:
    iid, fee = order.item["id"], fee_of(order)
    cid, old_amount = fee["id"], fee["amount"]
    new_amount = old_amount + 1500
    assert order.item["quantity"] == 1

    changed = correct(
        api_conn,
        user,
        order.id,
        OrderChanges(
            order={},
            items=[item_change(order, quantity=Decimal(2))],
            charges=[charge_change(fee, amount=new_amount)],
        ),
    )

    assert changed == 2
    rows = corrections(stack, order.id)
    assert rows == [
        (f"charges.{cid}.amount", old_amount, new_amount),
        (f"items.{iid}.quantity", "1", "2"),
    ]
    assert admin_rows(
        stack,
        "select distinct user_id, at from public.order_corrections where order_id = %s",
        (order.id,),
    ) == [(user.id, NOW)]
    assert items_of(stack, order.id)[0]["quantity"] == 2
    assert datetime.fromisoformat(order_row(stack, order.id)["corrected_at"]) == NOW


def test_order_fields_are_audited_as_json(
    stack: Stack, api_conn: Conn, user: TestUser, order: Order
) -> None:
    """A time is stored as ISO 8601 text, a cleared text as null, a boolean as itself."""
    before = order_row(stack, order.id)
    new_time = NOW.replace(microsecond=0)

    changed = correct(
        api_conn,
        user,
        order.id,
        OrderChanges(
            order={"ordered_at": new_time, "merchant_name_raw": None},
            items=[item_change(order, variant_raw=None, is_veg=not order.item["is_veg"])],
        ),
    )

    assert changed == 4
    iid = order.item["id"]
    assert corrections(stack, order.id) == [
        (f"items.{iid}.is_veg", order.item["is_veg"], not order.item["is_veg"]),
        (f"items.{iid}.variant_raw", order.item["variant_raw"], None),
        ("merchant_name_raw", before["merchant_name_raw"], None),
        ("ordered_at", before["ordered_at"], new_time.isoformat()),
    ]
    after = order_row(stack, order.id)
    assert (after["merchant_name_raw"], after["ordered_at_precision"]) == (
        None,
        before["ordered_at_precision"],
    )


def test_totals_are_recomputed_from_the_children(
    stack: Stack, api_conn: Conn, user: TestUser, order: Order
) -> None:
    discount = order.charges["discount"]

    correct(
        api_conn,
        user,
        order.id,
        OrderChanges(
            order={},
            items=[item_change(order, line_total=order.item["line_total"] + 10000)],
            charges=[charge_change(discount, amount=discount["amount"] - 500)],
        ),
    )

    totals = order_totals(stack, order.id)
    assert totals == child_sums(stack, order.id)
    assert totals["item_total"] == order.item["line_total"] + 10000
    assert totals["discount_total"] == discount["amount"] - 500


def test_no_op_patch_writes_nothing(
    stack: Stack, api_conn: Conn, user: TestUser, order: Order
) -> None:
    before = snapshot(stack, order.id)
    tax = order.charges["tax"]

    changed = correct(
        api_conn,
        user,
        order.id,
        OrderChanges(
            order={"merchant_name_raw": before[0]["merchant_name_raw"]},
            items=[item_change(order, quantity=Decimal("1.000"), raw_name=order.item["raw_name"])],
            charges=[charge_change(tax, kind="tax", amount=tax["amount"])],
        ),
    )

    assert changed == 0
    assert corrections(stack, order.id) == []
    assert snapshot(stack, order.id) == before
    assert before[0]["corrected_at"] is None


def test_correction_never_writes_merchant_name_reports(
    stack: Stack, api_conn: Conn, user: TestUser, order: Order
) -> None:
    def published() -> tuple[Any, ...]:
        reports = admin_rows(
            stack,
            "select to_jsonb(r) from public.merchant_name_reports r where user_id = %s",
            (user.id,),
        )
        merchant = admin_rows(
            stack,
            "select to_jsonb(m) from public.merchants m"
            " where id = (select merchant_id from public.orders where id = %s)",
            (order.id,),
        )
        return reports, merchant

    before = published()
    assert before[0] and before[1]

    correct(api_conn, user, order.id, OrderChanges(order={"merchant_name_raw": "My Own Name"}))

    assert order_row(stack, order.id)["merchant_name_raw"] == "My Own Name"
    assert published() == before


# --- refusals ------------------------------------------------------------------------------


def test_line_of_another_order_is_not_found(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    order: Order,
    printed_merchant: Callable[[], Merchant],
) -> None:
    other = ingested(stack, api_conn, user, printed_merchant())
    before = snapshot(stack, order.id), snapshot(stack, other.id)

    with pytest.raises(NotFound):
        correct(
            api_conn,
            user,
            order.id,
            # A valid change of this order's item comes first: it must not stay either.
            OrderChanges(
                order={"merchant_name_raw": "Changed"},
                items=[item_change(order, quantity=Decimal(3))],
                charges=[charge_change(fee_of(other), amount=0)],
            ),
        )

    assert (snapshot(stack, order.id), snapshot(stack, other.id)) == before
    assert corrections(stack, order.id) == corrections(stack, other.id) == []


def test_another_users_order_is_not_found(
    stack: Stack, api_conn: Conn, uploader: Uploader, order: Order
) -> None:
    stranger = uploader()
    before = snapshot(stack, order.id)

    for order_id in (order.id, uuid.uuid4()):
        with pytest.raises(NotFound):
            correct(api_conn, stranger, order_id, OrderChanges(order={"merchant_name_raw": "X"}))

    assert snapshot(stack, order.id) == before
    assert corrections(stack, order.id) == []


def test_a_field_that_cannot_be_corrected_is_a_bug(api_conn: Conn, make_user: MakeUser) -> None:
    """Field names become column identifiers, so only the whitelisted ones are accepted."""
    user = make_user()
    for changes in (
        OrderChanges(order={"grand_total": 0}),
        OrderChanges(order={}, items=[LineChange(uuid.uuid4(), {"line_no": 2})]),
        OrderChanges(order={}, charges=[LineChange(uuid.uuid4(), {"label_raw": "x"})]),
    ):
        with pytest.raises(ValueError, match="cannot be corrected"):
            correct(api_conn, user, uuid.uuid4(), changes)


def charge_correction(
    pick: Callable[[Order], dict[str, Any]], **fields: object
) -> Callable[[Order], OrderChanges]:
    """The change of these fields of the charge ``pick`` chooses from the test's order."""
    return lambda o: OrderChanges(order={}, charges=[charge_change(pick(o), **fields)])


def discount(order: Order) -> dict[str, Any]:
    return order.charges["discount"]


def tax(order: Order) -> dict[str, Any]:
    return order.charges["tax"]


@pytest.mark.parametrize(
    ("change", "sqlstate"),
    [
        pytest.param(charge_correction(discount, amount=100), "23514", id="positive_discount"),
        pytest.param(charge_correction(tax, kind="delivery"), "23514", id="tax_as_delivery"),
        pytest.param(
            charge_correction(discount, amount=-MAX_AMOUNT_PAISE),
            "23514",
            id="grand_total_below_zero",
        ),
        pytest.param(charge_correction(fee_of, amount=2**63), "22003", id="amount_past_bigint"),
    ],
)
def test_correction_refused_by_a_table_check_raises_invalid_correction_and_writes_nothing(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    order: Order,
    change: Callable[[Order], OrderChanges],
    sqlstate: str,
) -> None:
    before = snapshot(stack, order.id)

    with pytest.raises(InvalidCorrection) as refused:
        correct(api_conn, user, order.id, change(order))

    assert refused.value.sqlstate == sqlstate
    assert corrections(stack, order.id) == []
    assert snapshot(stack, order.id) == before
