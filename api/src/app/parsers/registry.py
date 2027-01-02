"""Chooses which platform parser should handle a document."""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.parsers.swiggy.email import SwiggyEmailParser
from app.parsers.swiggy.invoice import SwiggyInvoiceParser
from app.parsers.zomato.invoice import ZomatoInvoiceParser
from app.parsers.zomato.summary import ZomatoSummaryParser

if TYPE_CHECKING:
    from app.parsers.base import Detection, InvoiceParser
    from app.parsers.document import ExtractedDocument

__all__ = ["DETECTION_THRESHOLD", "ParserRegistry", "current_parser_versions", "default_registry"]

DETECTION_THRESHOLD = 0.6


class ParserRegistry:
    def __init__(self) -> None:
        self._parsers: list[InvoiceParser] = []

    def register(self, parser: InvoiceParser) -> None:
        self._parsers.append(parser)

    def select(self, doc: ExtractedDocument) -> tuple[InvoiceParser, Detection] | None:
        """Return the best-scoring parser at or above the threshold, else ``None``.

        Ties go to the parser registered first (``max`` keeps the earliest maximum).
        """
        detections = [(parser, parser.detect(doc)) for parser in self._parsers]
        if not detections:
            return None
        best = max(detections, key=lambda pair: pair[1].score)
        return best if best[1].score >= DETECTION_THRESHOLD else None

    def parser_versions(self) -> frozenset[str]:
        """The ``parser_version`` of every registered parser."""
        return frozenset(parser.parser_version for parser in self._parsers)


def default_registry() -> ParserRegistry:
    """A fresh registry holding every built-in parser; new platforms register here."""
    registry = ParserRegistry()
    registry.register(ZomatoInvoiceParser())
    registry.register(ZomatoSummaryParser())
    registry.register(SwiggyInvoiceParser())
    registry.register(SwiggyEmailParser())
    return registry


def current_parser_versions() -> frozenset[str]:
    """The versions an invoice parsed today carries: one per built-in parser. An invoice whose
    ``parser_version`` is none of them was parsed by an older parser (``fsa-jobs reparse``)."""
    return default_registry().parser_versions()
