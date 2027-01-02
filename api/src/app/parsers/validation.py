"""Exact arithmetic checks and confidence scoring for a parsed invoice.

Money is integer paise and quantities are ``Decimal``, so every comparison here is exact.
A failed check never guesses a correction: it only adds a review reason.
"""

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Final

from app.parsers.models import LineKind, ParsedCharge, ParsedItem, ReviewReason

__all__ = [
    "UNCOUNTED_LINE_KINDS",
    "compute_confidence",
    "counted_item_total",
    "price_fits",
    "validate_arithmetic",
]

# Confidence lost per distinct review reason. The total deduction can exceed 1.0,
# which is why ``compute_confidence`` floors the result at zero.
_CONFIDENCE_PENALTY: Final[Mapping[ReviewReason, float]] = {
    ReviewReason.ARITHMETIC_MISMATCH: 0.4,
    ReviewReason.NEW_FINGERPRINT: 0.3,
    ReviewReason.UNKNOWN_CHARGE_LABEL: 0.2,
    ReviewReason.MISSING_FIELD: 0.2,
    ReviewReason.CONFLICTING_INVOICE: 0.3,
}

# Line kinds left out of every item total: a combo component's price is inside its parent's, so
# it is informational. The stored order totals (``app.db.ingest``) use the same set.
UNCOUNTED_LINE_KINDS: Final = frozenset({LineKind.COMBO_COMPONENT})


def validate_arithmetic(
    items: Sequence[ParsedItem],
    charges: Sequence[ParsedCharge],
    grand_total: int,
    *,
    rounded_prices: bool = False,
) -> list[ReviewReason]:
    """Return ``[ARITHMETIC_MISMATCH]`` if the invoice does not add up, else ``[]``.

    Every item line, and items plus charges against the grand total, must add up exactly. A
    parser whose invoice legitimately rounds (per-row totals from unrounded tax) emits the
    residual as an explicit ``round_off`` charge instead of loosening this check.
    ``rounded_prices``: the invoice rounds its unit prices to the paisa (``price_fits``).
    """
    if _any_line_mismatch(items, rounded_prices) or _total_mismatch(items, charges, grand_total):
        return [ReviewReason.ARITHMETIC_MISMATCH]
    return []


def compute_confidence(reasons: Sequence[ReviewReason]) -> float:
    """Return 1.0 minus the penalty for each distinct reason, floored at 0.0."""
    distinct_reasons = dict.fromkeys(reasons)
    penalty = sum(_CONFIDENCE_PENALTY[reason] for reason in distinct_reasons)
    return max(0.0, 1.0 - penalty)


def counted_item_total(items: Sequence[ParsedItem]) -> int:
    """The items' share of the grand total: every line total except ``UNCOUNTED_LINE_KINDS``."""
    return sum(item.line_total for item in items if item.line_kind not in UNCOUNTED_LINE_KINDS)


def price_fits(quantity: Decimal, unit_price: int, line_total: int) -> bool:
    """Whether the unit price, rounded to the paisa, can be that of the line: 4 x 20.95 may be
    83.81. A single one is exact."""
    return 2 * abs(quantity * unit_price - line_total) <= (quantity if quantity > 1 else 0)


def _any_line_mismatch(items: Sequence[ParsedItem], rounded_prices: bool) -> bool:
    """A printed line must satisfy ``unit_price * quantity == line_total`` exactly, or as nearly
    as ``price_fits`` allows when the invoice rounds its prices."""
    if rounded_prices:
        return not all(price_fits(i.quantity, i.unit_price, i.line_total) for i in items)
    return any(item.quantity * item.unit_price != item.line_total for item in items)


def _total_mismatch(
    items: Sequence[ParsedItem],
    charges: Sequence[ParsedCharge],
    grand_total: int,
) -> bool:
    charges_sum = sum(charge.amount for charge in charges)
    return counted_item_total(items) + charges_sum != grand_total
