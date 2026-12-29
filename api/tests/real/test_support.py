"""The real-sample helpers, on synthetic data only (they run on CI, where no samples exist)."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from tests.real.support import (
    charge_order,
    describe_failure,
    sample_problems,
    storable_golden,
    stored_merchant,
)

from app.parsers.models import ChargeKind, Merchant, ParsedCharge, ParsedItem
from app.tools.expected import ExpectedInvoice

# Synthetic values that must never show up in a failure line.
PRIVATE_DISH = "Secret Synthetic Biryani"
PRIVATE_PRICE = "98765"
FAKE_GSTIN = "08ABCDE1234F1Z5"


def _invalid_item_error() -> ValidationError:
    with pytest.raises(ValidationError) as caught:
        ParsedItem.model_validate({"raw_name": PRIVATE_DISH, "line_total": PRIVATE_PRICE + "x"})
    return caught.value


def test_a_validation_error_is_described_by_its_paths_only() -> None:
    text = describe_failure(_invalid_item_error())
    assert text.startswith("invalid: [")
    assert "line_total" in text
    assert PRIVATE_DISH not in text
    assert PRIVATE_PRICE not in text


@pytest.mark.parametrize("error", [ValueError(PRIVATE_DISH), KeyError(PRIVATE_DISH)])
def test_other_errors_are_described_by_their_type_only(error: ValueError | KeyError) -> None:
    assert describe_failure(error) == f"failed: {type(error).__name__}"


def test_sample_problems_returns_what_the_check_found() -> None:
    assert sample_problems(lambda _pdf: ["grand_total"], Path("sample.pdf")) == ["grand_total"]


@pytest.mark.parametrize(
    "error", [_invalid_item_error(), ValueError(PRIVATE_DISH), KeyError(PRIVATE_PRICE)]
)
def test_sample_problems_turns_a_raised_error_into_one_value_free_line(
    error: ValueError | KeyError,
) -> None:
    def check(_pdf: Path) -> list[str]:
        raise error

    [line] = sample_problems(check, Path("sample.pdf"))
    assert PRIVATE_DISH not in line
    assert PRIVATE_PRICE not in line


def test_sample_problems_lets_other_errors_through() -> None:
    def check(_pdf: Path) -> list[str]:
        raise RuntimeError("not a read error")

    with pytest.raises(RuntimeError):
        sample_problems(check, Path("sample.pdf"))


_ORDER: dict[str, Any] = {
    "merchant_id": "m-1",
    "merchant_name_raw": "Synthetic Kitchen",
    "merchant_city": "Jaipur",
}
_MERCHANT_ROW: dict[str, Any] = {
    "gstin": FAKE_GSTIN,
    "fssai": None,
    "city": None,  # always: the city is on the order
    "state": "Rajasthan",
    "name_raw": None,  # published only once two users report it
}


def test_stored_merchant_takes_the_name_from_the_order_and_ids_from_the_row() -> None:
    assert stored_merchant(_ORDER, _MERCHANT_ROW) == Merchant(
        name_raw="Synthetic Kitchen",
        gstin=FAKE_GSTIN,
        fssai=None,
        city="Jaipur",
        state="Rajasthan",
    )


def test_an_order_without_a_merchant_has_none() -> None:
    assert stored_merchant({"merchant_id": None, "merchant_name_raw": None}, None) is None


def _golden(merchant: Merchant) -> ExpectedInvoice:
    return ExpectedInvoice.model_validate(
        {
            "platform": "zomato",
            "doc_kind": "combined",
            "external_order_id": "1234567890",
            "ordered_at": "2026-01-01T12:00:00+05:30",
            "ordered_at_precision": "minute",
            "merchant": merchant.model_dump(),
            "items": [],
            "charges": [],
            "grand_total": 0,
            "currency": "INR",
            "review_reasons": [],
        }
    )


def test_an_unkeyed_merchant_compares_equal_by_its_name_and_city() -> None:
    """No GSTIN and no FSSAI: no merchant row, so only the order's name and city come back."""
    printed = Merchant(
        name_raw="Synthetic Kitchen", gstin=None, fssai=None, city="Jaipur", state="Rajasthan"
    )
    stored = stored_merchant({**_ORDER, "merchant_id": None}, None)
    assert storable_golden(_golden(printed)).merchant == stored


def test_a_keyed_merchant_keeps_every_field_in_the_golden() -> None:
    printed = stored_merchant(_ORDER, _MERCHANT_ROW)
    assert printed is not None
    assert storable_golden(_golden(printed)).merchant == printed


_NO_TAX: dict[str, Any] = dict.fromkeys(
    ("tax_component", "tax_rate_bp", "taxed_charge_kind", "discount_funder")
)


def test_storable_golden_sorts_charges_in_the_fixed_order() -> None:
    charges = [
        ParsedCharge.model_validate(_NO_TAX | charge)
        for charge in (
            {"kind": ChargeKind.PLATFORM, "label_raw": "Platform fee", "amount": 200},
            {"kind": ChargeKind.DELIVERY, "label_raw": "Delivery fee", "amount": 100},
        )
    ]
    golden = _golden(Merchant.model_validate(_MERCHANT_ROW | {"name_raw": "Synthetic Kitchen"}))
    golden = golden.model_copy(update={"charges": charges})
    stored_order = storable_golden(golden).charges
    assert stored_order == sorted(charges, key=charge_order)
    assert [charge.kind for charge in stored_order] == [ChargeKind.DELIVERY, ChargeKind.PLATFORM]
