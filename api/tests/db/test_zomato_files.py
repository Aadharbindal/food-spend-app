"""The files Zomato gives of one order (its invoice, with or without the food, and the order's
summary), ingested into the real database as the API role: one order, and nothing counted twice."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from itertools import permutations
from typing import Any

import pytest
from tests.db_harness import MakeUser, Stack, TestUser, give_consent
from tests.order_support import (
    COMBINED,
    NOW,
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
from app.db.corrections import OrderChanges, correct_order
from app.db.order_children import source_rank
from app.db.pool import Conn
from app.parsers.charges import fee_charge
from app.parsers.models import ChargeKind, Merchant, ParsedInvoice, ReviewReason
from app.parsers.validation import compute_confidence

FEES = "zomato_fees_only"
SUMMARY = "zomato_summary"
ORDER_ID = "8000000020"

type AddFile = Callable[..., tuple[uuid.UUID, uuid.UUID]]


def printed(name: str) -> ParsedInvoice:
    invoice = fixture_outcome(name).invoice
    assert invoice is not None
    return invoice


FOOD_ITEMS = [item.model_dump() for item in printed(SUMMARY).items]


@pytest.fixture
def user(stack: Stack, stack_settings: Settings, make_user: MakeUser) -> TestUser:
    user = make_user()
    give_consent(stack, stack_settings, user)
    return user


@pytest.fixture
def merchant(printed_merchant: Callable[..., Merchant]) -> Merchant:
    return printed_merchant()


@pytest.fixture
def add_file(stack: Stack, api_conn: Conn, user: TestUser, merchant: Merchant) -> AddFile:
    """`add_file(name, **changes)`: (order ID, invoice ID) after ingesting that file as one of
    this test's order, with any invoice fields changed. The invoice with the food has the
    summary's dishes, as the real two agree."""

    def add(name: str, **changes: Any) -> tuple[uuid.UUID, uuid.UUID]:
        at = printed(name)
        if name == COMBINED:
            changes = {"items": FOOD_ITEMS, "charges": food_charges()} | changes
        printed_on_it = {
            COMBINED: merchant,
            SUMMARY: merchant.model_copy(update={"gstin": None, "fssai": None}),
        }.get(name)
        changes = {"ordered_at": at.ordered_at} | changes
        outcome = outcome_of(name, printed_on_it, ORDER_ID, **changes)
        invoice_id = invoice_row(stack, user)
        result = run_ingest(api_conn, user, invoice_id, outcome, random_user_key())
        assert result.order_id is not None
        return result.order_id, invoice_id

    return add


def food_charges() -> list[dict[str, Any]]:
    """The food invoice's charges without its discount."""
    charges = printed(COMBINED).charges
    return [c.model_dump() for c in charges if c.kind is not ChargeKind.DISCOUNT]


def test_the_summary_is_the_best_source_and_fees_alone_the_last() -> None:
    best_first = [
        source_rank("order_summary", "parsed"),
        source_rank("order_summary", "needs_review"),
        source_rank("combined", "parsed"),
        source_rank("combined", "needs_review"),
        source_rank("merchant_tax_invoice", "parsed"),
        source_rank("merchant_tax_invoice", "needs_review"),
        source_rank("fee_invoice", "parsed"),
    ]
    assert best_first == sorted(best_first, reverse=True)
    assert len(set(best_first)) == len(best_first)


@pytest.mark.db
@pytest.mark.parametrize(
    "names",
    [
        *permutations((FEES, SUMMARY)),
        *permutations((COMBINED, SUMMARY)),
        *permutations((FEES, SUMMARY, COMBINED)),
    ],
    ids=" ".join,
)
def test_the_order_is_what_its_summary_says_whatever_came_first(
    stack: Stack, add_file: AddFile, merchant: Merchant, names: tuple[str, ...]
) -> None:
    added = {name: add_file(name) for name in names}

    [order_id] = {order_id for order_id, _ in added.values()}
    order = order_row(stack, order_id)
    assert order["grand_total"] == printed(SUMMARY).grand_total
    assert order_totals(stack, order_id) == child_sums(stack, order_id)
    assert children_sources(stack, order_id) == {str(added[SUMMARY][1])}
    assert order["completeness"] == "complete"
    assert (order["merchant_name_raw"], order["merchant_city"]) == (
        merchant.name_raw,
        merchant.city,
    )
    assert datetime.fromisoformat(order["ordered_at"]) == printed(SUMMARY).ordered_at
    assert {invoice_state(stack, i)["status"] for _, i in added.values()} == {"parsed"}


@pytest.mark.db
def test_fees_alone_are_an_order_that_waits_for_its_food(stack: Stack, add_file: AddFile) -> None:
    order_id, _ = add_file(FEES)
    order = order_row(stack, order_id)
    assert (order["completeness"], order["merchant_name_raw"]) == ("fees_only", None)
    assert order["grand_total"] == printed(FEES).grand_total
    assert items_of(stack, order_id) == []


@pytest.mark.db
@pytest.mark.parametrize("names", list(permutations((FEES, COMBINED))), ids=" ".join)
def test_an_invoice_with_the_food_replaces_the_fees_alone(
    stack: Stack, add_file: AddFile, names: tuple[str, ...]
) -> None:
    added = {name: add_file(name) for name in names}
    order_id, food = added[COMBINED]
    assert children_sources(stack, order_id) == {str(food)}
    assert order_row(stack, order_id)["completeness"] == "complete"
    assert invoice_state(stack, added[FEES][1])["status"] == "parsed"


@pytest.mark.db
def test_two_fee_files_that_disagree_are_not_quietly_dropped(
    stack: Stack, add_file: AddFile
) -> None:
    order_id, first = add_file(FEES)
    only_platform = [c.model_dump() for c in printed(FEES).charges if c.kind is ChargeKind.PLATFORM]
    _, second = add_file(FEES, charges=only_platform)
    assert invoice_state(stack, second)["review_reasons"] == ["conflicting_invoice"]
    assert children_sources(stack, order_id) == {str(first)}


@pytest.mark.db
def test_a_discount_only_the_summary_knows_is_no_conflict(stack: Stack, add_file: AddFile) -> None:
    """The invoice bills the food; a coupon Zomato paid itself is only on the summary."""
    order_id, _ = add_file(COMBINED)
    coupon = printed("zomato_summary_discount").charges
    _, summary = add_file(SUMMARY, charges=[c.model_dump() for c in coupon])
    assert invoice_state(stack, summary)["status"] == "parsed"
    assert children_sources(stack, order_id) == {str(summary)}
    assert order_row(stack, order_id)["discount_total"] == -(3570 + 5000 + 2500)


@pytest.mark.db
@pytest.mark.parametrize("names", list(permutations((COMBINED, SUMMARY))), ids=" ".join)
def test_a_summary_with_other_dishes_is_flagged_and_still_says_what_was_paid(
    stack: Stack, add_file: AddFile, names: tuple[str, ...]
) -> None:
    dish = FOOD_ITEMS[0] | {"line_total": 100, "unit_price": 100}
    added = {n: add_file(n, items=[dish]) if n == SUMMARY else add_file(n) for n in names}
    order_id, summary = added[SUMMARY]
    assert children_sources(stack, order_id) == {str(summary)}
    states = {n: invoice_state(stack, i)["review_reasons"] for n, (_, i) in added.items()}
    assert states == {names[0]: [], names[1]: ["conflicting_invoice"]}


@pytest.mark.db
@pytest.mark.parametrize("names", list(permutations((COMBINED, SUMMARY))), ids=" ".join)
def test_a_flagged_summary_still_says_what_was_paid(
    stack: Stack, add_file: AddFile, names: tuple[str, ...]
) -> None:
    """The restaurant's own packaging is only on the summary: the invoice's total is too low."""
    reasons = (ReviewReason.UNKNOWN_CHARGE_LABEL,)
    packaging = fee_charge(ChargeKind.OTHER, "Box", 2000).model_dump()
    charges = [*(c.model_dump() for c in printed(SUMMARY).charges), packaging]
    flagged = {
        "charges": charges,
        "review_reasons": reasons,
        "confidence": compute_confidence(reasons),
    }
    added = {n: add_file(n, **flagged) if n == SUMMARY else add_file(n) for n in names}

    order_id, summary = added[SUMMARY]
    paid = printed(SUMMARY).grand_total
    assert paid is not None
    assert children_sources(stack, order_id) == {str(summary)}
    assert order_row(stack, order_id)["grand_total"] == paid + 2000
    assert invoice_state(stack, summary)["review_reasons"] == ["unknown_charge_label"]


@pytest.mark.db
def test_the_food_of_a_corrected_order_is_still_added(
    stack: Stack, api_conn: Conn, user: TestUser, add_file: AddFile
) -> None:
    """The user named the restaurant and fixed the date while only the fees were here."""
    order_id, _ = add_file(FEES)
    mine = printed(FEES).ordered_at
    assert mine is not None
    mine -= timedelta(days=3)
    changes = OrderChanges({"merchant_name_raw": "My Kitchen", "ordered_at": mine})
    correct_order(api_conn, user_id=user.id, order_id=order_id, changes=changes, now=NOW)

    _, second_fees = add_file(FEES)
    assert str(second_fees) not in children_sources(stack, order_id)
    _, summary = add_file(SUMMARY)
    add_file(COMBINED)

    order = order_row(stack, order_id)
    assert children_sources(stack, order_id) == {str(summary)}
    assert order["grand_total"] == printed(SUMMARY).grand_total
    assert order["merchant_name_raw"] == "My Kitchen"
    assert datetime.fromisoformat(order["ordered_at"]) == mine
