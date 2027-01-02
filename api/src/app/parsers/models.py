"""Platform-neutral result of parsing one invoice.

Money is integer paise. These models deliberately have no customer fields and forbid
extras, so personal data cannot slip into a parsed invoice by accident.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.parsers.timeutil import Precision

__all__ = [
    "Brand",
    "ChargeKind",
    "DiscountFunder",
    "DocKind",
    "FileKind",
    "InvoiceFacts",
    "LineKind",
    "Merchant",
    "ParsedCharge",
    "ParsedInvoice",
    "ParsedItem",
    "Platform",
    "ReviewReason",
    "TaxComponent",
    "check_missing_values_flagged",
]


class FileKind(StrEnum):
    """What was sent in: a PDF, or an order email as it was sent."""

    PDF = "pdf"
    EMAIL = "email"


class Platform(StrEnum):
    """Who issues the invoice; order ids are unique within one."""

    ZOMATO = "zomato"
    SWIGGY = "swiggy"


class Brand(StrEnum):
    """The app the order was made in, when its invoice shows it is not the platform's own."""

    TOING = "toing"


class DocKind(StrEnum):
    MERCHANT_TAX_INVOICE = "merchant_tax_invoice"
    PLATFORM_FEE_INVOICE = "platform_fee_invoice"
    COMBINED = "combined"
    UNKNOWN = "unknown"
    DELIVERY_FEE_INVOICE = "delivery_fee_invoice"
    # Zomato's invoice file of an order whose food Zomato does not bill: all its fees, no food.
    FEE_INVOICE = "fee_invoice"
    ORDER_SUMMARY = "order_summary"  # Zomato's receipt: the food and everything paid


class LineKind(StrEnum):
    ITEM = "item"
    ADDON = "addon"
    COMBO_COMPONENT = "combo_component"


class ChargeKind(StrEnum):
    DELIVERY = "delivery"
    PLATFORM = "platform"
    PAYMENT_FEE = "payment_fee"  # e.g. "Pay on delivery fee"
    PACKAGING = "packaging"
    SMALL_CART = "small_cart"
    SURGE = "surge"
    TIP = "tip"
    DONATION = "donation"
    DISCOUNT = "discount"
    TAX = "tax"
    ROUND_OFF = "round_off"
    OTHER = "other"
    QUICK_MODE = "quick_mode"  # a fee for a faster delivery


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
    # Set by the order merge (``app.db.ingest``) when two parsed invoices of one order disagree;
    # never by a parser.
    CONFLICTING_INVOICE = "conflicting_invoice"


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
    brand: Brand | None = None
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
    # 0-1, from ``validation.compute_confidence``; NaN and infinities are rejected too.
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    review_reasons: list[ReviewReason]
    parser_version: str

    @model_validator(mode="after")
    def _check_missing_values_are_flagged(self) -> Self:
        check_missing_values_flagged(self)
        return self


class InvoiceFacts(Protocol):
    """The invoice fields that can be missing, shared by parsed invoices and goldens."""

    @property
    def external_order_id(self) -> str: ...
    @property
    def ordered_at(self) -> datetime | None: ...
    @property
    def ordered_at_precision(self) -> Precision | None: ...
    @property
    def grand_total(self) -> int | None: ...
    @property
    def review_reasons(self) -> list[ReviewReason]: ...


def check_missing_values_flagged(invoice: InvoiceFacts) -> None:
    """Raise ``ValueError`` unless every missing value is flagged ``MISSING_FIELD``.

    Missing means an empty order ID, or a ``None`` date or grand total. The date and its
    precision must be both set or both ``None``. Used by ``ParsedInvoice`` and by the golden
    ``ExpectedInvoice``, so neither a parse result nor a golden file can be inconsistent.
    """
    if (invoice.ordered_at is None) != (invoice.ordered_at_precision is None):
        raise ValueError("ordered_at and ordered_at_precision must both be set or both None")
    missing = (
        invoice.external_order_id == "" or invoice.ordered_at is None or invoice.grand_total is None
    )
    if missing and ReviewReason.MISSING_FIELD not in invoice.review_reasons:
        raise ValueError("an empty order ID or a missing date or total requires MISSING_FIELD")
