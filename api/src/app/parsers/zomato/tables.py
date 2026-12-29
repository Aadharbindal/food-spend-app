"""Reads the tables of a Zomato invoice into printed rows; no arithmetic happens here.

There are three: the merchant table, the platform-fee table and, on the delivery partner's bill,
one with the columns of the merchant table and the fee in it. All are read the same way. Words
left of the first number column (the header word ``Gross`` on the merchant table, ``Taxable`` on
the platform table) are the row's text; words from there on are its numbers. A line can carry
text, numbers or both: a wrapped name or label is printed on several lines with the numbers on one
of them, often in the middle.

- Merchant items: an item starts at a line whose text reads ``<qty> x <name>``. Every line up to
  the next such line (or ``Item(s) Total``) belongs to it: exactly one carries the numbers, the
  others continue the name, before or after the numbers.
- Merchant charges (between ``Item(s) Total`` and ``Total Value``), platform and delivery rows
  have no start marker, so each text line belongs to the number line nearest to it vertically.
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
from collections.abc import Sequence
from dataclasses import dataclass, fields
from decimal import Decimal

from app.parsers.document import Line
from app.parsers.models import TaxComponent
from app.parsers.table_lines import (
    TableLine,
    centred,
    group_around_number_lines,
    index_of,
    read_values,
)
from app.parsers.zomato import labels
from app.parsers.zomato.dish_name import looks_like_dish_name

__all__ = [
    "FeeTable",
    "ItemRow",
    "MerchantTable",
    "TaxCell",
    "TaxedRow",
    "TotalsRow",
    "read_delivery_table",
    "read_merchant_table",
    "read_platform_table",
]

_SERIAL = re.compile(r"(?P<serial>\d+)\s+(?P<label>\S.*)")

# The shapes of the number part of each kind of line: M = money, R = tax rate ("2.50%"),
# U = money that may be unrounded ("17.582"), read to the paisa.
_MERCHANT_ROW = "MMMRMRMM"  # gross, discount, net, CGST rate, CGST, SGST rate, SGST, total
_ITEMS_TOTAL = "MMMMMM"  # gross, discount, net, CGST, SGST, total; the delivery total too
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
class FeeTable:
    """The platform's fees, or the delivery partner's."""

    rows: tuple[TaxedRow, ...]
    total: TotalsRow | None
    readable: bool


# --- Reading the lines ----------------------------------------------------------------------


def _split_lines(header: Line, column_word: str, lines: Sequence[Line]) -> list[TableLine]:
    """The lines under ``header`` split at the left edge of its word ``column_word``."""
    numbers_from_x = next(word.x0 for word in header.words if word.text == column_word)
    return [TableLine.of(line, numbers_from_x) for line in lines]


def _split_merchant_lines(header: Line, lines: Sequence[Line]) -> list[TableLine]:
    """The same for a header with the merchant table's columns; no lines when it is the wrapped
    one without its lower line."""
    if header.text == labels.WRAPPED_MERCHANT_TABLE_HEADER:
        if not lines or lines[0].text != labels.WRAPPED_MERCHANT_TABLE_HEADER_BELOW:
            return []
        lines = lines[1:]
    return _split_lines(header, "Gross", lines)


# --- The merchant table -----------------------------------------------------------------------


def read_merchant_table(header: Line, lines: Sequence[Line]) -> MerchantTable:
    """Read the merchant table from the lines below its ``header`` on the same page.

    A table without both summary rows (e.g. one that continues on the next page, which no
    sample does) is unreadable rather than guessed at.
    """
    splits = _split_merchant_lines(header, lines)
    items_at = index_of(splits, labels.ITEMS_TOTAL_LABEL)
    total_at = None if items_at is None else index_of(splits, labels.MERCHANT_TOTAL_LABEL, items_at)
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


def _read_items(splits: Sequence[TableLine], left: float) -> tuple[list[ItemRow], bool]:
    """Item rows from "<qty> x" groups, and whether every line could be read."""
    groups: list[tuple[re.Match[str], list[TableLine]]] = []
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
    start: re.Match[str], group: Sequence[TableLine], left: float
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
        or not centred(number_lines[0], group)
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


def _read_charge_rows(splits: Sequence[TableLine], left: float) -> tuple[list[TaxedRow], bool]:
    """Restaurant charges: each number line plus the text lines nearest to it."""
    groups, readable = group_around_number_lines(splits, left)
    rows: list[TaxedRow] = []
    for number_line, texts in groups:
        row = _taxed_row(" ".join(texts), number_line.numbers)
        if row is None:
            readable = False
        else:
            rows.append(row)
    return rows, readable


def _taxed_row(label: str, numbers: Sequence[str]) -> TaxedRow | None:
    values = read_values(numbers, _MERCHANT_ROW)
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


def _totals(split: TableLine, shape: str) -> TotalsRow | None:
    """A summary row: ``Item(s) Total`` (gross, discount, net, taxes, total) or a four-column
    total (net or taxable amount, CGST, SGST, total)."""
    values = read_values(split.numbers, shape)
    if values is None:
        return None
    if shape == _ITEMS_TOTAL:
        gross, discount, net, cgst, sgst, total = values
        return TotalsRow(gross, discount, net, (cgst, sgst), total)
    net, cgst, sgst, total = values
    return TotalsRow(None, None, net, (cgst, sgst), total)


# --- The platform-fee table -------------------------------------------------------------------


def read_platform_table(header: Line, lines: Sequence[Line]) -> FeeTable:
    """Read the platform-fee table ("1 Platform fee 12.00 1.08 1.08 14.16", ..., "Total ...")
    from the lines below its ``header`` on the same page."""
    splits = _split_lines(header, "Taxable", lines)
    total_at = index_of(splits, labels.PLATFORM_TOTAL_LABEL)
    if total_at is None:
        return FeeTable((), None, readable=False)
    groups, readable = group_around_number_lines(splits[:total_at], splits[total_at].x0)
    rows: list[TaxedRow] = []
    for serial, (number_line, texts) in enumerate(groups, start=1):
        row = _platform_row(serial, " ".join(texts), number_line.numbers)
        if row is None:
            readable = False
        else:
            rows.append(row)
    total = _totals(splits[total_at], _PLATFORM_ROW)
    return FeeTable(tuple(rows), total, readable=readable and total is not None)


def _platform_row(serial: int, text: str, numbers: Sequence[str]) -> TaxedRow | None:
    """A row whose text starts with its serial number (1, 2, ...) and whose numbers fit."""
    match = _SERIAL.fullmatch(text)
    values = read_values(numbers, _PLATFORM_ROW)
    if match is None or int(match["serial"]) != serial or values is None:
        return None
    taxable, cgst, sgst, total = values
    taxes = _tax_cells(labels.PLATFORM_TAX_LABELS, (None, None), (cgst, sgst))
    return TaxedRow(match["label"], taxable, 0, taxable, taxes, total)


# --- The delivery partner's table ---------------------------------------------------------------


def read_delivery_table(header: Line, lines: Sequence[Line]) -> FeeTable:
    """Read the delivery bill's table ("Fee for delivery services 35.70 0.00 35.70 9.00% ...",
    "Total Value ...") from the lines below its ``header`` on the same page."""
    splits = _split_merchant_lines(header, lines)
    total_at = index_of(splits, labels.MERCHANT_TOTAL_LABEL)
    if total_at is None:
        return FeeTable((), None, readable=False)
    rows, readable = _read_charge_rows(splits[:total_at], splits[total_at].x0)
    total = _totals(splits[total_at], _ITEMS_TOTAL)
    return FeeTable(tuple(rows), total, readable=readable and total is not None)
