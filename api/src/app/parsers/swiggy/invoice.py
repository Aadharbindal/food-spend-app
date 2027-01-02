"""Parser for the bills Swiggy Limited issues for one order, each a PDF of its own.

- food: the restaurant's bill, with the dishes and ``Order Packing Charges``;
- delivery: the delivery fee, billed for the delivery partner;
- fee: Swiggy's own fee, ``Quick Mode Fee`` or ``Platform fee``.

Each becomes one ``ParsedInvoice`` naming the same order ID; the database joins them into one
order (``app.db.order_children``). They share one layout, so one reader does all three.

As with Zomato, the parser reads only the REDACTED document, the one stored as the snapshot, and
nothing is guessed: a field that is missing or does not fit, a table line that cannot be placed,
an unknown charge or a number that does not add up sends the bill to review.

The order was made in Toing when the bill carries Toing's logo (``app.parsers.logos``). The
delivery bill carries Swiggy's own, so it does not say, and Swiggy's food and fee bills carry none.
What was paid is in the order's email only (``app.parsers.swiggy.email``).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.parsers.base import Detection, ParserResult
from app.parsers.charges import discount_charge, fee_charge, round_off_charge, tax_charge
from app.parsers.document import ExtractedDocument, Line
from app.parsers.fingerprint import layout_fingerprint, present_anchors
from app.parsers.free_text import reads_as_dish_name, split_variant
from app.parsers.gst import state_from_gstin
from app.parsers.labelled import labelled_value
from app.parsers.models import (
    Brand,
    ChargeKind,
    DocKind,
    LineKind,
    Merchant,
    ParsedCharge,
    ParsedInvoice,
    ParsedItem,
    Platform,
    ReviewReason,
)
from app.parsers.money import parse_money_or_none
from app.parsers.redaction import RedactionLabels, redact_document, redaction_verified
from app.parsers.swiggy import labels
from app.parsers.swiggy.columns import arrange
from app.parsers.table_lines import TableLine, group_around_number_lines, rate_bp, read_values
from app.parsers.timeutil import Precision, parse_ist_datetime
from app.parsers.validation import compute_confidence, price_fits, validate_arithmetic

__all__ = ["KNOWN_FINGERPRINTS", "PARSER_VERSION", "SwiggyInvoiceParser"]

PARSER_VERSION = "swiggy-invoice-1.1.0"

# Layouts accepted without review (see fingerprint.py): anchors, producer and page size, so no
# personal data. Add one only after reviewing a bill that carries it.
KNOWN_FINGERPRINTS: frozenset[str] = frozenset(
    {
        # Producer openhtmltopdf.com, 842 x 1191 pt.
        "8846b5b02179f999b3f0ce93f39afdbfed19e4fffea03b3d7a87498a4ce21d88",  # food, Toing logo
        "01a135fdeefcce742991e311e06b5a18517ea382f944834d0d88c9c7de652b80",  # delivery
        "8539d26b68e9b7301de88cb0c696c8cb66ea0c85e0818c773fedc04efd739ae2",  # quick mode fee
        "fd95f516cf5951f54e78f15bbd810246faae3b99b7347518ea6841d64b5472e1",  # food, Swiggy
        "45b07d4167c1fb3da75830750a2ca946e0ec9c2ace9927160ee63ae4c1f213d2",  # platform fee, Swiggy
        # The synthetic test bills, whose producer differs.
        "a02ac910f56dd413497f94134d6eeddc09070d21ff49bf91bdab2736a5aaf7d1",
        "8a8d2c56ff52f79cd8f1fd1488d8684c7aa55faf940d570ebc1d8983c500ca52",
        "39a78d5b26956743d7c1e8bb6c7f8b5670509fb45a5847088c8b4edf7a8fbca9",
        "66541cb9831dde875418299ff23c9cb0fb2df8ca618b71530e0770ed116147df",
        "d0ad2fc038c411d2f9e90496b05ac214fbb099aba2f0b225f0b0574bbb8aa9a4",
    }
)

REDACTION_LABELS = RedactionLabels(
    block_start_labels=labels.PERSON_BLOCK_START,
    block_end_labels=labels.PERSON_BLOCK_END,
    line_drop_patterns=labels.INSTRUCTION_PATTERNS,
    allow_list=labels.ALLOW_LIST,
    known_producers=labels.KNOWN_PRODUCERS,
    arrange=arrange,
)

# Paise a printed tax or total may be off: each is rounded on its own.
_ROUNDING = 1
_BASIS_POINTS = 10_000
_SERIAL = re.compile(r"(?P<serial>\d+)\.(?: (?P<rest>.*))?")
_QUANTITY = re.compile(r"\d{1,4}")
_ROW_AMOUNTS = "MMMM"  # unit price, amount, discount, net
_FEE_ROW_AMOUNTS = "MMMMM"  # the same with GST in them, then the net without it


class SwiggyInvoiceParser:
    platform = Platform.SWIGGY
    parser_version = PARSER_VERSION
    known_fingerprints = KNOWN_FINGERPRINTS

    def detect(self, doc: ExtractedDocument) -> Detection:
        """1 for a page Swiggy issued with one of the known tables, else 0."""
        arranged = arrange(doc)
        issued = present_anchors(arranged, (labels.ISSUED_BY, labels.INVOICE_FROM))
        table = present_anchors(arranged, labels.TABLE_HEADERS)
        kind = _doc_kind(arranged)
        known = bool(issued and table) and kind is not DocKind.UNKNOWN
        return Detection(score=1.0 if known else 0.0, doc_kind=kind)

    def parse(self, doc: ExtractedDocument) -> ParserResult:
        redacted = redact_document(doc, REDACTION_LABELS)
        lines = [line for page in redacted.pages for line in page.lines]
        kind = _doc_kind(redacted)
        table = _read_table(lines, kind)
        header = _read_header(lines, kind, table)
        items, charges = _items(table), _charges(table, kind)
        arithmetic_ok = _adds_up(table)
        if arithmetic_ok and table.total is not None:
            charges += _round_off(items, charges, table.total, rows=len(table.rows))
        reasons = _reasons(
            missing=header.missing
            or not table.readable
            or len(redacted.pages) != 1
            or not redaction_verified(redacted, REDACTION_LABELS),
            charges=charges,
            mismatch=not arithmetic_ok
            or (table.total is not None and not _total_adds_up(items, charges, table.total)),
        )
        invoice = ParsedInvoice(
            platform=Platform.SWIGGY,
            brand=Brand.TOING if present_anchors(redacted, (labels.TOING_LOGO,)) else None,
            doc_kind=kind,
            external_order_id=header.order_id or "",
            ordered_at=header.ordered_at[0] if header.ordered_at else None,
            ordered_at_precision=header.ordered_at[1] if header.ordered_at else None,
            merchant=header.merchant,
            items=items,
            charges=charges,
            grand_total=table.total,
            layout_fingerprint=layout_fingerprint(redacted, labels.FINGERPRINT_ANCHORS),
            confidence=compute_confidence(reasons),
            review_reasons=reasons,
            parser_version=PARSER_VERSION,
        )
        return ParserResult(
            invoice,
            all_table_lines_placed=table.readable,
            suspect_wrapped_names=any(row.suspect_wrapped for row in table.rows),
        )

    def redaction_labels(self) -> RedactionLabels:
        return REDACTION_LABELS


def _doc_kind(doc: ExtractedDocument) -> DocKind:
    if present_anchors(doc, (labels.FEE_TABLE_HEADER,)):
        return DocKind.PLATFORM_FEE_INVOICE
    if present_anchors(doc, (labels.DELIVERY_PARTNER_LABEL,)):
        return DocKind.DELIVERY_FEE_INVOICE
    if present_anchors(doc, (labels.RESTAURANT_NAME_LABEL,)):
        return DocKind.MERCHANT_TAX_INVOICE
    return DocKind.UNKNOWN


def _reasons(
    *, missing: bool, charges: Sequence[ParsedCharge], mismatch: bool
) -> list[ReviewReason]:
    checks = (
        (missing, ReviewReason.MISSING_FIELD),
        (any(c.kind is ChargeKind.OTHER for c in charges), ReviewReason.UNKNOWN_CHARGE_LABEL),
        (mismatch, ReviewReason.ARITHMETIC_MISMATCH),
    )
    return [reason for found, reason in checks if found]


# --- The table ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Row:
    """A dish, charge or fee as printed. ``net`` is without GST on every bill."""

    label: str
    quantity: Decimal
    unit_price: int
    amount: int
    discount: int
    net: int
    order_id: str | None  # printed in the fee bill's rows only
    charge: ChargeKind | None  # None for a dish
    suspect_wrapped: bool


@dataclass(frozen=True)
class _Tax:
    label: str
    rate_bp: int
    amount: int


@dataclass(frozen=True)
class _Table:
    rows: tuple[_Row, ...] = ()
    subtotal: int | None = None
    taxes: tuple[_Tax, ...] = ()
    total_taxes: int | None = None
    total: int | None = None
    readable: bool = False  # every line was read, and every total is there


def _read_table(lines: Sequence[Line], kind: DocKind) -> _Table:
    header_at = next((i for i, ln in enumerate(lines) if ln.text in labels.TABLE_HEADERS), None)
    if header_at is None:
        return _Table()
    header, below = lines[header_at], list(lines[header_at + 1 :])
    is_fee = kind is DocKind.PLATFORM_FEE_INVOICE
    if is_fee:
        titles = labels.FEE_TABLE_HEADER_BELOW
        if tuple(line.text for line in below[: len(titles)]) != titles:
            return _Table()
        header, below = below[0], below[len(titles) :]
    subtotal_at = next(
        (i for i, ln in enumerate(below) if ln.text.startswith(labels.SUBTOTAL_LABEL)), None
    )
    if subtotal_at is None:
        return _Table()
    # The first number column: HSN on the fee bill (its codes are wider than the title), else the
    # unit of measure.
    first_column = "HSN" if is_fee else "Unit"
    edge = next(word.x0 for word in header.words if word.text == first_column)
    splits = [TableLine.of(line, edge - (10 if is_fee else 2)) for line in below[:subtotal_at]]
    groups, readable = group_around_number_lines(splits, None)
    rows = [
        _read_row(serial, number_line, texts, kind)
        for serial, (number_line, texts) in enumerate(groups, start=1)
    ]
    totals = _read_totals(below[subtotal_at:])
    return _Table(
        rows=tuple(row for row in rows if row is not None),
        subtotal=totals.subtotal,
        taxes=totals.taxes,
        total_taxes=totals.total_taxes,
        total=totals.total,
        readable=readable and totals.readable and bool(rows) and None not in rows,
    )


def _read_row(
    serial: int, number_line: TableLine, texts: Sequence[str], kind: DocKind
) -> _Row | None:
    """A row "<n>. <name> [HSN] OTH <quantity> <amounts>", its name wrapped around the numbers."""
    printed = _SERIAL.fullmatch(number_line.text)
    if printed is None or int(printed["serial"]) != serial:
        return None
    # The number line's own text without its serial is the middle line of the name, or nothing.
    names = [
        name
        for text in texts
        if (name := (printed["rest"] or "") if text == number_line.text else text)
    ]
    label, numbers, order_id = " ".join(names), list(number_line.numbers), None
    is_fee = kind is DocKind.PLATFORM_FEE_INVOICE
    if is_fee:
        fee = labels.FEE_ROW.fullmatch(label)
        if fee is None or not numbers or not re.fullmatch(r"\d{4,8}", numbers.pop(0)):
            return None
        label, order_id = fee["label"], fee["order_id"]
    if not label or len(numbers) < 2 or numbers[0] != labels.UNIT:
        return None
    amounts = read_values(numbers[2:], _FEE_ROW_AMOUNTS if is_fee else _ROW_AMOUNTS)
    if amounts is None or not _QUANTITY.fullmatch(numbers[1]) or int(numbers[1]) < 1:
        return None
    charge = _charge_kind(label, kind)
    return _Row(
        label=label,
        quantity=Decimal(numbers[1]),
        unit_price=amounts[0],
        amount=amounts[1],
        discount=amounts[2],
        net=amounts[-1],
        order_id=order_id,
        charge=charge,
        # Free text may be an instruction: what follows a dish name's first line, and all of an
        # unknown charge's label. A known charge's label is exactly the known text.
        suspect_wrapped=charge in (None, ChargeKind.OTHER)
        and not all(
            reads_as_dish_name(text, labels.INSTRUCTION_PATTERNS)
            for text in (names[1:] if charge is None else [label])
        ),
    )


def _charge_kind(label: str, kind: DocKind) -> ChargeKind | None:
    """None for a dish: any row of a food bill that does not read like a charge."""
    known = labels.CHARGE_LABELS.get(label.casefold())
    if known is not None:
        return known
    is_dish = kind is DocKind.MERCHANT_TAX_INVOICE and not labels.LOOKS_LIKE_A_CHARGE.search(label)
    return None if is_dish else ChargeKind.OTHER


def _read_totals(lines: Sequence[Line]) -> _Table:
    """``Subtotal``, the taxes, ``Total taxes`` and ``Invoice Total``, as a table without rows."""
    amounts: dict[str, int] = {}
    taxes: list[_Tax] = []
    readable = True
    for line in lines:
        if line.text == labels.TAXES_LABEL:
            continue
        label, _, printed = line.text.rpartition(" ")
        amount = parse_money_or_none(printed)
        tax_label, _, printed_rate = label.rpartition(" ")
        rate = rate_bp(printed_rate)
        totals = (labels.SUBTOTAL_LABEL, labels.TOTAL_TAXES_LABEL, labels.INVOICE_TOTAL_LABEL)
        if amount is not None and label in totals and label not in amounts:
            amounts[label] = amount
        elif amount is not None and rate is not None and tax_label in labels.TAX_LABELS:
            taxes.append(_Tax(tax_label, rate, amount))
        else:
            readable = False
    return _Table(
        subtotal=amounts.get(labels.SUBTOTAL_LABEL),
        taxes=tuple(taxes),
        total_taxes=amounts.get(labels.TOTAL_TAXES_LABEL),
        total=amounts.get(labels.INVOICE_TOTAL_LABEL),
        readable=readable and len(amounts) == 3,
    )


# --- Checks -------------------------------------------------------------------------------------


def _adds_up(table: _Table) -> bool:
    """Every row, the subtotal, each tax against its rate, and the totals. A total that is missing
    is not a mismatch (the table is unreadable then)."""
    subtotal = sum(row.net for row in table.rows)
    taxes = sum(tax.amount for tax in table.taxes)
    return (
        all(_row_adds_up(row, table) for row in table.rows)
        and _close(table.subtotal, subtotal)
        and all(_tax_fits(tax, subtotal) for tax in table.taxes)
        and _close(table.total_taxes, taxes)
        and _close(table.total, subtotal + taxes)
    )


def _row_adds_up(row: _Row, table: _Table) -> bool:
    """The amount is exact but for the unit price's own rounding. A fee row's discounted amount has
    GST in it, so with one row it is the whole bill."""
    if not price_fits(row.quantity, row.unit_price, row.amount):
        return False
    paid = row.amount - row.discount
    if row.order_id is None:
        return _close(row.net, paid)
    return len(table.rows) != 1 or _close(table.total, paid)


def _tax_fits(tax: _Tax, subtotal: int) -> bool:
    exact = Decimal(subtotal * tax.rate_bp) / _BASIS_POINTS
    return abs(tax.amount - exact) <= _ROUNDING


def _close(printed: int | None, computed: int) -> bool:
    return printed is None or abs(printed - computed) <= _ROUNDING


# --- Items and charges ----------------------------------------------------------------------------


def _items(table: _Table) -> list[ParsedItem]:
    items: list[ParsedItem] = []
    dishes = (row for row in table.rows if row.charge is None)
    for line_no, row in enumerate(dishes, start=1):
        name, variant = split_variant(row.label)
        items.append(
            ParsedItem(
                line_no=line_no,
                line_kind=LineKind.ITEM,
                parent_line_no=None,
                raw_name=name,
                variant_raw=variant,
                is_veg=None,  # not printed
                quantity=row.quantity,
                quantity_unit=None,
                unit_price=row.unit_price,
                line_total=row.amount,
            )
        )
    return items


def _charges(table: _Table, kind: DocKind) -> list[ParsedCharge]:
    """Charges, one discount over all rows, then the taxes. The bill prints its taxes for all rows
    together: on a food bill they count as the food's, on the others as its one fee's. A line of
    zero (packing, an unused tax) says nothing and is left out."""
    charges: list[ParsedCharge] = []
    discount = 0
    for row in table.rows:
        if row.order_id is not None:  # its amount and discount have GST in them
            charges.append(fee_charge(row.charge or ChargeKind.OTHER, row.label, row.net))
            continue
        discount += row.discount
        if row.charge is not None and row.amount:
            charges.append(fee_charge(row.charge, row.label, row.amount))
    if discount:
        charges.append(discount_charge(labels.DISCOUNT_LABEL, discount))
    taxed = None
    if kind is not DocKind.MERCHANT_TAX_INVOICE and len(table.rows) == 1:
        taxed = table.rows[0].charge
    charges += [
        tax_charge(tax.label, tax.amount, labels.TAX_LABELS[tax.label], tax.rate_bp, taxed)
        for tax in table.taxes
        if tax.amount
    ]
    return charges


def _total_adds_up(
    items: Sequence[ParsedItem], charges: Sequence[ParsedCharge], total: int
) -> bool:
    return not validate_arithmetic(items, charges, total, rounded_prices=True)


def _round_off(
    items: Sequence[ParsedItem], charges: Sequence[ParsedCharge], total: int, *, rows: int
) -> list[ParsedCharge]:
    """The paisa or two the printed roundings leave; more is left for the exact check to flag."""
    residual = total - sum(i.line_total for i in items) - sum(c.amount for c in charges)
    limit = _ROUNDING * (rows + 1)
    return [round_off_charge(residual)] if 0 < abs(residual) <= limit else []


# --- The header -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Header:
    order_id: str | None
    ordered_at: tuple[datetime, Precision] | None
    merchant: Merchant | None
    missing: bool


def _read_header(lines: Sequence[Line], kind: DocKind, table: _Table) -> _Header:
    printed = [_field(lines, labels.ORDER_ID_LABEL), *(row.order_id for row in table.rows)]
    order_ids = {order_id for order_id in printed if order_id}
    order_id = order_ids.pop() if len(order_ids) == 1 else None
    ordered_at = _date(_field(lines, labels.DATE_LABEL))
    merchant = _merchant(lines)
    missing = order_id is None or ordered_at is None
    if kind is DocKind.MERCHANT_TAX_INVOICE:
        # A restaurant without an FSSAI number or a GSTIN line has never been seen.
        ids = (labels.RESTAURANT_GSTIN_LABEL, labels.RESTAURANT_FSSAI_LABEL)
        missing = missing or merchant is None or not all(_field(lines, label) for label in ids)
        missing = missing or all(row.charge is not None for row in table.rows)
    return _Header(order_id, ordered_at, merchant, missing)


def _field(lines: Sequence[Line], label: str) -> str | None:
    """The value printed after ``label:``; None if there is none (redaction leaves the bare label
    of a value that does not fit)."""
    return next((v for line in lines if (v := labelled_value(line.text, label))), None)


def _date(printed: str | None) -> tuple[datetime, Precision] | None:
    if printed is None:
        return None
    try:
        return parse_ist_datetime(printed, formats=labels.DATETIME_FORMATS)
    except ValueError:
        return None


def _merchant(lines: Sequence[Line]) -> Merchant | None:
    name = _field(lines, labels.RESTAURANT_NAME_LABEL)
    if name is None:
        return None
    gstin = _field(lines, labels.RESTAURANT_GSTIN_LABEL)
    gstin = None if gstin == labels.NO_GSTIN else gstin
    city = _field(lines, labels.RESTAURANT_CITY_LABEL)
    return Merchant(
        name_raw=name,
        gstin=gstin,
        fssai=_field(lines, labels.RESTAURANT_FSSAI_LABEL),
        city=city.title() if city else None,
        state=state_from_gstin(gstin),
    )
