"""Tests for the platform-neutral parsed-invoice models."""

from datetime import datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.parsers.models import (
    ChargeKind,
    DocKind,
    LineKind,
    Merchant,
    ParsedCharge,
    ParsedInvoice,
    ParsedItem,
    Platform,
    ReviewReason,
)
from app.parsers.timeutil import IST, Precision


def make_invoice(**overrides: object) -> ParsedInvoice:
    fields: dict[str, object] = {
        "platform": Platform.ZOMATO,
        "doc_kind": DocKind.MERCHANT_TAX_INVOICE,
        "external_order_id": "1234567890",
        "ordered_at": datetime(2026, 1, 2, 20, 15, tzinfo=IST),
        "ordered_at_precision": Precision.MINUTE,
        "merchant": Merchant(name_raw="Cafe", gstin=None, fssai=None, city=None, state=None),
        "items": [
            ParsedItem(
                line_no=1,
                line_kind=LineKind.ITEM,
                parent_line_no=None,
                raw_name="Paneer Roll",
                variant_raw=None,
                is_veg=True,
                quantity=Decimal(2),
                quantity_unit=None,
                unit_price=15000,
                line_total=30000,
            )
        ],
        "charges": [
            ParsedCharge(
                kind=ChargeKind.DELIVERY,
                label_raw="Delivery Fee",
                amount=2500,
                tax_component=None,
                tax_rate_bp=None,
                taxed_charge_kind=None,
                discount_funder=None,
            )
        ],
        "grand_total": 32500,
        "layout_fingerprint": "abc123",
        "confidence": 0.95,
        "review_reasons": [ReviewReason.NEW_FINGERPRINT],
        "parser_version": "zomato-1",
    }
    return ParsedInvoice.model_validate(fields | overrides)


def test_parsed_invoice_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        make_invoice(customer_name="x")


def test_parsed_invoice_round_trips_json() -> None:
    invoice = make_invoice()
    assert ParsedInvoice.model_validate_json(invoice.model_dump_json()) == invoice


def test_parsed_invoice_defaults_currency_to_inr() -> None:
    assert make_invoice().currency == "INR"


def test_parsed_invoice_is_frozen() -> None:
    with pytest.raises(ValidationError):
        make_invoice().grand_total = 1  # pyright: ignore[reportAttributeAccessIssue]
