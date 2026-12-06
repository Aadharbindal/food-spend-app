"""Removes personal data from an extracted document before it is stored."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from app.parsers.document import ExtractedDocument, Line, Page

__all__ = ["RedactionLabels", "redact_document"]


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


def _is_inside_block(line: Line, labels: RedactionLabels, was_inside: bool) -> bool:
    """Whether this line is part of a block (the end-label line itself is not)."""
    if was_inside:
        return not _starts_with_any(line, labels.block_end_labels)
    return _starts_with_any(line, labels.block_start_labels)


def _starts_with_any(line: Line, prefixes: tuple[str, ...]) -> bool:
    return any(line.text.strip().startswith(prefix) for prefix in prefixes)


def _matches_drop_pattern(line: Line, labels: RedactionLabels) -> bool:
    return any(pattern.search(line.text) for pattern in labels.line_drop_patterns)
