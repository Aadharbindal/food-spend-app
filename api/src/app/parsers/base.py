"""The contract every platform parser implements."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from app.parsers.document import ExtractedDocument
    from app.parsers.models import DocKind, ParsedInvoice, Platform
    from app.parsers.redaction import RedactionLabels

__all__ = ["Detection", "InvoiceParser", "ParserResult", "UnsupportedDocKind"]


class UnsupportedDocKind(Exception):
    """Raised by ``parse`` for a document kind that is recognised but not built yet."""


@dataclass(frozen=True)
class Detection:
    """How confident a parser is (0-1) that it owns a document, and what kind it is."""

    score: float
    doc_kind: DocKind


@dataclass(frozen=True)
class ParserResult:
    """What ``InvoiceParser.parse`` returns: the invoice, plus whether the parser placed every
    line of its tables.

    Redaction cannot vet table lines (item names are free text), so it leaves them to the
    parser. A table line the parser could not place (not read as an item, charge, tax or
    summary row, or a known structural line) is unvetted text: it may be a customer's cooking
    instruction. Then ``all_table_lines_placed`` is False, and the pipeline stores no snapshot,
    because the snapshot would keep that line verbatim.

    ``suspect_wrapped_names`` is True when an item name joined a continuation line that does not
    look like part of a dish name. That line is free text (a customer's instruction can sit
    there), so the pipeline stores no snapshot for such an invoice either. Unlike an unplaced
    line it does not put the invoice itself in doubt, so it never needs a review reason.

    The flags live here, not on ``ParsedInvoice``: they are about what may be stored, not about
    the order. Each parser decides which lines are its table lines; the rule stays generic.
    """

    invoice: ParsedInvoice
    all_table_lines_placed: bool
    suspect_wrapped_names: bool = False

    def __post_init__(self) -> None:
        # An unplaced line means part of the invoice may be missing: never "parsed" silently.
        if not self.all_table_lines_placed and not self.invoice.review_reasons:
            raise ValueError("an invoice with an unplaced table line needs a review reason")


class InvoiceParser(Protocol):
    platform: Platform
    parser_version: str
    known_fingerprints: frozenset[str]

    def detect(self, doc: ExtractedDocument) -> Detection: ...

    def parse(self, doc: ExtractedDocument) -> ParserResult: ...

    def redaction_labels(self) -> RedactionLabels: ...
