"""Removes personal data from an extracted document before it is stored or parsed."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import Enum, auto
from functools import cache

from app.parsers.document import ExtractedDocument, Line, Page, Word
from app.parsers.labelled import labelled_value
from app.parsers.money import (
    PRINTED_AMOUNT,
    PRINTED_AMOUNT_WITH_PAISE,
    PRINTED_UNROUNDED_AMOUNT,
)
from app.parsers.words import significant_words

__all__ = [
    "AllowList",
    "HeaderField",
    "RedactionLabels",
    "TableEnd",
    "redact_document",
    "redaction_verified",
]


@dataclass(frozen=True)
class HeaderField:
    """A labelled header field, ``<label>: <value>`` (an optional ``.`` after the label, as in
    ``Invoice No.:``). The label matches in any case; ``value`` must match the whole value. A
    pattern that also matches nothing allows a blank field ("Restaurant GSTIN:"), which is kept
    only when the next header line does not look like its value.

    ``free_text`` marks a value no format can pin down (a restaurant name). Such a field is
    also reduced to a stub when its value shares a word of 3+ characters with a customer name
    printed on the document (a customer name on the same line at normal word spacing looks
    exactly like a longer value), or when the next header line may be its continuation (a
    wrapped value would otherwise be cut short without notice). The next line ends the value
    only if it is known to start something else: a known header line, a block start, or a line
    starting with a header-field label or one of ``AllowList.known_header_labels``. Whether it
    holds a colon says nothing: a wrapped name can ("Unit 2: Annexe").

    ``last_part`` marks a value of which only what follows its last comma is kept (the city an
    address ends in): ``value`` must match that part, under the ``free_text`` rules. Nothing
    depends on such a field, so one that does not fit is dropped whole, without a stub.
    """

    label: str
    value: re.Pattern[str]
    free_text: bool = False
    last_part: bool = False


@dataclass(frozen=True)
class TableEnd:
    """A table's totals row: ``label`` (any case), then exactly ``amounts`` amounts, each
    printed with paise ("Total 12.00 1.08 1.08 14.16"). Only that exact shape ends the table: a
    wrapped item name starting with "Total" does not, and neither does a row with any other
    number on it (a customer's PIN code beside the row), which leaves the page without a
    totals row so it fails closed instead of the number being kept with the row.

    ``unrounded_total``: the last amount may carry a third decimal ("... 17.582").
    ``whole_rupees``: amounts have a rupee sign, and paise only when there are any ("₹357")."""

    label: str
    amounts: int
    unrounded_total: bool = False
    whole_rupees: bool = False


@dataclass(frozen=True)
class AllowList:
    """Which lines survive outside the tables, for platforms whose layout is known.

    Each page is one invoice *part* with one table: a header area above the table header, the
    table down to its totals row, and a footer area below it. The totals row is matched by
    shape, as one of ``table_ends`` (see ``TableEnd``). A page without a table header is
    header area throughout.

    - Header area: a line survives only if it fully matches one of ``header_lines``, or is a
      ``header_fields`` entry with a matching value. A field whose value does not match is
      kept as a label-only *stub* (``Restaurant GSTIN``), so the parser can tell "printed but
      unreadable" (flagged) from "not printed". A ``last_part`` field is cut down or dropped.
    - Footer area: a line survives only if it fully matches one of ``footer_lines`` or
      ``fixed_footer_lines``.
    - A header line or a ``footer_lines`` line that reads as two columns (a word gap over
      ``max_word_gap_pt``, or a run of spaces in its text) never survives as is: a second
      column is where a drifted customer field would sit. ``fixed_footer_lines`` are exempt:
      see ``fixed_footer_lines`` below.
    - Table lines are left to the parser, which flags any line it cannot read and reports it
      (``ParserResult.all_table_lines_placed``), so the pipeline then stores no snapshot.

    Unknown lines are dropped because they are unknown, not because they are recognised as
    personal, so a customer label that drifts cannot slip through.
    """

    table_headers: tuple[str, ...]
    table_ends: tuple[TableEnd, ...]
    header_lines: tuple[re.Pattern[str], ...]
    header_fields: tuple[HeaderField, ...]
    footer_lines: tuple[re.Pattern[str], ...]
    # Footer lines whose pattern spells out every word, leaving only narrowly shaped slots (an
    # amount, an ID, a date). A full match already rules out a second column, which would add
    # words the pattern cannot match, so the word spacing adds nothing and is not checked; a
    # glyph extracted onto a line of its own (the platform rupee sign) leaves a wide gap there.
    fixed_footer_lines: tuple[re.Pattern[str], ...] = ()
    # Labels (in the customer block) whose value is the customer's name, for ``free_text``.
    customer_name_labels: tuple[str, ...] = ()
    # Labels the layout prints at the start of header lines besides the ``header_fields``
    # labels and the block starts (which count already), e.g. ones whose lines are dropped. A
    # line under a ``free_text`` field that starts with none of them is read as its continuation.
    known_header_labels: tuple[str, ...] = ()
    max_word_gap_pt: float = 10.0


@dataclass(frozen=True)
class RedactionLabels:
    """Platform-specific markers. A block runs from a start label up to the next end label.

    ``allow_list`` (optional) turns on the header and footer allow-lists and the per-part
    redaction check; see ``AllowList``.

    ``known_producers`` are the PDF ``/Producer`` values kept in a redacted document. The
    producer is free text written by whatever made the PDF, so any other value could carry
    personal data and is dropped (fail closed). A dropped producer also changes the layout
    fingerprint, so such an invoice goes to review as a new layout.

    ``arrange`` (optional) puts a page that prints fields side by side into one field per line
    before anything else is decided. It must leave a document it already arranged unchanged.
    """

    block_start_labels: tuple[str, ...]
    block_end_labels: tuple[str, ...]
    line_drop_patterns: tuple[re.Pattern[str], ...]
    allow_list: AllowList | None = None
    known_producers: frozenset[str] = frozenset()
    arrange: Callable[[ExtractedDocument], ExtractedDocument] | None = None


class _Region(Enum):
    HEADER = auto()
    TABLE = auto()
    FOOTER = auto()


@dataclass(frozen=True)
class _HeaderContext:
    """What a free-text header field is checked against: the customer-name words of the whole
    document and the line printed right below the field (``None`` outside the header area)."""

    customer_words: frozenset[str]
    next_line: Line | None


def redact_document(doc: ExtractedDocument, labels: RedactionLabels) -> ExtractedDocument:
    """Drop customer blocks, instruction lines, (with an allow-list) unknown lines and an
    unknown PDF producer.

    The block state carries across pages. Each removed block leaves one *stub* line holding
    only its start label as configured (e.g. ``Customer Name``), and the line that closes it
    becomes a stub of its end label: its value may still be the customer's (the place of
    supply is the customer's state). So a redacted document still shows that a block was found
    (``redaction_verified`` stays true), and redacting it again changes nothing. An end label that
    is itself a header field ("Order ID") keeps its value if that fits the field.
    """
    doc = _arranged(doc, labels)
    customer_words = _customer_name_words(doc, labels.allow_list)
    producer = doc.producer if doc.producer in labels.known_producers else None
    inside_block = False
    pages: list[Page] = []
    for page in doc.pages:
        regions = _regions(page, labels.allow_list)
        kept: list[Line] = []
        for index, (line, region) in enumerate(zip(page.lines, regions, strict=True)):
            below = index + 1 < len(page.lines) and regions[index + 1] is _Region.HEADER
            context = _HeaderContext(customer_words, page.lines[index + 1] if below else None)
            kept_line, inside_block = _redact_line(line, labels, inside_block, region, context)
            if kept_line is not None:
                kept.append(kept_line)
        pages.append(replace(page, lines=tuple(kept)))
    return replace(doc, pages=tuple(pages), producer=producer)


def _redact_line(
    line: Line,
    labels: RedactionLabels,
    inside_block: bool,
    region: _Region,
    context: _HeaderContext,
) -> tuple[Line | None, bool]:
    """What to keep of ``line`` (``None`` = nothing), and whether a block is open after it."""
    if inside_block:
        closed_by = _matching_prefix(line, labels.block_end_labels)
        if closed_by is None:
            return None, True
        allow = labels.allow_list
        if allow is not None and any(field.label == closed_by for field in allow.header_fields):
            return _allowed_header_line(line, allow, labels, context), False
        return _stub_line(line, closed_by), False
    opened_by = _opening_label(line, labels)
    if opened_by is not None:
        return _stub_line(line, opened_by), True
    if _matches_drop_pattern(line, labels):
        return None, False
    allow = labels.allow_list
    if allow is None or region is _Region.TABLE:
        return line, False
    if region is _Region.HEADER:
        return _allowed_header_line(line, allow, labels, context), False
    return (line if _allowed_footer_line(line, allow) else None), False


def redaction_verified(doc: ExtractedDocument, labels: RedactionLabels) -> bool:
    """Whether redaction found the customer block where it must be, using the same rule as
    ``redact_document``. Callers use this to fail closed: without it the layout may have
    drifted and a customer line could have survived unnoticed.

    With an allow-list, EVERY page must be a complete part: exactly one table header, a
    customer block opened above it, and exactly one totals row below it (a block found on one
    page says nothing about another; a page whose table header drifted would be filtered away
    unnoticed, and one whose totals row drifted would keep its footer as table lines, past the
    footer allow-list). Without one, a block start on any line is enough.
    """
    doc = _arranged(doc, labels)
    allow = labels.allow_list
    if allow is None:
        return any(_opens_block(line, labels) for page in doc.pages for line in page.lines)
    return bool(doc.pages) and all(_complete_part(page, labels, allow) for page in doc.pages)


def _arranged(doc: ExtractedDocument, labels: RedactionLabels) -> ExtractedDocument:
    return doc if labels.arrange is None else labels.arrange(doc)


def _complete_part(page: Page, labels: RedactionLabels, allow: AllowList) -> bool:
    regions = list(zip(page.lines, _regions(page, allow), strict=True))
    header_lines = [line for line, region in regions if region is _Region.HEADER]
    lines_below = [line for line, region in regions if region is not _Region.HEADER]
    return (
        sum(_is_table_header(line, allow) for line in page.lines) == 1
        and any(_opens_block(line, labels) for line in header_lines)
        and sum(_is_table_end(line, allow) for line in lines_below) == 1
    )


# --- Regions and the allow-list ---------------------------------------------------------------


def _regions(page: Page, allow: AllowList | None) -> list[_Region]:
    """The region of each line: header above the first table header, table down to (and
    including) the first totals row after it, footer below. Without an allow-list every line
    counts as table (nothing is filtered)."""
    if allow is None:
        return [_Region.TABLE] * len(page.lines)
    regions: list[_Region] = []
    region = _Region.HEADER
    for line in page.lines:
        if region is _Region.HEADER and _is_table_header(line, allow):
            region = _Region.TABLE
        regions.append(region)
        if region is _Region.TABLE and _is_table_end(line, allow):
            region = _Region.FOOTER
    return regions


def _is_table_header(line: Line, allow: AllowList) -> bool:
    return _normalised(line.text) in {_normalised(header) for header in allow.table_headers}


def _is_table_end(line: Line, allow: AllowList) -> bool:
    """A totals row as ``TableEnd`` describes it ("Total Value 151.20 3.60 3.60 158.40")."""
    text = line.text.strip()
    return any(_totals_row(end).fullmatch(text) for end in allow.table_ends)


@cache
def _totals_row(end: TableEnd) -> re.Pattern[str]:
    amount = f"₹{PRINTED_AMOUNT}" if end.whole_rupees else PRINTED_AMOUNT_WITH_PAISE
    last = PRINTED_UNROUNDED_AMOUNT if end.unrounded_total else amount
    amounts = rf"(?:\s+{amount}){{{end.amounts - 1}}}\s+{last}"
    return re.compile(re.escape(end.label) + amounts, re.IGNORECASE)


def _allowed_header_line(
    line: Line, allow: AllowList, labels: RedactionLabels, context: _HeaderContext
) -> Line | None:
    """The line itself if allow-listed; a label-only stub for a known field whose value does
    not fit (or that reads as two columns, or fails a free-text check); otherwise ``None``. Of a
    ``last_part`` field only its last part is left, or nothing."""
    text = line.text.strip()
    for field in allow.header_fields:
        if text.casefold() == field.label.casefold():
            return None if field.last_part else line  # a stub from an earlier redaction
        printed = labelled_value(text, field.label)
        if printed is not None:
            value = printed.rpartition(",")[2].strip() if field.last_part else printed
            fits = field.value.fullmatch(value) and not _two_columns(line, allow)
            if fits and (field.free_text or field.last_part or not value):
                fits = not significant_words(value) & context.customer_words and not (
                    _continues(context.next_line, allow, labels)
                )
            if field.last_part:
                return _stub_line(line, f"{field.label}: {value}") if fits else None
            return line if fits else _stub_line(line, field.label)
    if _two_columns(line, allow):
        return None
    return line if any(pattern.fullmatch(text) for pattern in allow.header_lines) else None


def _continues(next_line: Line | None, allow: AllowList, labels: RedactionLabels) -> bool:
    """Whether the header line below a free-text field may be its wrapped continuation: any
    line not known to start something else (see ``HeaderField``). Fails closed: an unknown
    line means a stub and a flagged invoice, never a value cut short."""
    if next_line is None:
        return False
    text = next_line.text.strip()
    labelled = (*(field.label for field in allow.header_fields), *allow.known_header_labels)
    known = any(pattern.fullmatch(text) for pattern in allow.header_lines) or any(
        labelled_value(text, label) is not None for label in labelled
    )
    return not known and not _opens_block(next_line, labels)


def _allowed_footer_line(line: Line, allow: AllowList) -> bool:
    text = line.text.strip()
    if any(pattern.fullmatch(text) for pattern in allow.fixed_footer_lines):
        return True
    return not _two_columns(line, allow) and any(
        pattern.fullmatch(text) for pattern in allow.footer_lines
    )


def _two_columns(line: Line, allow: AllowList) -> bool:
    """Whether the line reads as two columns: a wide gap between words, or a run of spaces in
    its text (extracted lines join their words with single spaces)."""
    gaps = (right.x0 - left.x1 for left, right in zip(line.words, line.words[1:], strict=False))
    return "  " in line.text.strip() or any(gap > allow.max_word_gap_pt for gap in gaps)


def _customer_name_words(doc: ExtractedDocument, allow: AllowList | None) -> frozenset[str]:
    """Words of 3+ characters printed after a customer-name label anywhere in ``doc`` (read
    before the customer blocks are removed; a redacted document has none left)."""
    if allow is None:
        return frozenset()
    found: set[str] = set()
    for page in doc.pages:
        for line in page.lines:
            label = _matching_prefix(line, allow.customer_name_labels)
            if label is not None:
                found |= significant_words(line.text.strip()[len(label) :])
    return frozenset(found)


# --- Helpers ----------------------------------------------------------------------------------


def _opens_block(line: Line, labels: RedactionLabels) -> bool:
    return _opening_label(line, labels) is not None


def _opening_label(line: Line, labels: RedactionLabels) -> str | None:
    """The block start label the line is, as a whole label: "Delivery Addressing Pvt" does not
    open a "Delivery Address" block (it would otherwise swallow the lines down to the next end
    label), while "Delivery Address: ..." and the bare label do."""
    return next(
        (
            label
            for label in labels.block_start_labels
            if labelled_value(line.text, label) is not None
        ),
        None,
    )


def _matching_prefix(line: Line, prefixes: Sequence[str]) -> str | None:
    """The first prefix the line starts with. Case-insensitive: GST invoices print the same
    label as ``Bill To`` or ``BILL TO``."""
    text = line.text.strip().casefold()
    return next((prefix for prefix in prefixes if text.startswith(prefix.casefold())), None)


def _normalised(text: str) -> str:
    return " ".join(text.split()).casefold()


def _stub_line(line: Line, label: str) -> Line:
    """A line with only ``label`` as its text, where the original line was."""
    x0 = line.words[0].x0 if line.words else 0.0
    return Line(label, (Word(label, x0, line.top, x0, line.bottom),), line.top, line.bottom)


def _matches_drop_pattern(line: Line, labels: RedactionLabels) -> bool:
    return any(pattern.search(line.text) for pattern in labels.line_drop_patterns)
