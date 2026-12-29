"""An order billed in several PDFs (`app.db.order_children.OrderPart`): the bills of one Toing
order, ingested into the real database as the API role.

The three fixtures print one order ID; orders belong to a user, so tests never share one.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from itertools import permutations
from typing import Any

import pytest
from tests.db_harness import MakeUser, Stack, TestUser, give_consent
from tests.order_support import (
    NOW,
    TOING_BILLS,
    TOING_DELIVERY,
    TOING_FEE,
    TOING_FOOD,
    charges_of,
    child_sums,
    children_sources,
    fixture_outcome,
    invoice_row,
    invoice_state,
    items_of,
    order_row,
    order_totals,
    outcome_of,
    random_user_key,
    run_ingest,
)

from app.config import Settings
from app.db.corrections import LineChange, OrderChanges, correct_order
from app.db.pool import Conn
from app.parsers.models import DocKind, Merchant, ParsedInvoice, ReviewReason
from app.parsers.validation import compute_confidence

pytestmark = pytest.mark.db

type AddBill = Callable[..., tuple[uuid.UUID, uuid.UUID]]


def printed(name: str) -> ParsedInvoice:
    invoice = fixture_outcome(name).invoice
    assert invoice is not None
    return invoice


def bill_total(name: str) -> int:
    invoice = printed(name)
    return sum(i.line_total for i in invoice.items) + sum(c.amount for c in invoice.charges)


@pytest.fixture
def user(stack: Stack, stack_settings: Settings, make_user: MakeUser) -> TestUser:
    user = make_user()
    give_consent(stack, stack_settings, user)
    return user


@pytest.fixture
def merchant(printed_merchant: Callable[..., Merchant]) -> Merchant:
    return printed_merchant()


@pytest.fixture
def add_bill(stack: Stack, api_conn: Conn, user: TestUser, merchant: Merchant) -> AddBill:
    """`add_bill(name, **changes)`: (order ID, invoice ID) after ingesting that bill, with any
    invoice fields changed. The food bill prints this test's own merchant."""

    def add(name: str, **changes: Any) -> tuple[uuid.UUID, uuid.UUID]:
        printed_on_it = merchant if name == TOING_FOOD else None
        outcome = outcome_of(name, printed_on_it, printed(name).external_order_id, **changes)
        invoice_id = invoice_row(stack, user)
        result = run_ingest(api_conn, user, invoice_id, outcome, random_user_key())
        assert result.order_id is not None
        return result.order_id, invoice_id

    return add


@pytest.mark.parametrize("names", list(permutations(TOING_BILLS)), ids="-".join)
def test_the_bills_add_up_to_one_order_in_any_order(
    stack: Stack, add_bill: AddBill, merchant: Merchant, names: tuple[str, ...]
) -> None:
    added = [add_bill(name) for name in names]

    [order_id] = {order_id for order_id, _ in added}
    order = order_row(stack, order_id)
    assert order["grand_total"] == sum(bill_total(name) for name in TOING_BILLS)
    assert order_totals(stack, order_id) == child_sums(stack, order_id)
    assert (order["platform"], order["brand"]) == ("swiggy", "toing")
    assert order["completeness"] == "complete"
    assert order["merchant_name_raw"] == merchant.name_raw
    assert datetime.fromisoformat(order["ordered_at"]) == printed(TOING_FOOD).ordered_at
    assert children_sources(stack, order_id) == {str(invoice_id) for _, invoice_id in added}
    assert {invoice_state(stack, invoice_id)["status"] for _, invoice_id in added} == {"parsed"}


@pytest.mark.parametrize(
    ("names", "completeness", "brand"),
    [
        ((TOING_FOOD,), "merchant_only", "toing"),
        ((TOING_FOOD, TOING_FEE), "merchant_only", "toing"),
        ((TOING_FOOD, TOING_DELIVERY), "complete", "toing"),
        ((TOING_FEE,), "fees_only", "toing"),
        # The delivery bill has Swiggy's own logo: it does not say which app it was.
        ((TOING_DELIVERY,), "fees_only", None),
        ((TOING_DELIVERY, TOING_FEE), "fees_only", "toing"),
    ],
)
def test_an_order_says_which_bills_it_has(
    stack: Stack, add_bill: AddBill, names: tuple[str, ...], completeness: str, brand: str | None
) -> None:
    order_id = {add_bill(name)[0] for name in names}.pop()

    order = order_row(stack, order_id)
    assert (order["completeness"], order["brand"]) == (completeness, brand)
    assert order["grand_total"] == sum(bill_total(name) for name in names)
    assert (order["merchant_name_raw"] is None) == (TOING_FOOD not in names)


@pytest.mark.parametrize("name", TOING_BILLS)
def test_a_second_copy_of_a_bill_never_counts_twice(
    stack: Stack, add_bill: AddBill, name: str
) -> None:
    first = {bill: add_bill(bill) for bill in TOING_BILLS}
    order_id, _ = first[name]
    before = order_row(stack, order_id)

    again, copy = add_bill(name)

    assert again == order_id
    assert order_row(stack, order_id) == before
    assert children_sources(stack, order_id) == {str(invoice) for _, invoice in first.values()}
    assert invoice_state(stack, copy)["status"] == "parsed"


def test_a_bill_is_checked_only_against_its_own_part(stack: Stack, add_bill: AddBill) -> None:
    """The delivery may be billed on another day than the food; two delivery bills of different
    amounts disagree, and the first one stays."""
    order_id, _ = add_bill(TOING_FOOD)
    next_day = printed(TOING_DELIVERY).ordered_at + timedelta(days=1)
    _, delivery = add_bill(TOING_DELIVERY, ordered_at=next_day)
    assert invoice_state(stack, delivery)["status"] == "parsed"
    before = order_row(stack, order_id)

    [fee, *taxes] = [charge.model_dump() for charge in printed(TOING_DELIVERY).charges]
    _, other = add_bill(TOING_DELIVERY, charges=[fee | {"amount": fee["amount"] + 100}, *taxes])

    assert invoice_state(stack, other)["review_reasons"] == ["conflicting_invoice"]
    assert order_row(stack, order_id) == before
    assert str(other) not in children_sources(stack, order_id)


def test_a_better_bill_replaces_only_its_own_part(stack: Stack, add_bill: AddBill) -> None:
    order_id, food = add_bill(TOING_FOOD)
    reasons = (ReviewReason.NEW_FINGERPRINT,)
    unsure = {"review_reasons": reasons, "confidence": compute_confidence(reasons)}
    _, first = add_bill(TOING_DELIVERY, **unsure)
    assert children_sources(stack, order_id) == {str(food), str(first)}
    items = items_of(stack, order_id)

    _, better = add_bill(TOING_DELIVERY)

    assert children_sources(stack, order_id) == {str(food), str(better)}
    assert items_of(stack, order_id) == items
    assert order_row(stack, order_id)["grand_total"] == sum(
        bill_total(name) for name in (TOING_FOOD, TOING_DELIVERY)
    )


def test_a_corrected_order_takes_a_new_part_and_keeps_the_corrections(
    stack: Stack, api_conn: Conn, user: TestUser, add_bill: AddBill
) -> None:
    order_id, _ = add_bill(TOING_FOOD)
    [item] = items_of(stack, order_id)
    change = LineChange(uuid.UUID(item["id"]), {"line_total": item["line_total"] + 500})
    changes = OrderChanges({"merchant_name_raw": "My Kitchen"}, items=[change])
    correct_order(api_conn, user_id=user.id, order_id=order_id, changes=changes, now=NOW)

    _, delivery = add_bill(TOING_DELIVERY)
    _, second_food = add_bill(TOING_FOOD)

    order = order_row(stack, order_id)
    assert order["merchant_name_raw"] == "My Kitchen"
    assert order["corrected_at"] is not None
    assert order["completeness"] == "complete"
    assert [i["line_total"] for i in items_of(stack, order_id)] == [item["line_total"] + 500]
    assert order["grand_total"] == 500 + sum(
        bill_total(name) for name in (TOING_FOOD, TOING_DELIVERY)
    )
    assert order_totals(stack, order_id) == child_sums(stack, order_id)
    sources = children_sources(stack, order_id)
    assert str(delivery) in sources
    assert str(second_food) not in sources


def test_the_food_bill_of_a_corrected_order_adds_what_is_not_known(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    add_bill: AddBill,
    merchant: Merchant,
) -> None:
    order_id, _ = add_bill(TOING_DELIVERY)
    mine = printed(TOING_DELIVERY).ordered_at - timedelta(days=3)
    changes = OrderChanges({"ordered_at": mine})
    correct_order(api_conn, user_id=user.id, order_id=order_id, changes=changes, now=NOW)

    add_bill(TOING_FOOD)

    order = order_row(stack, order_id)
    assert datetime.fromisoformat(order["ordered_at"]) == mine
    assert order["merchant_name_raw"] == merchant.name_raw
    assert order["merchant_id"] is not None
    assert len(items_of(stack, order_id)) == len(printed(TOING_FOOD).items)


def test_the_kinds_of_bill_are_stored(stack: Stack, add_bill: AddBill) -> None:
    kinds: dict[str, str] = {}
    order_id = None
    for name in TOING_BILLS:
        order_id, invoice_id = add_bill(name)
        kinds[name] = invoice_state(stack, invoice_id)["doc_kind"]
    assert kinds == {
        TOING_FOOD: DocKind.MERCHANT_TAX_INVOICE,
        TOING_DELIVERY: DocKind.DELIVERY_FEE_INVOICE,
        TOING_FEE: DocKind.PLATFORM_FEE_INVOICE,
    }
    assert "quick_mode" in {charge["kind"] for charge in charges_of(stack, order_id)}
