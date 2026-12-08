"""Turns an extracted document into a parse outcome: parser choice, review flags, snapshot.

This module never opens a PDF; ``app.parsers.worker`` calls it inside the sandbox.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from app.parsers.base import UnsupportedDocKind
from app.parsers.document import ExtractedDocument
from app.parsers.models import ParsedInvoice, ReviewReason
from app.parsers.redaction import RedactionLabels, redact_document, redaction_verified
from app.parsers.registry import ParserRegistry
from app.parsers.validation import compute_confidence

__all__ = ["ErrorCode", "OutcomeStatus", "ParseOutcome", "SnapshotStatus", "parse_document"]

OutcomeStatus = Literal["parsed", "needs_review", "failed"]


class ErrorCode(StrEnum):
    """Why a document could not be parsed. The strings are part of the public contract."""

    NOT_SUPPORTED_INVOICE = "not_supported_invoice"
    UNSUPPORTED_INVOICE_TYPE = "unsupported_invoice_type"
    IMAGE_PDF_UNSUPPORTED = "image_pdf_unsupported"
    PDF_UNPROCESSABLE = "pdf_unprocessable"
    PASSWORD_PROTECTED_PDF = "password_protected_pdf"  # noqa: S105 - an error code
    FILE_TOO_LARGE = "file_too_large"
    TOO_MANY_PAGES = "too_many_pages"


class SnapshotStatus(StrEnum):
    """Whether the redacted snapshot was kept, and if not, why. The strings are copied into a
    database enum, so they are part of the public contract."""

    STORED = "stored"
    SKIPPED_UNVERIFIED_REDACTION = "skipped_unverified_redaction"
    SKIPPED_UNPLACED_LINE = "skipped_unplaced_line"
    SKIPPED_WRAPPED_NAME = "skipped_wrapped_name"


class ParseOutcome(BaseModel):
    """Result of parsing one PDF; it is also the JSON the sandbox worker prints.

    ``snapshot`` is the *redacted* document, kept so the order can be re-parsed later.
    ``snapshot_status`` says why there is no snapshot; it is ``None`` only for a failed outcome.
    The validator rejects contradictory outcomes, because the parent process loads this
    model from the child's untrusted stdout.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: OutcomeStatus
    invoice: ParsedInvoice | None
    snapshot: ExtractedDocument | None
    snapshot_status: SnapshotStatus | None
    error_code: ErrorCode | None

    @classmethod
    def failed(cls, error_code: ErrorCode) -> ParseOutcome:
        return cls(
            status="failed",
            invoice=None,
            snapshot=None,
            snapshot_status=None,
            error_code=error_code,
        )

    @classmethod
    def from_invoice(
        cls,
        invoice: ParsedInvoice,
        snapshot: ExtractedDocument | None,
        snapshot_status: SnapshotStatus,
    ) -> ParseOutcome:
        status: OutcomeStatus = "needs_review" if invoice.review_reasons else "parsed"
        return cls(
            status=status,
            invoice=invoice,
            snapshot=snapshot,
            snapshot_status=snapshot_status,
            error_code=None,
        )

    @model_validator(mode="after")
    def _check_consistent(self) -> Self:
        if self.status == "failed":
            consistent = (
                self.error_code is not None
                and self.invoice is None
                and self.snapshot is None
                and self.snapshot_status is None
            )
        else:
            consistent = (
                self.error_code is None
                and self.invoice is not None
                and self.snapshot_status is not None
                and (self.snapshot is not None) == (self.snapshot_status is SnapshotStatus.STORED)
                and (self.status == "needs_review") == bool(self.invoice.review_reasons)
            )
        if not consistent:
            raise ValueError(f"inconsistent parse outcome for status {self.status!r}")
        return self


def parse_document(doc: ExtractedDocument, registry: ParserRegistry) -> ParseOutcome:
    """Pick a parser, parse, flag unknown layouts for review and attach the snapshot.

    No snapshot is attached when the parser left a table line unplaced or joined an item name
    from several lines (see ``ParserResult``), or when redaction cannot be verified (see
    ``_redacted_snapshot``). ``snapshot_status`` names the first of these reasons that holds.
    """
    selected = registry.select(doc)
    if selected is None:
        return ParseOutcome.failed(ErrorCode.NOT_SUPPORTED_INVOICE)
    parser, _detection = selected
    try:
        result = parser.parse(doc)
    except UnsupportedDocKind:
        return ParseOutcome.failed(ErrorCode.UNSUPPORTED_INVOICE_TYPE)
    invoice = _flag_new_fingerprint(result.invoice, parser.known_fingerprints)
    if not result.all_table_lines_placed:
        return ParseOutcome.from_invoice(invoice, None, SnapshotStatus.SKIPPED_UNPLACED_LINE)
    if result.suspect_wrapped_names:
        return ParseOutcome.from_invoice(invoice, None, SnapshotStatus.SKIPPED_WRAPPED_NAME)
    snapshot = _redacted_snapshot(doc, parser.redaction_labels())
    if snapshot is None:
        return ParseOutcome.from_invoice(invoice, None, SnapshotStatus.SKIPPED_UNVERIFIED_REDACTION)
    return ParseOutcome.from_invoice(invoice, snapshot, SnapshotStatus.STORED)


def _flag_new_fingerprint(invoice: ParsedInvoice, known: frozenset[str]) -> ParsedInvoice:
    """Add ``NEW_FINGERPRINT`` for a layout never seen before and recompute confidence."""
    reasons = invoice.review_reasons
    if invoice.layout_fingerprint in known or ReviewReason.NEW_FINGERPRINT in reasons:
        return invoice
    new_reasons = [*reasons, ReviewReason.NEW_FINGERPRINT]
    return invoice.model_copy(
        update={"review_reasons": new_reasons, "confidence": compute_confidence(new_reasons)}
    )


def _redacted_snapshot(doc: ExtractedDocument, labels: RedactionLabels) -> ExtractedDocument | None:
    """The redacted document, or ``None`` if redaction cannot be trusted (fail closed).

    Redaction finds the customer block by its start label. If that label is absent (from any
    invoice part, when the platform's labels define parts) the layout may have drifted and
    personal data could survive, so no snapshot is kept.
    """
    if not redaction_verified(doc, labels):
        return None
    return redact_document(doc, labels)
