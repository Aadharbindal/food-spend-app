"""The golden format enforces the same missing-value rule as ParsedInvoice."""

import pytest
from pydantic import ValidationError
from tests.parsers.test_models import make_invoice

from app.parsers.models import ReviewReason
from app.tools.expected import ExpectedInvoice

GOLDEN = ExpectedInvoice.from_parsed(make_invoice(review_reasons=[]))


@pytest.mark.parametrize(
    "overrides",
    [
        {"ordered_at": None},
        {"ordered_at": None, "ordered_at_precision": None},
        {"grand_total": None},
        {"external_order_id": ""},
    ],
    ids=["date-without-precision", "no-date-unflagged", "no-total-unflagged", "no-order-id"],
)
def test_inconsistent_golden_is_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ExpectedInvoice.model_validate(GOLDEN.model_dump() | overrides)


def test_golden_with_flagged_missing_values_is_accepted() -> None:
    missing = {
        "ordered_at": None,
        "ordered_at_precision": None,
        "grand_total": None,
        "external_order_id": "",
        "review_reasons": [ReviewReason.MISSING_FIELD],
    }
    golden = ExpectedInvoice.model_validate(GOLDEN.model_dump() | missing)
    assert golden.grand_total is None
