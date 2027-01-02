"""Parser for the email Swiggy and Toing send when an order is delivered, printed as a PDF or
as it was sent (``app.parsers.mail``).

The one document that says what was paid: the coupon and the other discounts are on none of the
order's bills (``app.parsers.swiggy.invoice``). So it is the order's summary, as Zomato's receipt
is, and outranks them. Swiggy's prices have GST in them; Toing prints the taxes as one amount.

As with the bills, the parser reads only the REDACTED document, the one stored as the snapshot, and
nothing is guessed: a field that is missing, a line that cannot be read, an unknown charge or a
total that does not add up sends the email to review. What was paid is never lost by that: the
part of it the lines do not explain is a line of its own.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from app.parsers.base import Detection, ParserResult
from app.parsers.charges import (
    discount_charge,
    fee_charge,
    round_off_charge,
    tax_charge,
    unexplained_charge,
)
from app.parsers.document import ExtractedDocument, Line
from app.parsers.fingerprint import layout_fingerprint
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
from app.parsers.money import parse_money, parse_money_or_none
from app.parsers.redaction import RedactionLabels, redact_document, redaction_verified
from app.parsers.swiggy import email_labels as labels
from app.parsers.swiggy.email_fields import arrange
from app.parsers.timeutil import Precision, parse_ist_datetime
from app.parsers.validation import compute_confidence, counted_item_total, validate_arithmetic

__all__ = ["KNOWN_FINGERPRINTS", "PARSER_VERSION", "SwiggyEmailParser"]

PARSER_VERSION = "swiggy-email-1.0.0"

# Layouts accepted without review (see fingerprint.py). The page is always the same size here.
KNOWN_FINGERPRINTS: frozenset[str] = frozenset(
    {
        # Printed from a browser: Swiggy's and Toing's are the same (1 of each).
        "642081f31908509e99adee1c8c945f10b4107c8ad3c32689857a089fe997410e",
        # The email itself (app.parsers.mail): again the same for both (1 of each).
        "20e827fd1c4b1500e9645173fc7ea05b8870866570979f917ca68bbcf6b7f380",
        # Synthetic fixtures.
        "6a06545ed9088923d465c0ec0025f5a0c0f3e65e97570bb931080c2dcc68e350",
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

# What is paid is rounded to the rupee, so less than one is left open by that alone.
_RUPEE = 100
# Two lines of one wrapped label are nearer than this many times their height; two rows are not.
_WRAP_PITCH = 1.9
# "Masala Dosa x2 ₹240", "Extra discount for you - ₹40": a label, then one amount.
_AMOUNT_LINE = re.compile(r"(?P<label>.*?)\s*(?P<amount>(?:-\s?)?₹\s?\S+)")
_DISH = re.compile(r"(?P<name>.+) x(?P<quantity>[1-9]\d{0,2})")


class SwiggyEmailParser:
    platform = Platform.SWIGGY
    parser_version = PARSER_VERSION
    known_fingerprints = KNOWN_FINGERPRINTS

    def detect(self, doc: ExtractedDocument) -> Detection:
        """1 for an email that could be arranged: it has all its parts, once."""
        found = _field(_lines(arrange(doc)), labels.APP_LABEL) is not None
        kind = DocKind.ORDER_SUMMARY if found else DocKind.UNKNOWN
        return Detection(score=1.0 if found else 0.0, doc_kind=kind)

    def parse(self, doc: ExtractedDocument) -> ParserResult:
        redacted = redact_document(doc, REDACTION_LABELS)
        lines = _lines(redacted)
        bill = _read_bill(lines)
        order_id = _field(lines, labels.ORDER_ID_LABEL)
        ordered_at = _order_time(lines)
        merchant = _merchant(lines)
        charges = [*bill.charges, *_savings(lines, bill)]
        residual = _residual(bill, charges)
        if bill.readable and 0 < abs(residual) < _RUPEE:
            charges.append(round_off_charge(residual))
        reasons = _reasons(
            bill,
            charges,
            missing=order_id is None
            or ordered_at is None
            or merchant is None
            or not redaction_verified(redacted, REDACTION_LABELS),
        )
        unexplained = _residual(bill, charges)
        if unexplained:
            charges.append(unexplained_charge(unexplained))
        invoice = ParsedInvoice(
            platform=Platform.SWIGGY,
            brand=labels.BRANDS[_field(lines, labels.APP_LABEL) or "Swiggy"],
            doc_kind=DocKind.ORDER_SUMMARY,
            external_order_id=order_id or "",
            ordered_at=ordered_at[0] if ordered_at else None,
            ordered_at_precision=ordered_at[1] if ordered_at else None,
            merchant=merchant,
            items=list(bill.items),
            charges=charges,
            grand_total=bill.total,
            layout_fingerprint=layout_fingerprint(redacted, labels.FINGERPRINT_ANCHORS),
            confidence=compute_confidence(reasons),
            review_reasons=reasons,
            parser_version=PARSER_VERSION,
        )
        return ParserResult(
            invoice,
            all_table_lines_placed=bill.readable,
            suspect_wrapped_names=bill.suspect_names,
        )

    def redaction_labels(self) -> RedactionLabels:
        return REDACTION_LABELS


# --- The fields -----------------------------------------------------------------------------------


def _lines(doc: ExtractedDocument) -> list[Line]:
    return [line for page in doc.pages for line in page.lines]


def _field(lines: Sequence[Line], label: str) -> str | None:
    values = (labelled_value(line.text, label) for line in lines)
    return next((value for value in values if value), None)


def _order_time(lines: Sequence[Line]) -> tuple[datetime, Precision] | None:
    try:
        return parse_ist_datetime(
            _field(lines, labels.ORDER_TIME_LABEL) or "", formats=labels.DATETIME_FORMATS
        )
    except ValueError:
        return None


def _merchant(lines: Sequence[Line]) -> Merchant | None:
    name = _field(lines, labels.RESTAURANT_NAME_LABEL)
    if name is None:
        return None
    city = _field(lines, labels.RESTAURANT_CITY_LABEL)
    return Merchant(name_raw=name, gstin=None, fssai=None, city=city, state=None)


# --- The bill -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Row:
    """A dish or a charge: its printed lines without the amount, and the amount."""

    texts: tuple[str, ...]
    amount: int

    @property
    def label(self) -> str:
        return " ".join(self.texts)


@dataclass(frozen=True)
class _Bill:
    items: tuple[ParsedItem, ...] = ()
    charges: tuple[ParsedCharge, ...] = ()
    total: int | None = None
    readable: bool = False  # every line was read
    # Free text that may be an instruction is in a name or an unknown charge's label.
    suspect_names: bool = False
    unknown_charge: bool = False


def _read_bill(lines: Sequence[Line]) -> _Bill:
    """The dishes, then the charges, then what was paid."""
    texts = [line.text for line in lines]
    if labels.TABLE_HEADER not in texts:
        return _Bill()
    *body, last = lines[texts.index(labels.TABLE_HEADER) + 1 :]
    paid = _AMOUNT_LINE.fullmatch(last.text)
    if paid is None or paid["label"] != labels.TOTAL_LABEL:
        return _Bill()
    rows = [_read_row(group) for group in _groups(body)]
    read = [row for row in rows if row is not None]
    dishes = [(row, match) for row in read if (match := _DISH.fullmatch(row.label))]
    others = read[len(dishes) :]
    in_order = [row for row, _ in dishes] == read[: len(dishes)]
    charges = [_read_charge(row) for row in others]
    unknown = [c.label_raw for c in charges if not _is_known(c)]
    return _Bill(
        items=tuple(_item(n, row, match) for n, (row, match) in enumerate(dishes, start=1)),
        charges=tuple(charges),
        total=parse_money_or_none(paid["amount"]),
        readable=len(read) == len(rows)
        and bool(dishes)
        and in_order
        and all(row.amount >= 0 for row, _ in dishes),
        suspect_names=not all(
            map(_reads_as_name, [*(t for row, _ in dishes for t in row.texts[1:]), *unknown])
        ),
        unknown_charge=bool(unknown),
    )


def _groups(lines: Sequence[Line]) -> list[list[Line]]:
    """The lines of each row: a wrapped label's are close to each other."""
    groups: list[list[Line]] = []
    for line in lines:
        above = groups[-1][-1] if groups else None
        if above and line.top - above.top < _WRAP_PITCH * (above.bottom - above.top):
            groups[-1].append(line)
        else:
            groups.append([line])
    return groups


def _read_row(group: Sequence[Line]) -> _Row | None:
    """The row, if exactly one of its lines has an amount, which can be read."""
    texts: list[str] = []
    amounts: list[int | None] = []
    for line in group:
        match = _AMOUNT_LINE.fullmatch(line.text)
        text = line.text if match is None else match["label"]
        if match is not None:
            amounts.append(parse_money_or_none(match["amount"]))
        if text:
            texts.append(text)
    if len(amounts) != 1 or amounts[0] is None or not texts:
        return None
    return _Row(tuple(texts), amounts[0])


def _item(line_no: int, row: _Row, printed: re.Match[str]) -> ParsedItem:
    """The dish. Only the amount of all its portions is printed; the price of one is derived."""
    name, variant = split_variant(printed["name"])
    quantity = Decimal(printed["quantity"])
    return ParsedItem(
        line_no=line_no,
        line_kind=LineKind.ITEM,
        parent_line_no=None,
        raw_name=name,
        variant_raw=variant,
        is_veg=None,  # not printed
        quantity=quantity,
        quantity_unit=None,
        unit_price=int((row.amount / quantity).quantize(Decimal(1), ROUND_HALF_UP)),
        line_total=row.amount,
    )


def _reads_as_name(text: str) -> bool:
    return reads_as_dish_name(text, labels.INSTRUCTION_PATTERNS)


def _fee_kind(label: str) -> ChargeKind | None:
    return labels.CHARGE_LABELS.get(labels.WITH_GST.sub("", label).casefold())


def _is_known(charge: ParsedCharge) -> bool:
    if charge.kind is ChargeKind.DISCOUNT:
        return labels.DISCOUNT_LABEL.fullmatch(charge.label_raw) is not None
    return charge.kind is not ChargeKind.OTHER


def _read_charge(row: _Row) -> ParsedCharge:
    """A line under the dishes. What is taken off is a discount, whatever it is called."""
    if row.amount < 0:
        return discount_charge(row.label, -row.amount)
    if row.label == labels.TAXES_LABEL:
        return tax_charge(row.label, row.amount, component=None, rate_bp=None, taxed_kind=None)
    return fee_charge(_fee_kind(row.label) or ChargeKind.OTHER, row.label, row.amount)


# --- Checks ---------------------------------------------------------------------------------------


def _savings(lines: Sequence[Line], bill: _Bill) -> list[ParsedCharge]:
    """The savings printed above the bill, when the bill leaves them out: only if together they
    are, to the rupee, what its lines are above the amount paid."""
    found = [m for line in lines if (m := labels.SAVING_LINE.fullmatch(line.text))]
    savings = [discount_charge(m["label"], parse_money(m["amount"])) for m in found]
    missing = _residual(bill, bill.charges)
    if missing > -_RUPEE or abs(_residual(bill, [*bill.charges, *savings])) >= _RUPEE:
        return []
    return savings


def _residual(bill: _Bill, charges: Sequence[ParsedCharge]) -> int:
    """What was paid above the dishes and ``charges``; 0 when that is not known."""
    if bill.total is None:
        return 0
    return bill.total - counted_item_total(bill.items) - sum(c.amount for c in charges)


def _reasons(bill: _Bill, charges: Sequence[ParsedCharge], *, missing: bool) -> list[ReviewReason]:
    mismatch = bill.total is not None and bool(
        validate_arithmetic(bill.items, charges, bill.total, rounded_prices=True)
    )
    checks = (
        (missing or not bill.readable or bill.total is None, ReviewReason.MISSING_FIELD),
        (bill.unknown_charge, ReviewReason.UNKNOWN_CHARGE_LABEL),
        (mismatch, ReviewReason.ARITHMETIC_MISMATCH),
    )
    return [reason for found, reason in checks if found]
