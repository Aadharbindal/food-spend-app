"""Layout fingerprint: detects when a platform changes its invoice template."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence

from app.parsers.document import ExtractedDocument

__all__ = ["layout_fingerprint"]


def layout_fingerprint(doc: ExtractedDocument, anchors: Sequence[str]) -> str:
    """SHA-256 over the anchors found in the text, the PDF producer and the page sizes.

    Line order does not matter, so a harmless reflow keeps the same fingerprint.
    """
    lines = [line.text for page in doc.pages for line in page.lines]
    present = sorted({anchor for anchor in anchors if any(anchor in line for line in lines)})
    page_sizes = [[round(page.width), round(page.height)] for page in doc.pages]
    payload = json.dumps({"anchors": present, "producer": doc.producer, "pages": page_sizes})
    return hashlib.sha256(payload.encode()).hexdigest()
