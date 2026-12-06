"""Removes personal data from an extracted document before it is stored or parsed."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import Enum, auto

from app.parsers.document import ExtractedDocument, Line, Page, Word

__all__ = ["AllowList", "HeaderField", "RedactionLabels", "redact_document", "redaction_verified"]


@dataclass(frozen=True)
class HeaderField:
    """A labelled header field, ``<label>: <value>`` (an optional ``.`` after the label, as in
    ``Invoice No.:``). The label matches in any case; ``value`` must match the whole value."""

    label: str
    value: re.Pattern[str]


@dataclass(frozen=True)
class AllowList:
    """Which lines survive outside the tables, for platforms whose layout is known.

    Each page is one invoice *part* with one table: a header area above the table header, the
    table down to its first line starting with a ``table_end_labels`` entry (the totals row),
    and a footer area below it. A page without a table header is header area throughout.

    - Header area: a line survives only if it fully matches one of ``header_lines``, or is a
      ``header_fields`` entry with a matching value. A field whose value does not match is
      kept as a label-only *stub* (``Restaurant GSTIN``), so the parser can tell "printed but
      unreadable" (flagged) from "not printed".
    - Footer area: a line survives only if it fully matches one of ``footer_lines``.
    - In both, a line that reads as two columns (a word gap over ``max_word_gap_pt``, or a run
      of spaces in its text) never survives as is: a second column is where a drifted
      customer field would sit.
    - Table lines are left to the parser, which flags any line it cannot read.

    Unknown lines are dropped because they are unknown, not because they are recognised as
    personal, so a customer label that drifts cannot slip through.
    """

    table_headers: tuple[str, ...]
    table_end_labels: tuple[str, ...]
    header_lines: tuple[re.Pattern[str], ...]
    header_fields: tuple[HeaderField, ...]
    footer_lines: tuple[re.Pattern[str], ...]
    max_word_gap_pt: float = 10.0


@dataclass(frozen=True)
class RedactionLabels:
    """Platform-specific markers. A block runs from a start label up to the next end label.

    ``allow_list`` (optional) turns on the header and footer allow-lists and the per-part
    redaction check; see ``AllowList``.
    """

    block_start_labels: tuple[str, ...]
    block_end_labels: tuple[str, ...]
    line_drop_patterns: tuple[re.Pattern[str], ...]
    allow_list: AllowList | None = None


class _Region(Enum):
    HEADER = auto()
    TABLE = auto()
    FOOTER = auto()


def redact_document(doc: ExtractedDocument, labels: RedactionLabels) -> ExtractedDocument:
    """Drop customer blocks, instruction lines and (with an allow-list) unknown lines.

    The block state carries across pages. Each removed block leaves one *stub* line holding
    only its start label as configured (e.g. ``Customer Name``), and the line that closes it
    becomes a stub of its end label: its value may still be the customer's (the place of
    supply is the customer's state). So a redacted document still shows that a block was found
    (``redaction_verified`` stays true), and redacting it again changes nothing.
    """
    inside_block = False
    pages: list[Page] = []
    for page in doc.pages:
        kept: list[Line] = []
        for line, region in zip(page.lines, _regions(page, labels.allow_list), strict=True):
            kept_line, inside_block = _redact_line(line, labels, inside_block, region)
            if kept_line is not None:
                kept.append(kept_line)
        pages.append(replace(page, lines=tuple(kept)))
    return replace(doc, pages=tuple(pages))


def _redact_line(
    line: Line, labels: RedactionLabels, inside_block: bool, region: _Region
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
    if _matches_drop_pattern(line, labels):
        return None, False
    allow = labels.allow_list
    if allow is None or region is _Region.TABLE:
        return line, False
    if region is _Region.HEADER:
        return _allowed_header_line(line, allow), False
    return (line if _allowed_footer_line(line, allow) else None), False


def redaction_verified(doc: ExtractedDocument, labels: RedactionLabels) -> bool:
    """Whether redaction found the customer block where it must be, using the same rule as
    ``redact_document``. Callers use this to fail closed: without it the layout may have
    drifted and a customer line could have survived unnoticed.

    With an allow-list, EVERY page must be a part: exactly one table header, and a customer
    block opened above it (a block found on one page says nothing about another, and a page
    whose table header drifted would otherwise be filtered away unnoticed). Without one, a
    block start on any line is enough.
    """
    allow = labels.allow_list
    if allow is None:
        return any(_opens_block(line, labels) for page in doc.pages for line in page.lines)
    return bool(doc.pages) and all(
        _table_header_count(page, allow) == 1
        and any(
            _opens_block(line, labels)
            for line, region in zip(page.lines, _regions(page, allow), strict=True)
            if region is _Region.HEADER
        )
        for page in doc.pages
    )


# --- Regions and the allow-list ---------------------------------------------------------------


def _regions(page: Page, allow: AllowList | None) -> list[_Region]:
    """The region of each line: header above the first table header, table down to (and
    including) the first totals line after it, footer below. Without an allow-list every line
    counts as table (nothing is filtered)."""
    if allow is None:
        return [_Region.TABLE] * len(page.lines)
    regions: list[_Region] = []
    region = _Region.HEADER
    for line in page.lines:
        if region is _Region.HEADER and _is_table_header(line, allow):
            region = _Region.TABLE
        regions.append(region)
        if region is _Region.TABLE and _matching_prefix(line, allow.table_end_labels):
            region = _Region.FOOTER
    return regions


def _table_header_count(page: Page, allow: AllowList) -> int:
    return sum(_is_table_header(line, allow) for line in page.lines)


def _is_table_header(line: Line, allow: AllowList) -> bool:
    return _normalised(line.text) in {_normalised(header) for header in allow.table_headers}


def _allowed_header_line(line: Line, allow: AllowList) -> Line | None:
    """The line itself if allow-listed; a label-only stub for a known field whose value does
    not fit (or that reads as two columns); otherwise ``None``."""
    text = line.text.strip()
    for field in allow.header_fields:
        if text.casefold() == field.label.casefold():
            return line  # a stub from an earlier redaction
        match = re.match(re.escape(field.label) + r"\.?\s*:\s*(?P<value>.*)", text, re.IGNORECASE)
        if match is not None:
            fits = field.value.fullmatch(match["value"]) and not _two_columns(line, allow)
            return line if fits else _stub_line(line, field.label)
    if _two_columns(line, allow):
        return None
    return line if any(pattern.fullmatch(text) for pattern in allow.header_lines) else None


def _allowed_footer_line(line: Line, allow: AllowList) -> bool:
    text = line.text.strip()
    return not _two_columns(line, allow) and any(
        pattern.fullmatch(text) for pattern in allow.footer_lines
    )


def _two_columns(line: Line, allow: AllowList) -> bool:
    """Whether the line reads as two columns: a wide gap between words, or a run of spaces in
    its text (extracted lines join their words with single spaces)."""
    gaps = (right.x0 - left.x1 for left, right in zip(line.words, line.words[1:], strict=False))
    return "  " in line.text.strip() or any(gap > allow.max_word_gap_pt for gap in gaps)


# --- Helpers ----------------------------------------------------------------------------------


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
