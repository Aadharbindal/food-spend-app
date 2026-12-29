"""The charge lines every invoice parser builds, one function per kind of line."""

from __future__ import annotations

from app.parsers.models import ChargeKind, DiscountFunder, ParsedCharge, TaxComponent

__all__ = [
    "ROUND_OFF_LABEL",
    "discount_charge",
    "fee_charge",
    "round_off_charge",
    "tax_charge",
    "unexplained_charge",
]

# ``label_raw`` of the derived round-off charge; nothing like it is printed on an invoice.
ROUND_OFF_LABEL = "rounding (derived)"
# ``label_raw`` of what the lines leave open. The app shows it, as it does any charge of kind OTHER.
_UNEXPLAINED_LABEL = "Other amounts"


def fee_charge(kind: ChargeKind, label: str, amount: int) -> ParsedCharge:
    return ParsedCharge(
        kind=kind,
        label_raw=label,
        amount=amount,
        tax_component=None,
        tax_rate_bp=None,
        taxed_charge_kind=None,
        discount_funder=None,
    )


def round_off_charge(amount: int) -> ParsedCharge:
    """The residual between the printed rows and the printed total."""
    return fee_charge(ChargeKind.ROUND_OFF, ROUND_OFF_LABEL, amount)


def unexplained_charge(amount: int) -> ParsedCharge:
    """What was paid beyond the lines that could be read (negative: less than they say). Only for
    an invoice that goes to review: it keeps the order's total what was paid."""
    return fee_charge(ChargeKind.OTHER, _UNEXPLAINED_LABEL, amount)


def discount_charge(label: str, amount: int) -> ParsedCharge:
    """A discount of ``amount`` (positive). The invoices do not say who funds it (the restaurant
    or the platform), so the funder is UNKNOWN."""
    return fee_charge(ChargeKind.DISCOUNT, label, -amount).model_copy(
        update={"discount_funder": DiscountFunder.UNKNOWN}
    )


def tax_charge(
    label: str,
    amount: int,
    component: TaxComponent | None,
    rate_bp: int | None,
    taxed_kind: ChargeKind | None,
) -> ParsedCharge:
    """One tax amount on ``taxed_kind`` (None: on the food). Without a ``component`` it is all
    taxes of the order in one amount."""
    return ParsedCharge(
        kind=ChargeKind.TAX,
        label_raw=label,
        amount=amount,
        tax_component=component,
        tax_rate_bp=rate_bp,
        taxed_charge_kind=taxed_kind,
        discount_funder=None,
    )
