"""Reads the two tables of a Zomato invoice into printed rows; no arithmetic happens here.

Both tables are read the same way. Words left of the first number column (the header word
``Gross`` on the merchant table, ``Taxable`` on the platform table) are the row's text; words
from there on are its numbers. A line can carry text, numbers or both: a wrapped name or label
is printed on several lines with the numbers on one of them, often in the middle.

- Merchant items: an item starts at a line whose text reads ``<qty> x <name>``. Every line up to
  the next such line (or ``Item(s) Total``) belongs to it: exactly one carries the numbers, the
  others continue the name, before or after the numbers.
- Merchant charges (between ``Item(s) Total`` and ``Total Value``) and platform rows have no
  start marker, so each text line belongs to the number line nearest to it vertically.
- Either way the numbers sit at the vertical middle of their cell (5/5 samples), so a row's
  number line must lie midway between its first and last line. Stray text under a row (an offer
  note, a "Chef special" tag) breaks that and is never read as part of the name.

A line that fits none of this (a number line of the wrong shape, text that is not aligned with
the table, a text line exactly between two rows, numbers off the middle of their row, a
quantity that is not a whole number of at least 1) is never glued to a row or dropped quietly:
the table is marked unreadable, which the parser flags as ``missing_field``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, fields
from decimal import Decimal

from app.parsers.document import Line
from app.parsers.models import TaxComponent
from app.parsers.money import parse_money_or_none, parse_unrounded_money_or_none
from app.parsers.zomato import labels
from app.parsers.zomato.dish_name import looks_like_dish_name

__all__ = [
    "ItemRow",
    "MerchantTable",
    "PlatformTable",
    "TaxCell",
    "TaxedRow",
    "TotalsRow",
    "read_merchant_table",
    "read_platform_table",
]

# How far (in points) a text line may start from the table's left edge and still be part of it.
_ALIGNMENT_TOLERANCE_PT = 2.0
# How far (in points) a row's number line may sit from the middle of the row's first and last
# line. The samples centre it exactly (to extraction rounding); a whole line pitch is ~8 pt.
_CENTRING_TOLERANCE_PT = 1.5
_RATE = re.compile(r"(?P<percent>\d+(?:\.\d+)?)%")
_SERIAL = re.compile(r"(?P<serial>\d+)\s+(?P<label>\S.*)")
_BASIS_POINTS_PER_PERCENT = 100

# The shapes of the number part of each kind of line: M = money, R = tax rate ("2.50%"),
# U = money that may be unrounded ("17.582"), read to the paisa.
_MERCHANT_ROW = "MMMRMRMM"  # gross, discount, net, CGST rate, CGST, SGST rate, SGST, total
_ITEMS_TOTAL = "MMMMMM"  # gross, discount, net, CGST, SGST, total
_MERCHANT_TOTAL = "MMMM"  # net, CGST, SGST, total
_PLATFORM_ROW = "MMMU"  # taxable amount, CGST, SGST, total (no rate is printed)
_TAX_COMPONENTS = (TaxComponent.CGST, TaxComponent.SGST)


@dataclass(frozen=True)
class TaxCell:
    """One printed tax amount of a row, with its column's label and rate (if printed)."""

    label: str
    component: TaxComponent
    rate_bp: int | None
    amount: int


@dataclass(frozen=True)
class TaxedRow:
    """An item, restaurant charge or platform fee as printed. Platform rows have no discount
    column: their gross and net are the taxable amount and their discount is 0."""

    label: str  # wrapped lines joined with single spaces; an item's name excludes "<qty> x"
    gross: int
    discount: int
    net: int
    taxes: tuple[TaxCell, ...]
    total: int


@dataclass(frozen=True)
class ItemRow(TaxedRow):
    """An item row: a taxed row with its printed quantity (a whole number, at least 1)."""

    quantity: Decimal
    wrapped: bool  # the name was built from more than one printed line
    # A continuation line does not look like part of a dish name (see ``dish_name``).
    suspect_wrapped: bool


@dataclass(frozen=True)
class TotalsRow:
    """A printed summary row. ``taxes`` follow the tax columns in printed order; gross and
    discount exist only on ``Item(s) Total``."""

    gross: int | None
    discount: int | None
    net: int
    taxes: tuple[int, ...]
    total: int


@dataclass(frozen=True)
class MerchantTable:
    items: tuple[ItemRow, ...]
    charges: tuple[TaxedRow, ...]
    items_total: TotalsRow | None
    merchant_total: TotalsRow | None
    readable: bool  # False when any line of the table could not be read


@dataclass(frozen=True)
class PlatformTable:
    rows: tuple[TaxedRow, ...]
    total: TotalsRow | None
    readable: bool


# --- Splitting a line into text and numbers ---------------------------------------------------


@dataclass(frozen=True)
class _Split:
    """A table line: the text left of the number columns, and the words in them."""

    text: str
    numbers: tuple[str, ...]
    x0: float  # where the line's first word starts
    top: float

    @classmethod
    def of(cls, line: Line, numbers_from_x: float) -> _Split:
        text = [word.text for word in line.words if word.x0 < numbers_from_x]
        numbers = tuple(word.text for word in line.words if word.x0 >= numbers_from_x)
        return cls(" ".join(text), numbers, line.words[0].x0, line.top)

    def aligned_with(self, left: float) -> bool:
        return abs(self.x0 - left) <= _ALIGNMENT_TOLERANCE_PT


def _split_lines(header: Line, column_word: str, lines: Sequence[Line]) -> list[_Split]:
    """The lines under ``header`` split at the left edge of its word ``column_word``."""
    numbers_from_x = next(word.x0 for word in header.words if word.text == column_word)
    return [_Split.of(line, numbers_from_x) for line in lines]


def _values(numbers: Sequence[str], shape: str) -> list[int] | None:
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


def _rate_bp(text: str) -> int | None:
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
    "R": _rate_bp,
    "U": parse_unrounded_money_or_none,
}


def _index_of(splits: Sequence[_Split], text: str, start: int = 0) -> int | None:
    return next((i for i in range(start, len(splits)) if splits[i].text == text), None)


# --- The merchant table -----------------------------------------------------------------------


def read_merchant_table(header: Line, lines: Sequence[Line]) -> MerchantTable:
    """Read the merchant table from the lines below its ``header`` on the same page.

    A table without both summary rows (e.g. one that continues on the next page, which no
    sample does) is unreadable rather than guessed at.
    """
    if header.text == labels.WRAPPED_MERCHANT_TABLE_HEADER:
        if not lines or lines[0].text != labels.WRAPPED_MERCHANT_TABLE_HEADER_BELOW:
            return MerchantTable((), (), None, None, readable=False)
        lines = lines[1:]
    splits = _split_lines(header, "Gross", lines)
    items_at = _index_of(splits, labels.ITEMS_TOTAL_LABEL)
    total_at = (
        None if items_at is None else _index_of(splits, labels.MERCHANT_TOTAL_LABEL, items_at)
    )
    if items_at is None or total_at is None:
        return MerchantTable((), (), None, None, readable=False)
    left = splits[items_at].x0
    items, items_readable = _read_items(splits[:items_at], left)
    charges, charges_readable = _read_charge_rows(splits[items_at + 1 : total_at], left)
    items_total = _totals(splits[items_at], _ITEMS_TOTAL)
    merchant_total = _totals(splits[total_at], _MERCHANT_TOTAL)
    return MerchantTable(
        items=tuple(items),
        charges=tuple(charges),
        items_total=items_total,
        merchant_total=merchant_total,
        readable=items_readable
        and charges_readable
        and items_total is not None
        and merchant_total is not None,
    )


def _read_items(splits: Sequence[_Split], left: float) -> tuple[list[ItemRow], bool]:
    """Item rows from "<qty> x" groups, and whether every line could be read."""
    groups: list[tuple[re.Match[str], list[_Split]]] = []
    readable = True
    for split in splits:
        start = labels.ITEM_LINE_PATTERN.fullmatch(split.text) if split.aligned_with(left) else None
        if start is not None:
            groups.append((start, [split]))
        elif groups:
            groups[-1][1].append(split)
        else:
            readable = False  # a line above the first item
    items: list[ItemRow] = []
    for start, group in groups:
        item, group_readable = _read_item(start, group, left)
        readable = readable and group_readable
        if item is not None:
            items.append(item)
    return items, readable


def _read_item(
    start: re.Match[str], group: Sequence[_Split], left: float
) -> tuple[ItemRow | None, bool]:
    """One item from its lines: ``start`` matched the "<qty> x" line, ``group[0]``; the other
    lines continue the name (if aligned with the table) or carry the numbers, which must sit
    at the middle of the group."""
    number_lines = [split for split in group if split.numbers]
    continuations = [split for split in group[1:] if split.text]
    aligned = [split for split in continuations if split.aligned_with(left)]
    quantity = Decimal(start["quantity"])
    if (
        len(number_lines) != 1
        or not _centred(number_lines[0], group)
        or quantity < 1
        or quantity != quantity.to_integral_value()
    ):
        return None, False
    name = " ".join([start["name"], *(split.text for split in aligned)])
    row = _taxed_row(name, number_lines[0].numbers)
    if row is None:
        return None, False
    printed = {field.name: getattr(row, field.name) for field in fields(TaxedRow)}
    placed = len(aligned) == len(continuations)
    suspect = not all(looks_like_dish_name(split.text) for split in aligned)
    item = ItemRow(**printed, quantity=quantity, wrapped=bool(aligned), suspect_wrapped=suspect)
    return item, placed


def _centred(number_line: _Split, row_lines: Sequence[_Split]) -> bool:
    """Whether the number line sits midway between the row's first and last line."""
    tops = [split.top for split in row_lines]
    middle = (min(tops) + max(tops)) / 2
    return abs(number_line.top - middle) <= _CENTRING_TOLERANCE_PT


def _read_charge_rows(splits: Sequence[_Split], left: float) -> tuple[list[TaxedRow], bool]:
    """Restaurant charges: each number line plus the text lines nearest to it."""
    groups, readable = _group_around_number_lines(splits, left)
    rows: list[TaxedRow] = []
    for number_line, texts in groups:
        row = _taxed_row(" ".join(texts), number_line.numbers)
        if row is None:
            readable = False
        else:
            rows.append(row)
    return rows, readable


def _taxed_row(label: str, numbers: Sequence[str]) -> TaxedRow | None:
    values = _values(numbers, _MERCHANT_ROW)
    if values is None or not label:
        return None
    gross, discount, net, cgst_rate, cgst, sgst_rate, sgst, total = values
    taxes = _tax_cells(labels.MERCHANT_TAX_LABELS, (cgst_rate, sgst_rate), (cgst, sgst))
    return TaxedRow(label, gross, discount, net, taxes, total)


def _tax_cells(
    tax_labels: Sequence[str], rates: Sequence[int | None], amounts: Sequence[int]
) -> tuple[TaxCell, ...]:
    """A row's tax cells, one per tax column (CGST, then SGST)."""
    return tuple(
        TaxCell(tax_label, component, rate, amount)
        for tax_label, component, rate, amount in zip(
            tax_labels, _TAX_COMPONENTS, rates, amounts, strict=True
        )
    )


def _totals(split: _Split, shape: str) -> TotalsRow | None:
    """A summary row: ``Item(s) Total`` (gross, discount, net, taxes, total) or a four-column
    total (net or taxable amount, CGST, SGST, total)."""
    values = _values(split.numbers, shape)
    if values is None:
        return None
    if shape == _ITEMS_TOTAL:
        gross, discount, net, cgst, sgst, total = values
        return TotalsRow(gross, discount, net, (cgst, sgst), total)
    net, cgst, sgst, total = values
    return TotalsRow(None, None, net, (cgst, sgst), total)


# --- The platform-fee table -------------------------------------------------------------------


def read_platform_table(header: Line, lines: Sequence[Line]) -> PlatformTable:
    """Read the platform-fee table ("1 Platform fee 12.00 1.08 1.08 14.16", ..., "Total ...")
    from the lines below its ``header`` on the same page."""
    splits = _split_lines(header, "Taxable", lines)
    total_at = _index_of(splits, labels.PLATFORM_TOTAL_LABEL)
    if total_at is None:
        return PlatformTable((), None, readable=False)
    groups, readable = _group_around_number_lines(splits[:total_at], splits[total_at].x0)
    rows: list[TaxedRow] = []
    for serial, (number_line, texts) in enumerate(groups, start=1):
        row = _platform_row(serial, " ".join(texts), number_line.numbers)
        if row is None:
            readable = False
        else:
            rows.append(row)
    total = _totals(splits[total_at], _PLATFORM_ROW)
    return PlatformTable(tuple(rows), total, readable=readable and total is not None)


def _platform_row(serial: int, text: str, numbers: Sequence[str]) -> TaxedRow | None:
    """A row whose text starts with its serial number (1, 2, ...) and whose numbers fit."""
    match = _SERIAL.fullmatch(text)
    values = _values(numbers, _PLATFORM_ROW)
    if match is None or int(match["serial"]) != serial or values is None:
        return None
    taxable, cgst, sgst, total = values
    taxes = _tax_cells(labels.PLATFORM_TAX_LABELS, (None, None), (cgst, sgst))
    return TaxedRow(match["label"], taxable, 0, taxable, taxes, total)


# --- Rows without a start marker ---------------------------------------------------------------


def _group_around_number_lines(
    splits: Sequence[_Split], left: float
) -> tuple[list[tuple[_Split, list[str]]], bool]:
    """Each number line with the texts that belong to it, in printed order; and whether every
    line could be placed.

    A wrapped label is printed around its numbers, so a text-only line belongs to the number
    line nearest to it. A text line exactly as near to two rows, with no number line at all,
    or not aligned with the table's left edge cannot be placed and is left out. A row whose
    number line is not midway between its first and last line makes the table unreadable.
    """
    number_lines = [split for split in splits if split.numbers]
    texts: dict[int, list[_Split]] = {id(line): [] for line in number_lines}
    readable = True
    for split in splits:
        if split.numbers:
            continue
        owner = _nearest(split, number_lines)
        if owner is None or not split.aligned_with(left):
            readable = False
        else:
            texts[id(owner)].append(split)
    groups: list[tuple[_Split, list[str]]] = []
    for line in number_lines:
        row_lines = sorted([line, *texts[id(line)]], key=lambda s: s.top)
        readable = readable and _centred(line, row_lines)
        groups.append((line, [s.text for s in row_lines if s.text]))
    return groups, readable


def _nearest(split: _Split, number_lines: Sequence[_Split]) -> _Split | None:
    """The number line vertically nearest to ``split``; ``None`` on a tie or with none."""
    by_distance = sorted(number_lines, key=lambda line: abs(line.top - split.top))
    if not by_distance:
        return None
    if len(by_distance) > 1 and abs(by_distance[0].top - split.top) == abs(
        by_distance[1].top - split.top
    ):
        return None
    return by_distance[0]
