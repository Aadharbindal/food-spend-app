"""The hand-checked golden-set file format, shared by the label helper and the scorecard."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.parsers.models import (
    DocKind,
    Merchant,
    ParsedCharge,
    ParsedInvoice,
    ParsedItem,
    Platform,
    ReviewReason,
)
from app.parsers.timeutil import Precision

__all__ = ["SCHEMA_VERSION", "ExpectedInvoice", "expected_path"]

SCHEMA_VERSION = 1

# Fields of ParsedInvoice that describe the parser, not the invoice: never part of the truth.
_PARSER_ONLY_FIELDS = {"confidence", "layout_fingerprint", "parser_version"}


class ExpectedInvoice(BaseModel):
    """What a correct parse of one PDF looks like (``ParsedInvoice`` minus parser metadata)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1] = SCHEMA_VERSION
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
    review_reasons: list[ReviewReason]

    @classmethod
    def from_parsed(cls, invoice: ParsedInvoice) -> ExpectedInvoice:
        return cls.model_validate(invoice.model_dump(exclude=_PARSER_ONLY_FIELDS))


def expected_path(pdf_path: Path) -> Path:
    """``order.pdf`` -> ``order.expected.json`` next to it."""
    return pdf_path.with_suffix(".expected.json")
