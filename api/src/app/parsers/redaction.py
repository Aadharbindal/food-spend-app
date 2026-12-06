"""Removes personal data from an extracted document before it is stored or parsed."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from app.parsers.document import ExtractedDocument, Line, Page, Word

__all__ = ["RedactionLabels", "has_block_start", "redact_document"]


@dataclass(frozen=True)
class RedactionLabels:
    """Platform-specific markers. A block runs from a start label up to the next end label."""

    block_start_labels: tuple[str, ...]
    block_end_labels: tuple[str, ...]
    line_drop_patterns: tuple[re.Pattern[str], ...]


def redact_document(doc: ExtractedDocument, labels: RedactionLabels) -> ExtractedDocument:
    """Drop customer blocks and instruction lines; the block state carries across pages.

    Each removed block leaves one *stub* line holding only its start label as configured
    (e.g. ``Customer Name``), never the printed text. So a redacted document still shows that
    a block was found (``has_block_start`` stays true), and redacting it again changes nothing.
    The line that closes a block is always kept: as printed, or as a stub of its end label if
    it also matches a drop pattern (it may carry an email or phone number). Dropping it would
    leave the block open on the next redaction and swallow the lines after it.
    """
    inside_block = False
    pages: list[Page] = []
    for page in doc.pages:
        kept: list[Line] = []
        for line in page.lines:
            kept_line, inside_block = _redact_line(line, labels, inside_block)
            if kept_line is not None:
                kept.append(kept_line)
        pages.append(replace(page, lines=tuple(kept)))
    return replace(doc, pages=tuple(pages))


def _redact_line(
    line: Line, labels: RedactionLabels, inside_block: bool
) -> tuple[Line | None, bool]:
    """What to keep of ``line`` (``None`` = nothing), and whether a block is open after it."""
    if inside_block:
        closed_by = _matching_prefix(line, labels.block_end_labels)
        if closed_by is None:
            return None, True
        return (_stub_line(line, closed_by) if _matches_drop_pattern(line, labels) else line), False
    opened_by = _matching_prefix(line, labels.block_start_labels)
    if opened_by is not None:
        return _stub_line(line, opened_by), True
    return (None if _matches_drop_pattern(line, labels) else line), False


def has_block_start(doc: ExtractedDocument, labels: RedactionLabels) -> bool:
    """Whether any line opens a redaction block, using the same rule as ``redact_document``.

    Callers use this to fail closed: if no block start is found the layout may have drifted,
    and the customer block would survive redaction unnoticed.
    """
    return any(
        _matching_prefix(line, labels.block_start_labels) is not None
        for page in doc.pages
        for line in page.lines
    )


def _matching_prefix(line: Line, prefixes: tuple[str, ...]) -> str | None:
    """The first prefix the line starts with. Case-insensitive: GST invoices print the same
    label as ``Bill To`` or ``BILL TO``."""
    text = line.text.strip().casefold()
    return next((prefix for prefix in prefixes if text.startswith(prefix.casefold())), None)


def _stub_line(line: Line, label: str) -> Line:
    """A line with only ``label``, where the block's first line was."""
    x0 = line.words[0].x0 if line.words else 0.0
    return Line(label, (Word(label, x0, line.top, x0, line.bottom),), line.top, line.bottom)


def _matches_drop_pattern(line: Line, labels: RedactionLabels) -> bool:
    return any(pattern.search(line.text) for pattern in labels.line_drop_patterns)
