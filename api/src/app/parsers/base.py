"""The contract every platform parser implements."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from app.parsers.document import ExtractedDocument
    from app.parsers.models import DocKind, ParsedInvoice, Platform
    from app.parsers.redaction import RedactionLabels

__all__ = ["Detection", "InvoiceParser", "UnsupportedDocKind"]


class UnsupportedDocKind(Exception):
    """Raised by ``parse`` for a document kind that is recognised but not built yet."""


@dataclass(frozen=True)
class Detection:
    """How confident a parser is (0-1) that it owns a document, and what kind it is."""

    score: float
    doc_kind: DocKind


class InvoiceParser(Protocol):
    platform: Platform
    parser_version: str
    known_fingerprints: frozenset[str]

    def detect(self, doc: ExtractedDocument) -> Detection: ...

    def parse(self, doc: ExtractedDocument) -> ParsedInvoice: ...

    def redaction_labels(self) -> RedactionLabels: ...
