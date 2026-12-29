"""Parser for the Zomato invoice PDF: the tax invoices Zomato issues for one order, in one file.

Each is a page of its own (layout in ``docs/parsers/zomato-layout.md``):

1. the merchant invoice Eternal (Zomato) issues "on behalf of" the restaurant: restaurant
   details, the item table, restaurant charges such as packaging, and ``Total Value``;
2. Eternal's own platform-fee invoice: the platform fee and similar fees, and ``Total``;
3. the delivery fee, issued "on behalf of" the delivery partner, when one was paid.

They become ONE ``ParsedInvoice`` whose grand total adds them all up: ``COMBINED`` when the food
comes with fees, ``MERCHANT_TAX_INVOICE`` for the food alone. Zomato leaves out the food when the
restaurant issues its invoice itself; such a file is a ``FEE_INVOICE``, with no items and no
restaurant. The order's summary (``summary.py``) then has the food.

The parser only ever reads the REDACTED document, the same one the pipeline stores as the
snapshot, so customer data cannot reach the invoice and re-parsing a snapshot gives the same
invoice by construction. Outside the tables only allow-listed lines survive redaction. A page
without its table header or without a customer-block label above it cannot prove redaction
worked there; the document is parsed but flagged ``missing_field`` (and the pipeline keeps no
snapshot). So is a page whose totals row drifted, a header field printed with a value that
does not fit (e.g. a malformed GSTIN) or a restaurant name that wraps or shares a word with the
customer's name (redaction reduces those to their label), and a missing GSTIN or FSSAI line.
Redaction leaves table lines to the parser, so a table line the parser cannot place (e.g. a free
text note under an item) flags the invoice ``missing_field`` and is reported through
``ParserResult.all_table_lines_placed``; the pipeline then keeps no snapshot.

Nothing is guessed. A missing or unreadable value adds ``missing_field`` (the value is ``None``
or the row is left out), an unmapped charge label is kept as ``other`` and adds
``unknown_charge_label``, and every printed total is cross-checked (``checks.py``). The printed
numbers are rounded one by one, so the rows can miss the grand total by a few paise
(``round_off_limit``); that residual becomes one ``round_off`` charge labelled
``rounding (derived)`` and the final rows must then add up exactly. A larger difference is
``arithmetic_mismatch``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import Enum, auto

from app.parsers.base import Detection, ParserResult
from app.parsers.charges import discount_charge, fee_charge, round_off_charge, tax_charge
from app.parsers.document import ExtractedDocument, Line, Page
from app.parsers.fingerprint import layout_fingerprint, present_anchors
from app.parsers.free_text import split_variant
from app.parsers.gst import state_from_gstin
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
    TaxComponent,
)
from app.parsers.money import parse_unrounded_money_or_none
from app.parsers.redaction import RedactionLabels, redact_document, redaction_verified
from app.parsers.timeutil import Precision, parse_ist_datetime
from app.parsers.validation import compute_confidence, validate_arithmetic
from app.parsers.zomato import labels
from app.parsers.zomato.checks import (
    fee_table_adds_up,
    merchant_table_adds_up,
    round_off_limit,
)
from app.parsers.zomato.tables import (
    FeeTable,
    ItemRow,
    MerchantTable,
    TaxedRow,
    TotalsRow,
    read_delivery_table,
    read_merchant_table,
    read_platform_table,
)

__all__ = ["KNOWN_FINGERPRINTS", "PARSER_VERSION", "ZomatoInvoiceParser"]

PARSER_VERSION = "zomato-invoice-2.7.0"

# Layouts accepted without review: anchors + PDF producer + page sizes, so no personal data by
# construction (see fingerprint.py). The real ones come from 78 real invoices of two users; the
# others are the synthetic fixtures in tests/fixtures/synth.
# Add a new layout here deliberately, only after reviewing an invoice that carries it.
KNOWN_FINGERPRINTS: frozenset[str] = frozenset(
    {
        # Real: merchant + platform-fee pages, 2 Letter pages, Ghostscript (71 of 78).
        "4f7156f0a53a376e9d542a09cdf98054e8d10b5db5a0570370756d38176eeed1",
        # Real: the same with the merchant table header wrapped over three lines (4 of 78).
        "bbf0aad616ce7dae122af3bffaf8e990773cd8a2c16bc204a031f5ed57259f69",
        # Real, without the food: the platform-fee page alone (3 of 79), and with the delivery
        # partner's page (1 of 79). All three bills in one file were never seen, so the first one
        # goes to review.
        "c413b22b5e60ffb8a29d74bbc5c3590bc049482932f4754e45e0547146b2ec09",
        "622a834be8245073e59fd4e61342f0fcd6aaec8d5ddaa9fc7507417f1f9d9530",
        # Synthetic fixtures: combined (2 pages) and merchant-only (1 page).
        "2f249c3951421064670be1db224d2280c83b5dc382b085c72d2b728bd3736552",
        "aea525f6704d1f73f5d98da3d6018931a6e6a8a340016c3761f494eeca270aeb",
        # Synthetic, with the wrapped header.
        "ee82a3e77a61be3734cbac1d4488b354bcaefc73851904a025f4c150b7861f35",
        # Synthetic: platform fee, delivery fee, both, and both with the food.
        "ad06609603d7ea7ff6c1327c418f806b055f0b24eee27e6bc97be7f90aff19e5",
        "335334992dd170528748b69ef34fe77e6f8139fdcd0cf8bd8f7cf7c76d3cf692",
        "57c1026e6f60ef4cd3fc0999a9d0d3123937cf8197881f6e4d050249d77b1bb0",
        "839ad93019ae1415ef35da7abaca2fe4355b9243da30fdfcf049af60186d1897",
    }
)


class ZomatoInvoiceParser:
    platform = Platform.ZOMATO
    parser_version = PARSER_VERSION
    known_fingerprints = KNOWN_FINGERPRINTS

    def detect(self, doc: ExtractedDocument) -> Detection:
        """Score = fraction of the anchors of the detected bills that are present (any case).

        Without a Zomato marker the score is 0: the table wording is generic GST language, so
        another platform's invoice is never claimed.
        """
        if not present_anchors(doc, labels.ZOMATO_MARKERS):
            return Detection(score=0.0, doc_kind=DocKind.UNKNOWN)
        bills = _bills(doc)
        anchors = {anchor for bill in bills for anchor in _ANCHORS[bill]}
        score = len(present_anchors(doc, tuple(anchors))) / len(anchors)
        return Detection(score=score, doc_kind=_doc_kind(bills))

    def parse(self, doc: ExtractedDocument) -> ParserResult:
        redacted = redact_document(doc, labels.REDACTION_LABELS)
        bills = _bills(redacted)
        reading = _read(_Parts.of(redacted, bills))
        reasons = reading.reasons(
            redaction_verified=redaction_verified(redacted, labels.REDACTION_LABELS),
            header_fields_readable=not _unreadable_header_field(redacted),
        )
        invoice = ParsedInvoice(
            platform=Platform.ZOMATO,
            doc_kind=_doc_kind(bills),
            external_order_id=reading.order_id or "",
            ordered_at=reading.ordered_at[0] if reading.ordered_at else None,
            ordered_at_precision=reading.ordered_at[1] if reading.ordered_at else None,
            merchant=reading.merchant,
            items=reading.items,
            charges=reading.charges,
            grand_total=reading.grand_total,
            layout_fingerprint=layout_fingerprint(redacted, labels.FINGERPRINT_ANCHORS),
            confidence=compute_confidence(reasons),
            review_reasons=reasons,
            parser_version=PARSER_VERSION,
        )
        # The table readers mark a table unreadable whenever one of its lines could not be
        # placed, so "readable" is exactly "every table line placed" (see tables.py).
        return ParserResult(
            invoice,
            all_table_lines_placed=reading.tables_readable,
            suspect_wrapped_names=reading.suspect_wrapped_names,
        )

    def redaction_labels(self) -> RedactionLabels:
        return labels.REDACTION_LABELS


class _Bill(Enum):
    """One tax invoice inside the PDF."""

    MERCHANT = auto()
    PLATFORM = auto()
    DELIVERY = auto()


_ANCHORS: Mapping[_Bill, tuple[str, ...]] = {
    _Bill.MERCHANT: labels.MERCHANT_ANCHORS,
    _Bill.PLATFORM: labels.PLATFORM_ANCHORS,
    _Bill.DELIVERY: labels.DELIVERY_ANCHORS,
}


def _is_delivery(page: Page) -> bool:
    return any(labels.DELIVERY_SERVICE_LINE.fullmatch(line.text.strip()) for line in page.lines)


def _bills(doc: ExtractedDocument) -> tuple[_Bill, ...]:
    """The bills in the document. One with none is taken for a damaged merchant invoice, which
    ``parse`` then flags."""
    others = replace(doc, pages=tuple(page for page in doc.pages if not _is_delivery(page)))
    found = {
        _Bill.MERCHANT: bool(present_anchors(others, labels.MERCHANT_ANCHORS)),
        _Bill.PLATFORM: bool(present_anchors(others, (labels.PLATFORM_TABLE_HEADER,))),
        _Bill.DELIVERY: len(others.pages) < len(doc.pages),
    }
    return tuple(bill for bill in _Bill if found[bill]) or (_Bill.MERCHANT,)


def _doc_kind(bills: Sequence[_Bill]) -> DocKind:
    if _Bill.MERCHANT not in bills:
        return DocKind.FEE_INVOICE
    return DocKind.COMBINED if len(bills) > 1 else DocKind.MERCHANT_TAX_INVOICE


# --- Splitting the document into its bills ------------------------------------------------------


@dataclass(frozen=True)
class _Part:
    """One bill inside the PDF: its table header, the lines under it on the same page, and every
    line from its header up to the next bill's (for the "settled" sentence)."""

    header: Line | None
    table_lines: tuple[Line, ...]
    lines: tuple[Line, ...]


@dataclass(frozen=True)
class _Parts:
    before_merchant_table: tuple[Line, ...]  # restaurant details and invoice date
    bills: Mapping[_Bill, _Part]
    # A second table header of one kind (a repeated page, two invoices merged into one PDF):
    # only the first of each is read, so the lines of the others are never placed.
    extra_tables: bool

    @classmethod
    def of(cls, doc: ExtractedDocument, bills: Sequence[_Bill]) -> _Parts:
        located = [(page.number, line) for page in doc.pages for line in page.lines]
        delivery_pages = {page.number for page in doc.pages if _is_delivery(page)}
        headers = [
            (index, bill)
            for index, (page, line) in enumerate(located)
            if (bill := _billed_by(line, on_delivery_page=page in delivery_pages)) is not None
        ]
        first = {bill: index for index, bill in reversed(headers)}
        starts = sorted(first.values())
        merchant_at = first.get(_Bill.MERCHANT, min(starts, default=len(located)))
        # Its details are printed above the table, on its page.
        before = [
            line
            for page, line in located[:merchant_at]
            if merchant_at == len(located) or page == located[merchant_at][0]
        ]
        ends = dict(zip(starts, [*starts[1:], len(located)], strict=True))
        return cls(
            before_merchant_table=tuple(before),
            bills={
                bill: _part(located, first[bill], ends[first[bill]])
                if bill in first
                else _Part(None, (), ())
                for bill in bills
            },
            extra_tables=len(headers) > len(first),
        )


def _billed_by(line: Line, *, on_delivery_page: bool) -> _Bill | None:
    """The bill whose table starts at this line, if one does."""
    if line.text == labels.PLATFORM_TABLE_HEADER:
        return _Bill.PLATFORM
    if line.text in labels.MERCHANT_TABLE_HEADERS:
        return _Bill.DELIVERY if on_delivery_page else _Bill.MERCHANT
    return None


def _part(located: Sequence[tuple[int, Line]], header_at: int, end: int) -> _Part:
    page, header = located[header_at]
    below = located[header_at + 1 : end]
    return _Part(
        header=header,
        table_lines=tuple(line for line_page, line in below if line_page == page),
        lines=tuple(line for _, line in located[header_at:end]),
    )


# --- Reading the fields ---------------------------------------------------------------------


@dataclass(frozen=True)
class _Settled:
    """The "Amount of ... settled ... against Order ID ... dated ..." sentence of one part."""

    amount: int | None
    order_id: str
    ordered_on: tuple[datetime, Precision] | None


@dataclass(frozen=True)
class _Reading:
    order_id: str | None
    ordered_at: tuple[datetime, Precision] | None
    merchant: Merchant | None
    items: list[ParsedItem]
    charges: list[ParsedCharge]
    grand_total: int | None
    missing_field: bool
    arithmetic_ok: bool
    tables_readable: bool  # every line of every table was placed in a row
    suspect_wrapped_names: bool  # an item name joined a line that is no dish name

    def reasons(
        self, *, redaction_verified: bool, header_fields_readable: bool
    ) -> list[ReviewReason]:
        reasons: list[ReviewReason] = []
        if self.missing_field or not redaction_verified or not header_fields_readable:
            reasons.append(ReviewReason.MISSING_FIELD)
        if any(charge.kind is ChargeKind.OTHER for charge in self.charges):
            reasons.append(ReviewReason.UNKNOWN_CHARGE_LABEL)
        if not self.arithmetic_ok or self._totals_mismatch():
            reasons.append(ReviewReason.ARITHMETIC_MISMATCH)
        return reasons

    def _totals_mismatch(self) -> bool:
        # Ruling R13: without a grand total there is nothing to check the sums against.
        if self.grand_total is None:
            return False
        return bool(validate_arithmetic(self.items, self.charges, self.grand_total))


def _read(parts: _Parts) -> _Reading:
    food = parts.bills.get(_Bill.MERCHANT)
    merchant_table = None if food is None else _merchant_table(food)
    fee_tables = [
        _fee_table(parts.bills[bill], reader)
        for bill, reader in _FEE_READERS.items()
        if bill in parts.bills
    ]
    settled = [_settled(part) for part in parts.bills.values()]
    totals = _bill_totals(merchant_table, fee_tables)
    order_id = _only_value(s.order_id for s in settled if s is not None)
    ordered_at = _order_date(settled, parts.before_merchant_table)
    merchant = None if food is None else _merchant(parts.before_merchant_table)
    items = [] if merchant_table is None else _items(merchant_table.items)
    grand_total = _grand_total(totals)
    tables_readable = (
        (merchant_table is None or merchant_table.readable)
        and all(table.readable for table in fee_tables)
        and not parts.extra_tables
    )
    arithmetic_ok = (
        (merchant_table is None or merchant_table_adds_up(merchant_table))
        and all(fee_table_adds_up(table) for table in fee_tables)
        and _settled_amounts_match(settled, totals)
    )
    charges = _charges(merchant_table, fee_tables)
    if arithmetic_ok:
        # Only a table that checked out may explain a rounding residual; otherwise the
        # residual is left visible and the exact total check flags it.
        food_rows = (
            0 if merchant_table is None else len(merchant_table.items) + len(merchant_table.charges)
        )
        taxed_rows = food_rows + sum(len(table.rows) for table in fee_tables)
        charges += _round_off(items, charges, grand_total, taxed_rows)
    food_missing = food is not None and (
        merchant is None or not items or not _ids_printed(parts.before_merchant_table)
    )
    return _Reading(
        order_id=order_id,
        ordered_at=ordered_at,
        merchant=merchant,
        items=items,
        charges=charges,
        grand_total=grand_total,
        missing_field=(
            any(s is None or s.amount is None for s in settled)
            or order_id is None
            or ordered_at is None
            or food_missing
            or grand_total is None
            or not tables_readable
        ),
        arithmetic_ok=arithmetic_ok,
        tables_readable=tables_readable,
        suspect_wrapped_names=merchant_table is not None
        and any(row.suspect_wrapped for row in merchant_table.items),
    )


def _ids_printed(lines: Sequence[Line]) -> bool:
    """Whether the restaurant's GSTIN line (a GSTIN, "UNREGISTERED" or blank) and FSSAI line were
    both printed, as on every real sample. A missing one is never guessed; one that could not be
    read is found by ``_unreadable_header_field``."""
    return all(
        any(labelled_value(line.text, label) is not None for line in lines)
        for label in (labels.RESTAURANT_GSTIN_LABEL, labels.RESTAURANT_FSSAI_LABEL)
    )


def _unreadable_header_field(doc: ExtractedDocument) -> bool:
    """Whether redaction left a label-only stub of a header field: the field was printed (a
    GSTIN, an FSSAI number, ...) but its value did not fit, so it was not kept or read."""
    stubs = {field.label.casefold() for field in labels.HEADER_FIELDS}
    return any(line.text.strip().casefold() in stubs for page in doc.pages for line in page.lines)


def _merchant_table(part: _Part) -> MerchantTable:
    if part.header is None:
        return MerchantTable((), (), None, None, readable=False)
    return read_merchant_table(part.header, part.table_lines)


def _fee_table(part: _Part, read: Callable[[Line, Sequence[Line]], FeeTable]) -> FeeTable:
    if part.header is None:
        return FeeTable((), None, readable=False)
    return read(part.header, part.table_lines)


# The bills that hold only fees, in the order their charges are kept.
_FEE_READERS: Mapping[_Bill, Callable[[Line, Sequence[Line]], FeeTable]] = {
    _Bill.PLATFORM: read_platform_table,
    _Bill.DELIVERY: read_delivery_table,
}


def _settled(part: _Part) -> _Settled | None:
    """The part's settled sentence; ``None`` unless exactly one line reads as one."""
    found = [m for m in (labels.SETTLED_PATTERN.fullmatch(line.text) for line in part.lines) if m]
    if len(found) != 1:
        return None
    match = found[0]
    return _Settled(
        amount=parse_unrounded_money_or_none(match["amount"]),
        order_id=match["order_id"] or match["bracketed_order_id"],
        ordered_on=_date(match["date"] or match["bracketed_date"]),
    )


def _only_value[T](values: Iterable[T]) -> T | None:
    """The single distinct value, or ``None`` when there is none or they disagree."""
    distinct = set(values)
    return next(iter(distinct)) if len(distinct) == 1 else None


def _order_date(
    settled: Sequence[_Settled | None], before_table: Sequence[Line]
) -> tuple[datetime, Precision] | None:
    """The order date printed in the settled sentences ("against Order ID ... dated ..."); they
    must agree. Only when no sentence gives one is the merchant "Invoice Date" used instead."""
    printed = [s.ordered_on for s in settled if s is not None]
    if not printed:
        return _invoice_date(before_table)
    return _only_value(printed)


def _bill_totals(
    merchant_table: MerchantTable | None, fee_tables: Sequence[FeeTable]
) -> list[TotalsRow | None]:
    """The printed total of each bill, in the order of ``_Bill``; None for one not read."""
    food = [] if merchant_table is None else [merchant_table.merchant_total]
    return [*food, *(table.total for table in fee_tables)]


def _settled_amounts_match(
    settled: Sequence[_Settled | None], totals: Sequence[TotalsRow | None]
) -> bool:
    """Each settled amount equals its bill's printed total (when both could be read)."""
    return all(
        sentence is None
        or sentence.amount is None
        or total is None
        or sentence.amount == total.total
        for sentence, total in zip(settled, totals, strict=True)
    )


def _field(lines: Sequence[Line], label: str) -> str | None:
    """The value after ``label:`` on the first line that has one (any case)."""
    for line in lines:
        value = labelled_value(line.text, label)
        if value:
            return value
    return None


def _first_token(lines: Sequence[Line], label: str) -> str | None:
    value = _field(lines, label)
    return value.split()[0] if value else None


def _merchant(lines: Sequence[Line]) -> Merchant | None:
    """The restaurant from its labelled lines. The state comes from the GSTIN's state code
    (official table, ``None`` without a GSTIN). The city is what the address ends with, all that
    redaction leaves of it, in one spelling ("JAIPUR" and "Jaipur" are one city); ``None`` when
    that does not read as a city."""
    name = _field(lines, labels.RESTAURANT_NAME_LABEL)
    if not name:
        return None
    printed_gstin = _first_token(lines, labels.RESTAURANT_GSTIN_LABEL)
    # A missing GSTIN line is not "UNREGISTERED": ``_read`` flags it (``_ids_printed``).
    gstin = None if printed_gstin in (None, labels.UNREGISTERED_GSTIN) else printed_gstin
    city = _field(lines, labels.RESTAURANT_ADDRESS_LABEL)
    return Merchant(
        name_raw=name,
        gstin=gstin,
        fssai=_first_token(lines, labels.RESTAURANT_FSSAI_LABEL),
        city=city.title() if city else None,
        state=state_from_gstin(gstin),
    )


def _invoice_date(lines: Sequence[Line]) -> tuple[datetime, Precision] | None:
    printed = _field(lines, labels.INVOICE_DATE_LABEL)
    return None if printed is None else _date(printed)


def _date(printed: str) -> tuple[datetime, Precision] | None:
    try:
        return parse_ist_datetime(printed, formats=labels.DATETIME_FORMATS)
    except ValueError:
        return None


def _grand_total(totals: Sequence[TotalsRow | None]) -> int | None:
    """What the user paid: the totals of all bills."""
    read = [total.total for total in totals if total is not None]
    return sum(read) if len(read) == len(totals) else None


# --- Items and charges -------------------------------------------------------------------------


def _items(rows: Sequence[ItemRow]) -> list[ParsedItem]:
    """One ITEM per row. ``line_total`` is the gross value (the discount becomes a charge) and
    ``unit_price`` is gross / quantity. When that does not divide exactly, the truncated price is
    kept and the exact line check of ``validate_arithmetic`` flags the invoice: never rounded
    silently."""
    items: list[ParsedItem] = []
    for line_no, row in enumerate(rows, start=1):
        quantity = row.quantity
        name, variant = split_variant(row.label)
        items.append(
            ParsedItem(
                line_no=line_no,
                line_kind=LineKind.ITEM,
                parent_line_no=None,
                raw_name=name,
                variant_raw=variant,
                is_veg=None,  # not printed
                quantity=quantity,
                quantity_unit=None,
                unit_price=int(Decimal(row.gross) / quantity),
                line_total=row.gross,
            )
        )
    return items


def _charges(
    merchant_table: MerchantTable | None, fee_tables: Sequence[FeeTable]
) -> list[ParsedCharge]:
    """Charges in a fixed order (ruling R17). Merchant part: restaurant charges, one aggregated
    discount, then taxes; each fee bill: fees, a discount on them, then taxes. Taxes are summed
    per column, rate and taxed charge (food tax has ``taxed_charge_kind=None``)."""
    charges: list[ParsedCharge] = []
    if merchant_table is not None:
        food: list[tuple[TaxedRow, ChargeKind | None]] = [(r, None) for r in merchant_table.items]
        charges += _billed(food, merchant_table.charges)
    for table in fee_tables:
        charges += _billed([], table.rows)
    return charges


def _billed(
    food: Sequence[tuple[TaxedRow, ChargeKind | None]], fee_rows: Sequence[TaxedRow]
) -> list[ParsedCharge]:
    """The charges of one bill: its fees, one discount over all its rows, then the taxes."""
    fees = [(row, _charge_kind(row.label)) for row in fee_rows]
    charges = [fee_charge(kind, row.label, row.gross) for row, kind in fees]
    discount = sum(row.discount for row, _ in (*food, *fees))
    if discount:
        charges.append(discount_charge(labels.DISCOUNT_LABEL, discount))
    return [*charges, *_taxes([*food, *fees])]


def _charge_kind(label: str) -> ChargeKind:
    """Mapped only through ``labels.CHARGE_LABELS``; an unknown label is ``other`` (flagged)."""
    normalised = " ".join(label.split()).casefold()
    return labels.CHARGE_LABELS.get(normalised, ChargeKind.OTHER)


def _round_off(
    items: Sequence[ParsedItem],
    charges: Sequence[ParsedCharge],
    grand_total: int | None,
    taxed_rows: int,
) -> list[ParsedCharge]:
    """The derived ``round_off`` charge that makes items + charges equal the grand total.

    Every printed number is rounded on its own (``checks.py``), so the rows may miss the grand
    total by up to ``round_off_limit``. Only a residual within that bound becomes a charge; none,
    or a larger one, adds nothing (a larger one then fails the exact total check as
    ``arithmetic_mismatch``).
    """
    if grand_total is None:
        return []
    residual = grand_total - sum(i.line_total for i in items) - sum(c.amount for c in charges)
    if residual == 0 or abs(residual) > round_off_limit(taxed_rows):
        return []
    return [round_off_charge(residual)]


def _taxes(rows: Sequence[tuple[TaxedRow, ChargeKind | None]]) -> list[ParsedCharge]:
    """Printed tax amounts summed per (column, rate, taxed charge), in first-seen order."""
    sums: dict[tuple[str, TaxComponent, int | None, ChargeKind | None], int] = {}
    for row, taxed_kind in rows:
        for cell in row.taxes:
            key = (cell.label, cell.component, cell.rate_bp, taxed_kind)
            sums[key] = sums.get(key, 0) + cell.amount
    return [
        tax_charge(label, amount, component, rate_bp, taxed_kind)
        for (label, component, rate_bp, taxed_kind), amount in sums.items()
    ]
