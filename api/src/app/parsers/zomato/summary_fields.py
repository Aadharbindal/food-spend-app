"""Puts a Zomato "Summary and Receipt" into one field per line.

Above the table the labels are on the left and their values in a second column, where a long one
wraps: it starts above its label, which is level with the value's last line. ``arrange`` gives
one ``Label: value`` line per field. It also leaves out what cannot matter: the pages after the
one with the total, which hold only the rest of the terms, and the browser's version.

Nothing is judged here; redaction then decides line by line what may stay. Arranging an arranged
document changes nothing.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from app.parsers.document import ExtractedDocument, Line, Page
from app.parsers.field_lines import field_line
from app.parsers.zomato import summary_labels as labels

__all__ = ["arrange"]

# Where the values start, in points: labels end at 172 at the latest, values start at 216.
_VALUE_X = 195.0
# The lines of one value are 10.5 to 12.8 pt apart, two fields 20.2 pt.
_FIELD_PITCH_PT = 16.0


def arrange(doc: ExtractedDocument) -> ExtractedDocument:
    producer = doc.producer or ""
    if labels.PRODUCER_WITH_VERSION.fullmatch(producer):
        producer = labels.PRODUCER
    pages = [_arrange_page(page) for page in _without_terms(doc.pages)]
    return replace(doc, pages=tuple(pages), producer=producer or None)


def _without_terms(pages: Sequence[Page]) -> Sequence[Page]:
    """The first page alone, if it has the total and no later page has a table."""
    if not pages:
        return pages
    ends = any(line.text.startswith(f"{labels.TOTAL_LABEL} ") for line in _table(pages[0]))
    return pages[:1] if ends and not any(_table(page) for page in pages[1:]) else pages


def _table(page: Page) -> tuple[Line, ...]:
    """The page's lines from its table header on; none without one."""
    return page.lines[_header_index(page) :]


def _header_index(page: Page) -> int:
    texts = [line.text for line in page.lines]
    return texts.index(labels.TABLE_HEADER) if labels.TABLE_HEADER in texts else len(texts)


def _arrange_page(page: Page) -> Page:
    above = page.lines[: _header_index(page)]
    fields = [line for group in _groups(above) for line in _fields(group)]
    return replace(page, lines=(*fields, *_table(page)))


def _groups(lines: Sequence[Line]) -> list[list[Line]]:
    """The lines split where the distance to the next one is that between two fields."""
    groups: list[list[Line]] = []
    for line in lines:
        if groups and line.top - groups[-1][-1].top < _FIELD_PITCH_PT:
            groups[-1].append(line)
        else:
            groups.append([line])
    return groups


def _fields(group: Sequence[Line]) -> list[Line]:
    """The group as one field. Lines that are not one label with its value stay as they are."""
    label = [word for line in group for word in line.words if word.x0 < _VALUE_X]
    value = [word for line in group for word in line.words if word.x0 >= _VALUE_X]
    one_label = sum(any(word.x0 < _VALUE_X for word in line.words) for line in group) == 1
    if not one_label or not value or not label[-1].text.endswith(":"):
        return list(group)
    return [field_line((*label, *value))]
