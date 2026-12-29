"""Table lines of any platform's invoice: text on the left, numbers from a column on.

A wrapped name is printed on several lines with the numbers level with the middle of them. These
helpers split a line, read its numbers by shape and give each text line to its row; anything that
does not fit is reported, never glued to a row or dropped quietly.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from app.parsers.document import Line
from app.parsers.money import parse_money_or_none, parse_unrounded_money_or_none

__all__ = [
    "TableLine",
    "centred",
    "group_around_number_lines",
    "index_of",
    "rate_bp",
    "read_values",
]

# How far (in points) a text line may start from the table's left edge and still be part of it.
_ALIGNMENT_TOLERANCE_PT = 2.0
# How far (in points) a row's number line may sit from the middle of the row's first and last
# line. The samples centre it exactly (to extraction rounding); a whole line pitch is ~8 pt.
_CENTRING_TOLERANCE_PT = 1.5
_RATE = re.compile(r"(?P<percent>\d+(?:\.\d+)?)%")
_BASIS_POINTS_PER_PERCENT = 100


@dataclass(frozen=True)
class TableLine:
    """A table line: the text left of the number columns, and the words in them."""

    text: str
    numbers: tuple[str, ...]
    x0: float  # where the line's first word starts
    top: float

    @classmethod
    def of(cls, line: Line, numbers_from_x: float) -> TableLine:
        text = [word.text for word in line.words if word.x0 < numbers_from_x]
        numbers = tuple(word.text for word in line.words if word.x0 >= numbers_from_x)
        return cls(" ".join(text), numbers, line.words[0].x0, line.top)

    def aligned_with(self, left: float) -> bool:
        return abs(self.x0 - left) <= _ALIGNMENT_TOLERANCE_PT


def read_values(numbers: Sequence[str], shape: str) -> list[int] | None:
    """The numbers read as paise (money) or basis points (rates), or ``None`` if they do not
    have exactly ``shape``."""
    if len(numbers) != len(shape):
        return None
    values: list[int] = []
    for text, kind in zip(numbers, shape, strict=True):
        value = _READERS[kind](text)
        if value is None:
            return None
        values.append(value)
    return values


def rate_bp(text: str) -> int | None:
    """ "2.50%" -> 250; ``None`` unless it is a percentage in whole basis points."""
    match = _RATE.fullmatch(text)
    if match is None:
        return None
    basis_points = Decimal(match["percent"]) * _BASIS_POINTS_PER_PERCENT
    if basis_points != basis_points.to_integral_value():
        return None
    return int(basis_points)


_READERS: Mapping[str, Callable[[str], int | None]] = {
    "M": parse_money_or_none,
    "R": rate_bp,
    "U": parse_unrounded_money_or_none,
}


def index_of(splits: Sequence[TableLine], text: str, start: int = 0) -> int | None:
    return next((i for i in range(start, len(splits)) if splits[i].text == text), None)


def centred(number_line: TableLine, row_lines: Sequence[TableLine]) -> bool:
    """Whether the number line sits midway between the row's first and last line."""
    tops = [split.top for split in row_lines]
    middle = (min(tops) + max(tops)) / 2
    return abs(number_line.top - middle) <= _CENTRING_TOLERANCE_PT


# --- Rows without a start marker ---------------------------------------------------------------


def group_around_number_lines(
    splits: Sequence[TableLine], left: float | None
) -> tuple[list[tuple[TableLine, list[str]]], bool]:
    """Each number line with the texts that belong to it, in printed order; and whether every
    line could be placed.

    A wrapped label is printed around its numbers, so a text-only line belongs to the number
    line nearest to it. A text line exactly as near to two rows, with no number line at all,
    or not aligned with the table's left edge ``left`` (None where names are centred) cannot be
    placed and is left out. A row whose number line is not midway between its first and last line
    makes the table unreadable.
    """
    number_lines = [split for split in splits if split.numbers]
    texts: dict[int, list[TableLine]] = {id(line): [] for line in number_lines}
    readable = True
    for split in splits:
        if split.numbers:
            continue
        owner = _nearest(split, number_lines)
        if owner is None or (left is not None and not split.aligned_with(left)):
            readable = False
        else:
            texts[id(owner)].append(split)
    groups: list[tuple[TableLine, list[str]]] = []
    for line in number_lines:
        row_lines = sorted([line, *texts[id(line)]], key=lambda s: s.top)
        readable = readable and centred(line, row_lines)
        groups.append((line, [s.text for s in row_lines if s.text]))
    return groups, readable


def _nearest(split: TableLine, number_lines: Sequence[TableLine]) -> TableLine | None:
    """The number line vertically nearest to ``split``; ``None`` on a tie or with none."""
    by_distance = sorted(number_lines, key=lambda line: abs(line.top - split.top))
    if not by_distance:
        return None
    if len(by_distance) > 1 and abs(by_distance[0].top - split.top) == abs(
        by_distance[1].top - split.top
    ):
        return None
    return by_distance[0]
