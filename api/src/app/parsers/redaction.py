"""Removes personal data from an extracted document before it is stored or parsed."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.parsers.document import ExtractedDocument, Line, Page, Word

__all__ = ["RedactionLabels", "redact_document", "redaction_verified"]


@dataclass(frozen=True)
class RedactionLabels:
    """Platform-specific markers. A block runs from a start label up to the next end label.

    ``table_headers`` and ``header_line_patterns`` turn on the *header allow-list*. Each page
    that prints one of the table headers is an invoice *part*; the lines above that header are
    its header area (a page without a table header is header area throughout). In a header
    area only lines that fully match one of ``header_line_patterns`` survive, besides block
    stubs: a customer line whose label drifted (``Customer:`` instead of ``Customer Name:``) is
    dropped because it is unknown, not because it is recognised. Leave both empty to turn the
    allow-list off.
    """

    block_start_labels: tuple[str, ...]
    block_end_labels: tuple[str, ...]
    line_drop_patterns: tuple[re.Pattern[str], ...]
    table_headers: tuple[str, ...] = ()
    header_line_patterns: tuple[re.Pattern[str], ...] = ()


def redact_document(doc: ExtractedDocument, labels: RedactionLabels) -> ExtractedDocument:
    """Drop customer blocks, unknown header lines and instruction lines.

    The block state carries across pages. Each removed block leaves one *stub* line holding
    only its start label as configured (e.g. ``Customer Name``), and the line that closes it
    becomes a stub of its end label: its value may still be the customer's (the place of
    supply is the customer's state). So a redacted document still shows that a block was found
    (``redaction_verified`` stays true), and redacting it again changes nothing.
    """
    inside_block = False
    pages: list[Page] = []
    for page in doc.pages:
        header_end = _header_area_end(page, labels)
        kept: list[Line] = []
        for index, line in enumerate(page.lines):
            in_header = index < header_end
            kept_line, inside_block = _redact_line(line, labels, inside_block, in_header=in_header)
            if kept_line is not None:
                kept.append(kept_line)
        pages.append(replace(page, lines=tuple(kept)))
    return replace(doc, pages=tuple(pages))


def _redact_line(
    line: Line, labels: RedactionLabels, inside_block: bool, *, in_header: bool
) -> tuple[Line | None, bool]:
    """What to keep of ``line`` (``None`` = nothing), and whether a block is open after it."""
    if inside_block:
        closed_by = _matching_prefix(line, labels.block_end_labels)
        if closed_by is None:
            return None, True
        return _stub_line(line, closed_by), False
    opened_by = _matching_prefix(line, labels.block_start_labels)
    if opened_by is not None:
        return _stub_line(line, opened_by), True
    if _matches_drop_pattern(line, labels) or (in_header and not _allowed_in_header(line, labels)):
        return None, False
    return line, False


def redaction_verified(doc: ExtractedDocument, labels: RedactionLabels) -> bool:
    """Whether redaction found the customer block where it must be, using the same rule as
    ``redact_document``. Callers use this to fail closed: without it the layout may have
    drifted and a customer line could have survived unnoticed.

    With the header allow-list on, EVERY part must open a block in its header area, and each
    part's page must print exactly one table header (a block found on one page says nothing
    about another). Without it, a block start on any line is enough.
    """
    if not labels.table_headers:
        return any(_opens_block(line, labels) for page in doc.pages for line in page.lines)
    parts = [page for page in doc.pages if _table_header_count(page, labels)]
    return bool(parts) and all(
        _table_header_count(page, labels) == 1
        and any(_opens_block(line, labels) for line in page.lines[: _header_area_end(page, labels)])
        for page in parts
    )


def _header_area_end(page: Page, labels: RedactionLabels) -> int:
    """Index of the page's first table header line; all lines when it has none; 0 when the
    allow-list is off."""
    if not labels.table_headers:
        return 0
    return next(
        (i for i, line in enumerate(page.lines) if _is_table_header(line, labels)),
        len(page.lines),
    )


def _table_header_count(page: Page, labels: RedactionLabels) -> int:
    return sum(_is_table_header(line, labels) for line in page.lines)


def _is_table_header(line: Line, labels: RedactionLabels) -> bool:
    return _normalised(line.text) in {_normalised(header) for header in labels.table_headers}


def _allowed_in_header(line: Line, labels: RedactionLabels) -> bool:
    text = line.text.strip()
    return any(pattern.fullmatch(text) for pattern in labels.header_line_patterns)


def _opens_block(line: Line, labels: RedactionLabels) -> bool:
    return _matching_prefix(line, labels.block_start_labels) is not None


def _matching_prefix(line: Line, prefixes: Sequence[str]) -> str | None:
    """The first prefix the line starts with. Case-insensitive: GST invoices print the same
    label as ``Bill To`` or ``BILL TO``."""
    text = line.text.strip().casefold()
    return next((prefix for prefix in prefixes if text.startswith(prefix.casefold())), None)


def _normalised(text: str) -> str:
    return " ".join(text.split()).casefold()


def _stub_line(line: Line, label: str) -> Line:
    """A line with only ``label``, where the original line was."""
    x0 = line.words[0].x0 if line.words else 0.0
    return Line(label, (Word(label, x0, line.top, x0, line.bottom),), line.top, line.bottom)


def _matches_drop_pattern(line: Line, labels: RedactionLabels) -> bool:
    return any(pattern.search(line.text) for pattern in labels.line_drop_patterns)
