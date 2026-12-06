"""Tests for exact arithmetic validation and confidence scoring."""

from decimal import Decimal

import pytest

from app.parsers.models import (
    ChargeKind,
    DiscountFunder,
    LineKind,
    ParsedCharge,
    ParsedItem,
    ReviewReason,
)
from app.parsers.validation import compute_confidence, validate_arithmetic


def make_item(
    *,
    line_no: int = 1,
    line_kind: LineKind = LineKind.ITEM,
    quantity: str = "2",
    unit_price: int = 15000,
    line_total: int = 30000,
) -> ParsedItem:
    return ParsedItem(
        line_no=line_no,
        line_kind=line_kind,
        parent_line_no=None,
        raw_name="Paneer Roll",
        variant_raw=None,
        is_veg=True,
        quantity=Decimal(quantity),
        quantity_unit=None,
        unit_price=unit_price,
        line_total=line_total,
    )


def make_charge(kind: ChargeKind, amount: int) -> ParsedCharge:
    return ParsedCharge(
        kind=kind,
        label_raw=kind.value,
        amount=amount,
        tax_component=None,
        tax_rate_bp=None,
        taxed_charge_kind=None,
        discount_funder=DiscountFunder.UNKNOWN if amount < 0 else None,
    )


def test_balanced_invoice_has_no_reasons() -> None:
    items = [make_item()]
    charges = [make_charge(ChargeKind.DELIVERY, 2500)]

    assert validate_arithmetic(items, charges, grand_total=32500) == []


def test_one_paisa_off_is_a_mismatch() -> None:
    items = [make_item()]
    charges = [make_charge(ChargeKind.DELIVERY, 2500)]

    assert validate_arithmetic(items, charges, grand_total=32501) == [
        ReviewReason.ARITHMETIC_MISMATCH
    ]


@pytest.mark.parametrize(
    ("grand_total", "reasons"),
    [
        (32502, []),
        (32498, []),
        (32503, [ReviewReason.ARITHMETIC_MISMATCH]),
        (32497, [ReviewReason.ARITHMETIC_MISMATCH]),
    ],
)
def test_total_tolerance_is_inclusive_and_symmetric(
    grand_total: int, reasons: list[ReviewReason]
) -> None:
    items = [make_item()]
    charges = [make_charge(ChargeKind.DELIVERY, 2500)]

    assert validate_arithmetic(items, charges, grand_total, tolerance=2) == reasons


def test_tolerance_does_not_relax_item_lines() -> None:
    item = make_item()
    broken = item.model_copy(update={"line_total": item.line_total + 1})

    assert validate_arithmetic([broken], [], broken.line_total, tolerance=5) == [
        ReviewReason.ARITHMETIC_MISMATCH
    ]


def test_negative_discount_balances_the_total() -> None:
    items = [make_item()]
    charges = [
        make_charge(ChargeKind.DISCOUNT, -5000),
        make_charge(ChargeKind.DELIVERY, 2500),
    ]

    assert validate_arithmetic(items, charges, grand_total=27500) == []


def test_round_off_charge_balances_the_total() -> None:
    items = [make_item(unit_price=1333, line_total=2666, quantity="2")]
    charges = [make_charge(ChargeKind.TAX, 240), make_charge(ChargeKind.ROUND_OFF, -6)]

    assert validate_arithmetic(items, charges, grand_total=2666 + 240 - 6) == []


def test_combo_components_are_excluded_from_the_sum() -> None:
    parent = make_item(line_no=1, line_total=30000)
    component = make_item(
        line_no=2,
        line_kind=LineKind.COMBO_COMPONENT,
        quantity="1",
        unit_price=4000,
        line_total=4000,
    )

    assert validate_arithmetic([parent, component], [], grand_total=30000) == []


def test_addon_lines_are_included_in_the_sum() -> None:
    parent = make_item(line_no=1, line_total=30000)
    addon = make_item(
        line_no=2,
        line_kind=LineKind.ADDON,
        quantity="1",
        unit_price=2000,
        line_total=2000,
    )

    assert validate_arithmetic([parent, addon], [], grand_total=30000) == [
        ReviewReason.ARITHMETIC_MISMATCH
    ]
    assert validate_arithmetic([parent, addon], [], grand_total=32000) == []


def test_unit_price_times_quantity_must_equal_line_total() -> None:
    item = make_item(quantity="2", unit_price=15000, line_total=29999)

    assert validate_arithmetic([item], [], grand_total=29999) == [ReviewReason.ARITHMETIC_MISMATCH]


def test_fractional_quantity_is_checked_exactly() -> None:
    exact = make_item(quantity="0.333", unit_price=3000, line_total=999)
    off = make_item(quantity="0.333", unit_price=3000, line_total=1000)

    assert validate_arithmetic([exact], [], grand_total=999) == []
    assert validate_arithmetic([off], [], grand_total=1000) == [ReviewReason.ARITHMETIC_MISMATCH]


def test_multiple_failures_yield_a_single_deduplicated_reason() -> None:
    bad_line = make_item(line_no=1, quantity="2", unit_price=100, line_total=999)
    other_bad_line = make_item(line_no=2, quantity="1", unit_price=100, line_total=5)

    assert validate_arithmetic([bad_line, other_bad_line], [], grand_total=1) == [
        ReviewReason.ARITHMETIC_MISMATCH
    ]


@pytest.mark.parametrize(
    ("reasons", "expected"),
    [
        ([], 1.0),
        ([ReviewReason.ARITHMETIC_MISMATCH], 0.6),
        ([ReviewReason.NEW_FINGERPRINT], 0.7),
        ([ReviewReason.UNKNOWN_CHARGE_LABEL], 0.8),
        ([ReviewReason.MISSING_FIELD], 0.8),
        (
            [
                ReviewReason.ARITHMETIC_MISMATCH,
                ReviewReason.NEW_FINGERPRINT,
                ReviewReason.UNKNOWN_CHARGE_LABEL,
                ReviewReason.MISSING_FIELD,
            ],
            0.0,
        ),
    ],
)
def test_confidence_deductions(reasons: list[ReviewReason], expected: float) -> None:
    assert compute_confidence(reasons) == pytest.approx(expected)


def test_confidence_ignores_repeated_reasons() -> None:
    reasons = [ReviewReason.MISSING_FIELD, ReviewReason.MISSING_FIELD]

    assert compute_confidence(reasons) == pytest.approx(0.8)


def test_confidence_is_floored_at_zero() -> None:
    all_reasons = list(ReviewReason)

    assert compute_confidence(all_reasons) == 0.0
