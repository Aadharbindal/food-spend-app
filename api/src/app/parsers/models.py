"""Platform-neutral result of parsing one invoice.

Money is integer paise. These models deliberately have no customer fields and forbid
extras, so personal data cannot slip into a parsed invoice by accident.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator

from app.parsers.timeutil import Precision

__all__ = [
    "ChargeKind",
    "DiscountFunder",
    "DocKind",
    "LineKind",
    "Merchant",
    "ParsedCharge",
    "ParsedInvoice",
    "ParsedItem",
    "Platform",
    "ReviewReason",
    "TaxComponent",
]


class Platform(StrEnum):
    ZOMATO = "zomato"


class DocKind(StrEnum):
    MERCHANT_TAX_INVOICE = "merchant_tax_invoice"
    PLATFORM_FEE_INVOICE = "platform_fee_invoice"
    COMBINED = "combined"
    UNKNOWN = "unknown"


class LineKind(StrEnum):
    ITEM = "item"
    ADDON = "addon"
    COMBO_COMPONENT = "combo_component"


class ChargeKind(StrEnum):
    DELIVERY = "delivery"
    PLATFORM = "platform"
    PACKAGING = "packaging"
    SMALL_CART = "small_cart"
    SURGE = "surge"
    TIP = "tip"
    DONATION = "donation"
    DISCOUNT = "discount"
    TAX = "tax"
    ROUND_OFF = "round_off"
    OTHER = "other"


class TaxComponent(StrEnum):
    CGST = "cgst"
    SGST = "sgst"
    IGST = "igst"
    CESS = "cess"


class DiscountFunder(StrEnum):
    MERCHANT = "merchant"
    PLATFORM = "platform"
    UNKNOWN = "unknown"


class ReviewReason(StrEnum):
    ARITHMETIC_MISMATCH = "arithmetic_mismatch"
    UNKNOWN_CHARGE_LABEL = "unknown_charge_label"
    NEW_FINGERPRINT = "new_fingerprint"
    MISSING_FIELD = "missing_field"


class _ParsedModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Merchant(_ParsedModel):
    name_raw: str
    gstin: str | None
    fssai: str | None
    city: str | None
    state: str | None


class ParsedItem(_ParsedModel):
    """One printed line; add-ons and combo components point at their parent line."""

    line_no: int
    line_kind: LineKind
    parent_line_no: int | None
    raw_name: str
    variant_raw: str | None
    is_veg: bool | None
    quantity: Decimal
    quantity_unit: str | None
    unit_price: int
    line_total: int


class ParsedCharge(_ParsedModel):
    """A fee, tax, tip or discount line (discounts are negative)."""

    kind: ChargeKind
    label_raw: str
    amount: int
    tax_component: TaxComponent | None
    tax_rate_bp: int | None
    taxed_charge_kind: ChargeKind | None
    discount_funder: DiscountFunder | None


class ParsedInvoice(_ParsedModel):
    """One parsed invoice. A value the document does not give is ``None`` (never a stand-in),
    and the validator demands ``MISSING_FIELD`` for it, so it can only be ``needs_review``."""

    platform: Platform
    doc_kind: DocKind
    external_order_id: str
    ordered_at: datetime | None
    ordered_at_precision: Precision | None
    merchant: Merchant | None
    items: list[ParsedItem]
    charges: list[ParsedCharge]
    grand_total: int | None
    currency: str = "INR"
    layout_fingerprint: str
    confidence: float
    review_reasons: list[ReviewReason]
    parser_version: str

    @model_validator(mode="after")
    def _check_missing_values_are_flagged(self) -> Self:
        if (self.ordered_at is None) != (self.ordered_at_precision is None):
            raise ValueError("ordered_at and ordered_at_precision must both be set or both None")
        missing = self.ordered_at is None or self.grand_total is None
        if missing and ReviewReason.MISSING_FIELD not in self.review_reasons:
            raise ValueError("a missing ordered_at or grand_total requires MISSING_FIELD")
        return self
