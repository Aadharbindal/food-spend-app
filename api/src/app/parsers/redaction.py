"""Removes personal data from an extracted document before it is stored."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from app.parsers.document import ExtractedDocument, Line, Page

__all__ = ["RedactionLabels", "has_block_start", "redact_document"]


@dataclass(frozen=True)
class RedactionLabels:
    """Platform-specific markers. A block runs from a start label up to the next end label."""

    block_start_labels: tuple[str, ...]
    block_end_labels: tuple[str, ...]
    line_drop_patterns: tuple[re.Pattern[str], ...]


def redact_document(doc: ExtractedDocument, labels: RedactionLabels) -> ExtractedDocument:
    """Drop customer blocks and instruction lines; the block state carries across pages."""
    inside_block = False
    pages: list[Page] = []
    for page in doc.pages:
        kept: list[Line] = []
        for line in page.lines:
            inside_block = _is_inside_block(line, labels, inside_block)
            if not inside_block and not _matches_drop_pattern(line, labels):
                kept.append(line)
        pages.append(replace(page, lines=tuple(kept)))
    return replace(doc, pages=tuple(pages))


def has_block_start(doc: ExtractedDocument, labels: RedactionLabels) -> bool:
    """Whether any line opens a redaction block, using the same rule as ``redact_document``.

    Callers use this to fail closed: if no block start is found the layout may have drifted,
    and the customer block would survive redaction unnoticed.
    """
    return any(
        _starts_with_any(line, labels.block_start_labels)
        for page in doc.pages
        for line in page.lines
    )


def _is_inside_block(line: Line, labels: RedactionLabels, was_inside: bool) -> bool:
    """Whether this line is part of a block (the end-label line itself is not)."""
    if was_inside:
        return not _starts_with_any(line, labels.block_end_labels)
    return _starts_with_any(line, labels.block_start_labels)


def _starts_with_any(line: Line, prefixes: tuple[str, ...]) -> bool:
    """Case-insensitive: GST invoices print the same label as ``Bill To`` or ``BILL TO``."""
    text = line.text.strip().casefold()
    return any(text.startswith(prefix.casefold()) for prefix in prefixes)


def _matches_drop_pattern(line: Line, labels: RedactionLabels) -> bool:
    return any(pattern.search(line.text) for pattern in labels.line_drop_patterns)
