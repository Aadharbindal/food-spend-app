"""The hand-checked golden-set file format, shared by the label helper and the scorecard."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from app.parsers.models import (
    Brand,
    DocKind,
    Merchant,
    ParsedCharge,
    ParsedInvoice,
    ParsedItem,
    Platform,
    ReviewReason,
    check_missing_values_flagged,
)
from app.parsers.timeutil import Precision

__all__ = ["GOLDEN_SUFFIX", "SCHEMA_VERSION", "ExpectedInvoice", "comparable", "expected_path"]

SCHEMA_VERSION = 1
GOLDEN_SUFFIX = ".expected.json"

# Fields of ParsedInvoice that describe the parser, not the invoice: never part of the truth.
_PARSER_ONLY_FIELDS = {"confidence", "layout_fingerprint", "parser_version"}


class ExpectedInvoice(BaseModel):
    """What a correct parse of one PDF looks like (``ParsedInvoice`` minus parser metadata)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1] = SCHEMA_VERSION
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
    review_reasons: list[ReviewReason]

    @model_validator(mode="after")
    def _check_missing_values_are_flagged(self) -> Self:
        check_missing_values_flagged(self)
        return self

    @classmethod
    def from_parsed(cls, invoice: ParsedInvoice) -> ExpectedInvoice:
        return cls.model_validate(invoice.model_dump(exclude=_PARSER_ONLY_FIELDS))


def expected_path(pdf_path: Path) -> Path:
    """``order.pdf`` -> ``order.expected.json`` next to it."""
    return pdf_path.with_suffix(GOLDEN_SUFFIX)


def comparable(invoice: ParsedInvoice) -> ExpectedInvoice:
    """The invoice in golden form, without ``new_fingerprint``.

    Goldens list only what is intrinsic to the document (ruling R9). Whether a layout is new
    depends on the parser's ``known_fingerprints``, not on the document, so that one reason is
    always ignored when comparing; the synthetic tests separately assert their fingerprints are
    known. Shared by the tests and the scorecard, so both apply one rule.
    """
    golden = ExpectedInvoice.from_parsed(invoice)
    reasons = [r for r in golden.review_reasons if r is not ReviewReason.NEW_FINGERPRINT]
    return golden.model_copy(update={"review_reasons": reasons})
