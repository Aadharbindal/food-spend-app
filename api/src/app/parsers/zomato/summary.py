"""Parser for Zomato's "Summary and Receipt" of a food order.

The one PDF that says all of an order: its dishes, the taxes, every fee and what was paid. Zomato
makes it for every order, also when the restaurant, and not Zomato, issues the tax invoice of the
food. It is no tax invoice, so it has no GSTIN and prints all taxes as one amount.

As with the invoices, the parser reads only the REDACTED document, the one stored as the snapshot,
and nothing is guessed: a field that is missing or does not fit, a table line that cannot be read,
an unknown charge or a total that does not add up sends the summary to review. What was paid is
never lost by that: the part of the total its lines do not explain is a line of its own.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.parsers.base import Detection, ParserResult
from app.parsers.charges import (
    discount_charge,
    fee_charge,
    round_off_charge,
    tax_charge,
    unexplained_charge,
)
from app.parsers.document import ExtractedDocument, Line
from app.parsers.field_lines import line_with_text
from app.parsers.fingerprint import layout_fingerprint, present_anchors
from app.parsers.free_text import reads_as_dish_name, split_variant
from app.parsers.labelled import labelled_value
from app.parsers.models import (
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
from app.parsers.table_lines import TableLine, group_around_number_lines, read_values
from app.parsers.timeutil import Precision, parse_ist_datetime
from app.parsers.validation import compute_confidence, counted_item_total, validate_arithmetic
from app.parsers.zomato import labels as invoice_labels
from app.parsers.zomato import summary_labels as labels
from app.parsers.zomato.checks import summary_slack
from app.parsers.zomato.summary_fields import arrange

__all__ = ["KNOWN_FINGERPRINTS", "PARSER_VERSION", "ZomatoSummaryParser"]

PARSER_VERSION = "zomato-summary-1.2.0"

# Layouts accepted without review (see fingerprint.py): anchors, producer and page size, so no
# personal data. Add one only after reviewing a summary that carries it.
KNOWN_FINGERPRINTS: frozenset[str] = frozenset(
    {
        # Real: one Letter page, made by a browser (1 of 1).
        "91ba175d8cd29f611a66d216df470a30b6c629d091b2af3c096255802eafe33f",
        # Synthetic fixtures.
        "6a069b4b528574c30e22d5a255f75589433b3eeb94e4d71727d230b2a95e3f5b",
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

_QUANTITY = re.compile(r"\d{1,4}")
# "Delivery charge subtotal ₹357", "Restaurant Promo -₹50": a label, then one amount.
_AMOUNT = r"[-(]?\s?₹\s?\S+"
_CHARGE_LINE = re.compile(rf"(?P<label>\D.*?) (?P<amount>{_AMOUNT})")
_AMOUNT_ALONE = re.compile(_AMOUNT)


class ZomatoSummaryParser:
    platform = Platform.ZOMATO
    parser_version = PARSER_VERSION
    known_fingerprints = KNOWN_FINGERPRINTS

    def detect(self, doc: ExtractedDocument) -> Detection:
        """1 for a page with the summary's own title, else 0."""
        found = bool(present_anchors(doc, (labels.TITLE,)))
        kind = DocKind.ORDER_SUMMARY if found else DocKind.UNKNOWN
        return Detection(score=1.0 if found else 0.0, doc_kind=kind)

    def parse(self, doc: ExtractedDocument) -> ParserResult:
        redacted = redact_document(doc, REDACTION_LABELS)
        lines = [line for page in redacted.pages for line in page.lines]
        table = _read_table(lines)
        order_id = _field(lines, labels.ORDER_ID_LABEL)
        ordered_at = _order_time(lines)
        merchant = _merchant(lines)
        charges = [*table.charges, *_round_off(table)]
        reasons = _reasons(
            table,
            charges,
            missing=order_id is None
            or ordered_at is None
            or merchant is None
            or len(redacted.pages) != 1
            or not redaction_verified(redacted, REDACTION_LABELS),
        )
        invoice = ParsedInvoice(
            platform=Platform.ZOMATO,
            doc_kind=DocKind.ORDER_SUMMARY,
            external_order_id=order_id or "",
            ordered_at=ordered_at[0] if ordered_at else None,
            ordered_at_precision=ordered_at[1] if ordered_at else None,
            merchant=merchant,
            items=list(table.items),
            charges=[*charges, *_unexplained(table, charges)],
            grand_total=table.total,
            layout_fingerprint=layout_fingerprint(redacted, labels.FINGERPRINT_ANCHORS),
            confidence=compute_confidence(reasons),
            review_reasons=reasons,
            parser_version=PARSER_VERSION,
        )
        return ParserResult(
            invoice,
            all_table_lines_placed=table.readable,
            suspect_wrapped_names=table.suspect_names,
        )

    def redaction_labels(self) -> RedactionLabels:
        return REDACTION_LABELS


# --- The fields -----------------------------------------------------------------------------------


def _field(lines: Sequence[Line], label: str) -> str | None:
    """The value after ``label:`` on the first line that has one."""
    values = (labelled_value(line.text, label) for line in lines)
    return next((value for value in values if value), None)


def _order_time(lines: Sequence[Line]) -> tuple[datetime, Precision] | None:
    printed = _field(lines, labels.ORDER_TIME_LABEL)
    if printed is None:
        return None
    try:
        return parse_ist_datetime(printed, formats=labels.DATETIME_FORMATS)
    except ValueError:
        return None


def _merchant(lines: Sequence[Line]) -> Merchant | None:
    """The restaurant's name and city. The licence number in the footer is not read: an invoice
    of the same order names the restaurant by its GSTIN, and would seem to disagree."""
    name = _field(lines, invoice_labels.RESTAURANT_NAME_LABEL)
    if name is None:
        return None
    city = _field(lines, invoice_labels.RESTAURANT_ADDRESS_LABEL)
    city = city.title() if city else None
    return Merchant(name_raw=name, gstin=None, fssai=None, city=city, state=None)


# --- The table ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Table:
    items: tuple[ParsedItem, ...] = ()
    charges: tuple[ParsedCharge, ...] = ()
    total: int | None = None
    readable: bool = False  # every line was read, and the total is there
    # Free text that may be an instruction is in a name or an unknown charge's label.
    suspect_names: bool = False
    unknown_charge: bool = False


def _read_table(lines: Sequence[Line]) -> _Table:
    """The dishes, then one charge a line, then the total."""
    header_at = next((i for i, ln in enumerate(lines) if ln.text == labels.TABLE_HEADER), None)
    if header_at is None:
        return _Table()
    header, below = lines[header_at], _join_packaging(lines[header_at + 1 :])
    numbers_from_x = next(word.x0 for word in header.words if word.text == "Quantity")
    dishes: list[TableLine] = []
    charge_lines: list[re.Match[str] | None] = []
    for line in below:
        split = TableLine.of(line, numbers_from_x)
        if charge_lines or _is_charge(split):
            charge_lines.append(_CHARGE_LINE.fullmatch(line.text))
        else:
            dishes.append(split)
    if not charge_lines or not dishes:
        return _Table()
    items, suspect_items, items_readable = _read_items(dishes)
    *charge_matches, total_match = charge_lines
    charges = [_read_charge(match) for match in charge_matches]
    total = None
    if total_match is not None and total_match["label"] == labels.TOTAL_LABEL:
        total = parse_money_or_none(total_match["amount"])
    read = [charge for charge in charges if charge is not None]
    unknown = [charge.label_raw for charge in read if not _is_known(charge)]
    return _Table(
        items=tuple(items),
        charges=tuple(read),
        total=total,
        readable=items_readable and len(read) == len(charges) and total is not None,
        suspect_names=suspect_items or not all(map(_reads_as_name, unknown)),
        unknown_charge=bool(unknown),
    )


def _join_packaging(lines: Sequence[Line]) -> list[Line]:
    """The lines, with packaging as one "label amount" line like every other charge. It is printed
    as three: its label, the amount alone, and a note, which is left out. Only the known label and
    note are joined; anything else around an amount stays as it is, and cannot be read."""
    joined: list[Line] = []
    rest = list(lines)
    while rest:
        line, *rest = rest
        if (
            labels.PACKAGING_LABEL.fullmatch(line.text)
            and [below.text for below in rest[1:2]] == [labels.PACKAGING_NOTE]
            and _AMOUNT_ALONE.fullmatch(rest[0].text)
        ):
            amount, _note, *rest = rest
            line = line_with_text(f"{line.text} {amount.text}", (*line.words, *amount.words))
        joined.append(line)
    return joined


def _is_charge(split: TableLine) -> bool:
    """A line with one amount. A dish has three numbers, a wrapped part of its name none."""
    return sum("₹" in number for number in split.numbers) == 1


def _read_items(dishes: Sequence[TableLine]) -> tuple[list[ParsedItem], bool, bool]:
    """The dishes, whether a wrapped name is suspect, and whether every line could be read."""
    groups, readable = group_around_number_lines(dishes, min(dish.x0 for dish in dishes))
    items: list[ParsedItem] = []
    suspect = False
    for line_no, (number_line, texts) in enumerate(groups, start=1):
        quantity, *prices = number_line.numbers
        amounts = read_values(prices, "MM")
        if amounts is None or not texts or not _QUANTITY.fullmatch(quantity) or int(quantity) < 1:
            readable = False
            continue
        suspect = suspect or not all(map(_reads_as_name, texts[1:]))
        name, variant = split_variant(" ".join(texts))
        items.append(
            ParsedItem(
                line_no=line_no,
                line_kind=LineKind.ITEM,
                parent_line_no=None,
                raw_name=name,
                variant_raw=variant,
                is_veg=None,  # not printed
                quantity=Decimal(quantity),
                quantity_unit=None,
                unit_price=amounts[0],
                line_total=amounts[1],
            )
        )
    return items, suspect, readable


def _reads_as_name(text: str) -> bool:
    return reads_as_dish_name(text, labels.INSTRUCTION_PATTERNS)


def _is_known(charge: ParsedCharge) -> bool:
    label = charge.label_raw
    if charge.kind is ChargeKind.DISCOUNT and labels.DISCOUNT_LABEL.fullmatch(label):
        return True
    return label == labels.TAXES_LABEL or _fee_kind(label) is not None


def _fee_kind(label: str) -> ChargeKind | None:
    if labels.PACKAGING_LABEL.fullmatch(label):
        return ChargeKind.PACKAGING
    return labels.CHARGE_LABELS.get(label.casefold())


def _read_charge(match: re.Match[str] | None) -> ParsedCharge | None:
    """One line under the dishes. What is taken off is a discount, whatever it is called."""
    amount = None if match is None else parse_money_or_none(match["amount"])
    if match is None or amount is None:
        return None
    label = match["label"]
    if amount < 0:
        return discount_charge(label, -amount)
    if label == labels.TAXES_LABEL:
        return tax_charge(label, amount, component=None, rate_bp=None, taxed_kind=None)
    return fee_charge(_fee_kind(label) or ChargeKind.OTHER, label, amount)


# --- Checks ---------------------------------------------------------------------------------------


def _round_off(table: _Table) -> list[ParsedCharge]:
    """What the printed lines, each rounded on its own, are off from the total: at most as much
    as their number explains. More is left for the exact check to flag."""
    residual = _residual(table, table.charges)
    if not table.readable or residual == 0 or abs(residual) > summary_slack(len(table.charges)):
        return []
    return [round_off_charge(residual)]


def _unexplained(table: _Table, charges: Sequence[ParsedCharge]) -> list[ParsedCharge]:
    """What the lines leave open of the printed total, which is what was paid. The checks have
    already sent such a summary to review."""
    residual = _residual(table, charges)
    return [unexplained_charge(residual)] if residual else []


def _residual(table: _Table, charges: Sequence[ParsedCharge]) -> int:
    """What the printed total is above the dishes and ``charges``; 0 without a total."""
    if table.total is None:
        return 0
    return table.total - counted_item_total(table.items) - sum(c.amount for c in charges)


def _reasons(
    table: _Table, charges: Sequence[ParsedCharge], *, missing: bool
) -> list[ReviewReason]:
    mismatch = table.total is not None and bool(
        validate_arithmetic(table.items, charges, table.total)
    )
    checks = (
        (missing or not table.readable, ReviewReason.MISSING_FIELD),
        (table.unknown_charge, ReviewReason.UNKNOWN_CHARGE_LABEL),
        (mismatch, ReviewReason.ARITHMETIC_MISMATCH),
    )
    return [reason for found, reason in checks if found]
