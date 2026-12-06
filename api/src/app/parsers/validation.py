"""Exact arithmetic checks and confidence scoring for a parsed invoice.

Money is integer paise and quantities are ``Decimal``, so every comparison here is exact.
A failed check never guesses a correction: it only adds a review reason.
"""

from collections.abc import Mapping, Sequence
from typing import Final

from app.parsers.models import LineKind, ParsedCharge, ParsedItem, ReviewReason

__all__ = ["compute_confidence", "validate_arithmetic"]

# Confidence lost per distinct review reason. The total deduction can exceed 1.0,
# which is why ``compute_confidence`` floors the result at zero.
_CONFIDENCE_PENALTY: Final[Mapping[ReviewReason, float]] = {
    ReviewReason.ARITHMETIC_MISMATCH: 0.4,
    ReviewReason.NEW_FINGERPRINT: 0.3,
    ReviewReason.UNKNOWN_CHARGE_LABEL: 0.2,
    ReviewReason.MISSING_FIELD: 0.2,
}


def validate_arithmetic(
    items: Sequence[ParsedItem],
    charges: Sequence[ParsedCharge],
    grand_total: int,
    *,
    tolerance: int = 0,
) -> list[ReviewReason]:
    """Return ``[ARITHMETIC_MISMATCH]`` if the invoice does not add up, else ``[]``.

    Every item line must add up exactly. The items plus charges may differ from the grand total
    by at most ``tolerance`` paise: some invoices print per-row totals computed from unrounded
    tax, so the rounded tax charges legitimately miss the total by a paisa per taxed row. The
    caller derives the tolerance from what was printed; the default is exact.
    """
    if _any_line_mismatch(items) or _total_mismatch(items, charges, grand_total, tolerance):
        return [ReviewReason.ARITHMETIC_MISMATCH]
    return []


def compute_confidence(reasons: Sequence[ReviewReason]) -> float:
    """Return 1.0 minus the penalty for each distinct reason, floored at 0.0."""
    distinct_reasons = dict.fromkeys(reasons)
    penalty = sum(_CONFIDENCE_PENALTY[reason] for reason in distinct_reasons)
    return max(0.0, 1.0 - penalty)


def _any_line_mismatch(items: Sequence[ParsedItem]) -> bool:
    return any(_line_mismatch(item) for item in items)


def _line_mismatch(item: ParsedItem) -> bool:
    """A printed line must satisfy ``unit_price * quantity == line_total`` exactly."""
    return item.quantity * item.unit_price != item.line_total


def _total_mismatch(
    items: Sequence[ParsedItem],
    charges: Sequence[ParsedCharge],
    grand_total: int,
    tolerance: int,
) -> bool:
    """Combo components are informational, so they are left out of the item sum."""
    items_sum = sum(
        item.line_total for item in items if item.line_kind is not LineKind.COMBO_COMPONENT
    )
    charges_sum = sum(charge.amount for charge in charges)
    return abs(items_sum + charges_sum - grand_total) > tolerance
