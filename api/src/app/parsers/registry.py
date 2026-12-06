"""Chooses which platform parser should handle a document."""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.parsers.zomato.merchant_invoice import ZomatoMerchantInvoiceParser

if TYPE_CHECKING:
    from app.parsers.base import Detection, InvoiceParser
    from app.parsers.document import ExtractedDocument

__all__ = ["DETECTION_THRESHOLD", "ParserRegistry", "default_registry"]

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


def default_registry() -> ParserRegistry:
    """A fresh registry holding every built-in parser; new platforms register here."""
    registry = ParserRegistry()
    registry.register(ZomatoMerchantInvoiceParser())
    return registry
