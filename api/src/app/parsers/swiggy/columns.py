"""Puts a Swiggy bill's page into one field per line.

Above the table the page has two columns of ``Label: value`` fields whose values wrap, and a line
of extracted text runs across both. ``arrange`` gives the left column's fields, then the right
one's, each on one line with its wrapped value joined, then the table. Two more things happen here,
because they need the page's geometry:

- the restaurant's address, which wraps, becomes ``Restaurant City: <city>`` when it ends
  "..., <city>, <state> [PIN]", and is dropped otherwise;
- beside the totals only the right column is kept: the left one explains tax codes.

Nothing is judged here; redaction then decides line by line what may stay. A page without a known
table header is left as header area throughout. Arranging an arranged page changes nothing.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace

from app.parsers.document import ExtractedDocument, Line, Page, Word
from app.parsers.gst import GST_STATE_CODES
from app.parsers.labelled import labelled_value
from app.parsers.swiggy import labels

__all__ = ["arrange"]

# Where the right column starts, in points: its labels are at 453 to 455 on all 18 real bills.
_RIGHT_COLUMN_X = 445.0
# The totals ("Taxes Rate", "CGST", ..., "Invoice Total") start at 506.
_TOTALS_X = 500.0
# A line this far right of its column's labels has no label: it continues the value above.
_VALUE_INDENT_PT = 60.0
# A wider gap between two words of one value (they are 3 pt apart) may be a second value beside
# it: kept visible as two spaces, which redaction never lets through.
_WORD_GAP_PT = 10.0

_STATE_AND_PIN = re.compile(
    rf"(?:{'|'.join(map(re.escape, sorted(set(GST_STATE_CODES.values()))))})(?:\s*-?\s*\d{{6}})?",
    re.IGNORECASE,
)


def arrange(doc: ExtractedDocument) -> ExtractedDocument:
    return replace(doc, pages=tuple(_arrange_page(page) for page in doc.pages))


def _arrange_page(page: Page) -> Page:
    header_at = next(
        (i for i, line in enumerate(page.lines) if line.text in labels.TABLE_HEADERS),
        len(page.lines),
    )
    above, table = page.lines[:header_at], page.lines[header_at:]
    left = _fields(_side(above, right=False))
    right = _fields(_side(above, right=True))
    return replace(page, lines=(*left, *(_with_city(right)), *_table(table)))


def _side(lines: Sequence[Line], *, right: bool) -> list[Line]:
    """The part of each line in one column, without the lines that have none."""
    sides = ([w for w in line.words if (w.x0 >= _RIGHT_COLUMN_X) == right] for line in lines)
    return [_field_line(words) for words in sides if words]


def _field_line(words: Sequence[Word]) -> Line:
    """A line above the table, with a gap inside a value kept visible."""
    text = words[0].text
    for before, word in zip(words, words[1:], strict=False):
        # The gap between a label and its value is the layout's own.
        beside = word.x0 - before.x1 > _WORD_GAP_PT and not before.text.endswith(":")
        text += ("  " if beside else " ") + word.text
    return _with_text(text, words)


def _with_text(text: str, words: Sequence[Word]) -> Line:
    return Line(text, tuple(words), min(w.top for w in words), max(w.bottom for w in words))


def _fields(lines: Sequence[Line]) -> list[Line]:
    """One line per field: a line that starts where the values do continues the one above."""
    if not lines:
        return []
    edge = min(line.words[0].x0 for line in lines)
    fields: list[Line] = []
    for line in lines:
        continues = line.words[0].x0 > edge + _VALUE_INDENT_PT
        if continues and fields and ":" in fields[-1].text:
            fields[-1] = _field_line((*fields[-1].words, *line.words))
        else:
            fields.append(line)
    return fields


def _with_city(fields: Sequence[Line]) -> list[Line]:
    """The right column with the restaurant's address reduced to its city. (On a fee bill the
    address there is the customer's; it has no restaurant, so it is left to redaction.)"""
    if not any(labelled_value(f.text, labels.RESTAURANT_NAME_LABEL) is not None for f in fields):
        return list(fields)
    kept: list[Line] = []
    for field in fields:
        address = labelled_value(field.text, labels.ADDRESS_LABEL)
        if address is None:
            kept.append(field)
            continue
        city = _city(address)
        if city is not None:
            first = field.words[0]
            label = replace(first, text=f"{labels.RESTAURANT_CITY_LABEL}:")
            word = replace(first, text=city)
            kept.append(_with_text(f"{label.text} {city}", (label, word)))
    return kept


def _city(address: str) -> str | None:
    """The part before the closing state, if the address ends in one."""
    parts = [part for part in (p.strip() for p in address.split(",")) if part]
    if len(parts) < 2 or _STATE_AND_PIN.fullmatch(parts[-1]) is None:
        return None
    # A gap in it (two spaces, see ``_field_line``) may be another value: never closed up here.
    return None if "  " in parts[-2] else parts[-2]


def _table(lines: Sequence[Line]) -> list[Line]:
    """The table; between ``Subtotal`` and ``Invoice Total`` only the right column."""
    kept: list[Line] = []
    totals = False
    for line in lines:
        words = [w for w in line.words if w.x0 >= _TOTALS_X] if totals else line.words
        if not words:
            continue
        # "CGST", its rate and its amount are far apart: columns, not a gap in a value.
        kept.append(_with_text(" ".join(w.text for w in words), words) if totals else line)
        if line.text.startswith(labels.SUBTOTAL_LABEL):
            totals = True
        elif kept[-1].text.startswith(labels.INVOICE_TOTAL_LABEL):
            totals = False
    return kept
