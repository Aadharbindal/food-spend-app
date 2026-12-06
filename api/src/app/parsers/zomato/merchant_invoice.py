"""Parser for the Zomato merchant tax invoice ("Tax Invoice on behalf of" a restaurant).

PROVISIONAL: the layout comes from ``docs/parsers/zomato-layout.md`` and the synthetic fixtures,
not from real invoices (ruling R8). Every printed label lives in ``labels.py``.

The parser only ever reads the REDACTED document, the same one the pipeline stores as the
snapshot. Customer data therefore cannot reach the invoice even when a layout puts it near a
label the parser reads, and re-parsing a snapshot gives the same invoice by construction. A
document with no customer-block label cannot prove redaction worked; it is parsed (instruction
and contact lines are still dropped) but flagged ``missing_field``.

How a document is read:
1. Every line before the first table header is the *header*: order ID, date and merchant.
2. The table header (``Description Qty Rate Amount``) gives the column x-ranges. Later pages
   repeat it; lines above a repeated header (page titles) are skipped, and the header itself
   only refreshes the columns.
3. Table rows up to the first amount-only row are item rows. A text-only line continues the name
   above only when it clearly belongs to it (see ``_continues``); any other line it cannot read
   flags the invoice.
4. The remaining rows are the summary: charges, taxes and round off, up to ``Grand Total``.

Nothing is guessed. A missing or unreadable field adds ``missing_field`` (the value is ``None``
or the row is left out), an unmapped charge label is kept as ``other`` and adds
``unknown_charge_label``, and the sums are checked exactly by ``validate_arithmetic``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal

from app.parsers.base import Detection, UnsupportedDocKind
from app.parsers.document import ExtractedDocument, Line, Word
from app.parsers.fingerprint import layout_fingerprint, present_anchors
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
from app.parsers.money import MoneyParseError, parse_money
from app.parsers.redaction import RedactionLabels, has_block_start, redact_document
from app.parsers.timeutil import Precision, parse_ist_datetime
from app.parsers.validation import compute_confidence, validate_arithmetic
from app.parsers.zomato import labels

__all__ = ["KNOWN_FINGERPRINTS", "PARSER_VERSION", "ZomatoMerchantInvoiceParser"]

PARSER_VERSION = "zomato-merchant-1.0.0"

# Layouts accepted without review. SYNTHETIC / PROVISIONAL: these are only the fingerprints of
# the synthetic fixtures in tests/fixtures/synth (the one-page and the two-page A4 layout),
# because no real invoice exists yet (ruling R8). The first real layout will therefore land as
# new_fingerprint -> needs_review; add its fingerprint here deliberately once it is reviewed.
KNOWN_FINGERPRINTS: frozenset[str] = frozenset(
    {
        "74ca438405944ced290d1318900f6d4906dc43a76714ca9351a58820da9b77b9",  # synthetic, 1 page
        "aac5fac7d060297d4616ab949a97ac1bf4cbe47595029411b8e2b88c7c8cd905",  # synthetic, 2 pages
    }
)

# What may follow a header label. "Order ID: 7…", "GSTIN : 08…", "Order ID # 7…": the colon (or
# '#') is required, so an address such as "State Bank Colony" never reads as the label "State".
_AFTER_FIELD_LABEL = r"\s*[:#]\s*"
# The merchant name follows its phrase after whitespace: "Tax Invoice on behalf of Test Kitchen".
_AFTER_PHRASE_LABEL = r"(?:\s+|$)"
_ORDER_ID = re.compile(r"[A-Za-z0-9-]+")
_QUANTITY = re.compile(r"\d+(?:\.\d+)?")
# "Chicken Biryani (Half)": the bracketed tail of an item name is its variant.
_VARIANT = re.compile(r"(?P<name>.+?)\s*\((?P<variant>[^()]+)\)")
_BASIS_POINTS_PER_PERCENT = 100
# How far (in points) a continuation line may start from the description column's left edge.
_ALIGNMENT_TOLERANCE_PT = 2.0


class ZomatoMerchantInvoiceParser:
    platform = Platform.ZOMATO
    parser_version = PARSER_VERSION
    known_fingerprints = KNOWN_FINGERPRINTS

    def detect(self, doc: ExtractedDocument) -> Detection:
        """Score = fraction of the merchant-invoice anchors present (any case).

        The anchors are generic GST wording, so without a Zomato marker the score is 0: another
        platform's invoice is never claimed. A platform-fee invoice is recognised with full
        confidence, so that ``parse`` can refuse it explicitly.
        """
        if not present_anchors(doc, labels.ZOMATO_MARKERS):
            return Detection(score=0.0, doc_kind=DocKind.UNKNOWN)
        if _is_platform_fee_invoice(doc):
            return Detection(score=1.0, doc_kind=DocKind.PLATFORM_FEE_INVOICE)
        anchors = labels.MERCHANT_INVOICE_ANCHORS
        score = len(present_anchors(doc, anchors)) / len(anchors)
        return Detection(score=score, doc_kind=DocKind.MERCHANT_TAX_INVOICE)

    def parse(self, doc: ExtractedDocument) -> ParsedInvoice:
        redacted = redact_document(doc, labels.REDACTION_LABELS)
        if _is_platform_fee_invoice(redacted):
            # Task 10 (platform-fee invoices) is deferred to SP2.
            raise UnsupportedDocKind("Zomato platform-fee invoice")
        header, rows = _split_header_and_table(redacted)
        item_rows, summary_rows = _extract_item_rows(rows)
        items, items_readable = _extract_items(item_rows)
        charge_rows, total_row = _split_at_grand_total(summary_rows)
        charges, charges_readable = _extract_charges(charge_rows)
        order_id = _find_order_id(header)
        ordered = _find_ordered_at(header)
        merchant = _extract_merchant(header)
        grand_total = _find_grand_total(total_row)

        missing_field = (
            not has_block_start(redacted, labels.REDACTION_LABELS)  # redaction unverified
            or order_id is None
            or ordered is None
            or merchant is None
            or grand_total is None
            or not items
            or not (items_readable and charges_readable)
        )
        ordered_at, precision = ordered if ordered is not None else (None, None)
        reasons = _review_reasons(
            missing_field=missing_field,
            unknown_label=any(charge.kind is ChargeKind.OTHER for charge in charges),
            # Ruling R13: without a grand total there is nothing to check the sums against.
            arithmetic=[]
            if grand_total is None
            else validate_arithmetic(items, charges, grand_total),
        )
        return ParsedInvoice(
            platform=Platform.ZOMATO,
            doc_kind=DocKind.MERCHANT_TAX_INVOICE,
            external_order_id=order_id or "",
            ordered_at=ordered_at,
            ordered_at_precision=precision,
            merchant=merchant,
            items=items,
            charges=charges,
            grand_total=grand_total,
            layout_fingerprint=layout_fingerprint(redacted, labels.MERCHANT_INVOICE_ANCHORS),
            confidence=compute_confidence(reasons),
            review_reasons=reasons,
            parser_version=PARSER_VERSION,
        )

    def redaction_labels(self) -> RedactionLabels:
        return labels.REDACTION_LABELS


def _is_platform_fee_invoice(doc: ExtractedDocument) -> bool:
    anchors = labels.PLATFORM_FEE_ANCHORS
    has_platform_anchors = present_anchors(doc, anchors) == set(anchors)
    names_a_restaurant = bool(present_anchors(doc, (labels.MERCHANT_NAME_LABEL,)))
    return has_platform_anchors and not names_a_restaurant


def _review_reasons(
    *, missing_field: bool, unknown_label: bool, arithmetic: list[ReviewReason]
) -> list[ReviewReason]:
    reasons: list[ReviewReason] = []
    if missing_field:
        reasons.append(ReviewReason.MISSING_FIELD)
    if unknown_label:
        reasons.append(ReviewReason.UNKNOWN_CHARGE_LABEL)
    return reasons + arithmetic


# --- Header fields -----------------------------------------------------------------------------


def _value_after_label(
    header: Sequence[Line], label: str, separator: str = _AFTER_FIELD_LABEL
) -> str | None:
    """The rest of the first header line that starts with ``label`` + ``separator`` ("" if
    nothing follows). Case-insensitive, like redaction. ``None`` when no line matches."""
    pattern = re.compile(rf"{re.escape(label)}{separator}(?P<value>.*)", re.IGNORECASE)
    for line in header:
        match = pattern.match(line.text.strip())
        if match is not None:
            return match["value"].strip()
    return None


def _first_token(header: Sequence[Line], label: str) -> str | None:
    """The first word after ``label``: a GSTIN or FSSAI number never contains spaces, and
    anything after it on the line (e.g. "FSSAI: ...") is another field."""
    tokens = (_value_after_label(header, label) or "").split()
    return tokens[0] if tokens else None


def _find_order_id(header: Sequence[Line]) -> str | None:
    """The order ID: exactly one token of letters, digits or hyphens after "Order ID:".

    Anything else (nothing, or extra words such as "Paid Online") is not guessed at.
    No other line is searched for it.
    """
    value = _value_after_label(header, labels.ORDER_ID_LABEL)
    if value is None or _ORDER_ID.fullmatch(value) is None:
        return None
    return value


def _find_ordered_at(header: Sequence[Line]) -> tuple[datetime, Precision] | None:
    printed = _value_after_label(header, labels.INVOICE_DATE_LABEL)
    if not printed:
        return None
    try:
        return parse_ist_datetime(printed, formats=labels.DATETIME_FORMATS)
    except ValueError:
        return None


def _extract_merchant(header: Sequence[Line]) -> Merchant | None:
    """The restaurant from the header. Zomato's own GSTIN is printed below the table, so
    searching only the header cannot pick it up. Missing details are ``None``, not flagged."""
    name = _value_after_label(header, labels.MERCHANT_NAME_LABEL, _AFTER_PHRASE_LABEL)
    if not name:
        return None
    return Merchant(
        name_raw=name,
        gstin=_first_token(header, labels.MERCHANT_GSTIN_LABEL),
        fssai=_first_token(header, labels.MERCHANT_FSSAI_LABEL),
        city=_value_after_label(header, labels.MERCHANT_CITY_LABEL) or None,
        state=_value_after_label(header, labels.MERCHANT_STATE_LABEL) or None,
    )


# --- The table: columns and rows ---------------------------------------------------------------


@dataclass(frozen=True)
class _Columns:
    """The description column's left edge, and where the number columns start as x positions
    of a word's RIGHT edge.

    Numbers are right-aligned under their header, so a word belongs to the column whose band
    holds its right edge: up to ``qty_start`` it is description text, then Qty, Rate, Amount.
    """

    description_x0: float
    qty_start: float
    rate_start: float
    amount_start: float

    @classmethod
    def from_header(cls, line: Line) -> _Columns | None:
        """Columns from the header words, or ``None`` if ``line`` is not the table header."""
        if tuple(word.text for word in line.words) != labels.TABLE_HEADER:
            return None
        description, qty, rate, amount = line.words
        return cls(
            description_x0=description.x0,
            # A right-aligned quantity may be wider than the "Qty" header: allow it twice as wide.
            qty_start=qty.x0 - (qty.x1 - qty.x0),
            rate_start=_midpoint(qty.x1, rate.x0),
            amount_start=_midpoint(rate.x1, amount.x0),
        )

    def column_of(self, word: Word) -> int:
        """0 = description, 1 = Qty, 2 = Rate, 3 = Amount."""
        return sum(
            word.x1 > start for start in (self.qty_start, self.rate_start, self.amount_start)
        )

    def starts_description(self, word: Word) -> bool:
        return abs(word.x0 - self.description_x0) <= _ALIGNMENT_TOLERANCE_PT


def _midpoint(left: float, right: float) -> float:
    return (left + right) / 2


@dataclass(frozen=True)
class _Row:
    """One table line split into its columns (a number column is ``None`` when empty), plus
    where it sits: ``top`` of its first line and ``last_top`` of its last (joined) line."""

    description: str
    quantity: str | None
    rate: str | None
    amount: str | None
    page: int
    top: float
    last_top: float
    left_aligned: bool  # starts at the description column's left edge

    @classmethod
    def from_line(cls, line: Line, columns: _Columns, page: int) -> _Row:
        cells: list[list[str]] = [[], [], [], []]
        for word in line.words:
            cells[columns.column_of(word)].append(word.text)
        description, quantity, rate, amount = (" ".join(cell) or None for cell in cells)
        return cls(
            description=description or "",
            quantity=quantity,
            rate=rate,
            amount=amount,
            page=page,
            top=line.top,
            last_top=line.top,
            left_aligned=columns.starts_description(line.words[0]),
        )

    @property
    def is_priced(self) -> bool:
        return None not in (self.quantity, self.rate, self.amount)

    @property
    def is_quantity_only(self) -> bool:
        return self.quantity is not None and self.rate is None and self.amount is None

    @property
    def is_amount_only(self) -> bool:
        return self.quantity is None and self.rate is None and self.amount is not None

    @property
    def is_text_only(self) -> bool:
        return self.quantity is None and self.rate is None and self.amount is None

    @property
    def label(self) -> str:
        """The description normalised for label lookups: one space, case-folded."""
        return " ".join(self.description.split()).casefold()

    def joined(self, continuation: Sequence[_Row]) -> _Row:
        text = " ".join([self.description, *(row.description for row in continuation)])
        return replace(self, description=text, last_top=continuation[-1].last_top)


def _split_header_and_table(doc: ExtractedDocument) -> tuple[list[Line], list[_Row]]:
    """Lines before the first table header, and every table row after it (all pages).

    On a later page, lines above the repeated table header (page titles) are not table rows.
    """
    header: list[Line] = []
    rows: list[_Row] = []
    columns: _Columns | None = None
    for page in doc.pages:
        lines = list(page.lines)
        repeat_at = next((i for i, line in enumerate(lines) if _Columns.from_header(line)), None)
        if columns is not None and repeat_at is not None:
            lines = lines[repeat_at:]
        for line in lines:
            header_columns = _Columns.from_header(line)
            if header_columns is not None:
                columns = header_columns
            elif columns is None:
                header.append(line)
            else:
                rows.append(_Row.from_line(line, columns, page.number))
    return header, rows


def _extract_item_rows(rows: Sequence[_Row]) -> tuple[list[_Row], list[_Row]]:
    """Item rows (wrapped names joined) and the summary rows from the first amount-only row.

    A text-only line that is not a continuation is kept as its own row; it cannot be read as
    an item, so ``_extract_items`` flags it. Nothing is dropped or glued silently.
    """
    items: list[_Row] = []
    index = 0
    while index < len(rows):
        if rows[index].is_amount_only:
            return items, list(rows[index:])
        run = _continuation_candidates(rows, index)
        if not run:
            items.append(rows[index])
            index += 1
            continue
        after = index + len(run)
        following = rows[after] if after < len(rows) else None
        if items and _continues(items[-1], run, following):
            items[-1] = items[-1].joined(run)
        else:
            items.extend(run)
        index = after
    return items, []


def _continuation_candidates(rows: Sequence[_Row], start: int) -> list[_Row]:
    """The text-only, left-aligned rows from ``start`` that carry no label of their own."""
    run: list[_Row] = []
    for row in rows[start:]:
        if not (row.is_text_only and row.left_aligned) or _has_own_label(row):
            break
        run.append(row)
    return run


def _has_own_label(row: _Row) -> bool:
    """An add-on, combo component, charge, tax or total label: never part of an item name."""
    prefixes = (labels.ADDON_PREFIX, labels.COMBO_COMPONENT_PREFIX)
    return (
        any(row.label.startswith(prefix.casefold()) for prefix in prefixes)
        or row.label in labels.CHARGE_LABELS
        or row.label == labels.GRAND_TOTAL_LABEL.casefold()
        or labels.TAX_LABEL_PATTERN.match(row.description.strip()) is not None
    )


def _continues(previous: _Row, run: Sequence[_Row], following: _Row | None) -> bool:
    """Whether ``run`` wraps the name of ``previous``.

    All on one page, and the run sits strictly closer to the row above than to the row below
    (wrapped lines are set tighter than rows). A run at the end of a page, or with no row below,
    is ambiguous (a footer or note looks the same) and is not joined.
    """
    if following is None:
        return False
    if len({previous.page, following.page, *(row.page for row in run)}) != 1:
        return False
    gap_above = run[0].top - previous.last_top
    gap_below = following.top - run[-1].last_top
    return gap_above < gap_below


# --- Items -------------------------------------------------------------------------------------


def _extract_items(rows: Sequence[_Row]) -> tuple[list[ParsedItem], bool]:
    """Parsed item lines, and whether every row could be read."""
    items: list[ParsedItem] = []
    parent: int | None = None
    all_readable = True
    for row in rows:
        item = _classify_item_line(row, len(items) + 1, parent)
        if item is None:
            all_readable = False
            continue
        if item.line_kind is LineKind.ITEM:
            parent = item.line_no
        items.append(item)
    return items, all_readable


def _classify_item_line(row: _Row, line_no: int, parent: int | None) -> ParsedItem | None:
    """An item, add-on ("Add: ...") or combo component ("Includes: ..."); ``None`` if the row
    has the wrong shape for its kind, an unreadable number, or (add-on, component) no parent."""
    kind, name = _line_kind_and_name(row.description)
    if kind is LineKind.ITEM:
        return _priced_line(row, line_no, kind, None, name)
    if parent is None:
        return None
    if kind is LineKind.ADDON:
        return _priced_line(row, line_no, kind, parent, name)
    return _combo_component(row, line_no, parent, name)


def _line_kind_and_name(description: str) -> tuple[LineKind, str]:
    """The kind from a case-insensitive prefix ("Add:" = "ADD:"), and the name after it."""
    for prefix, kind in (
        (labels.ADDON_PREFIX, LineKind.ADDON),
        (labels.COMBO_COMPONENT_PREFIX, LineKind.COMBO_COMPONENT),
    ):
        if description.casefold().startswith(prefix.casefold()):
            return kind, description[len(prefix) :].strip()
    return LineKind.ITEM, description


def _priced_line(
    row: _Row, line_no: int, kind: LineKind, parent: int | None, printed_name: str
) -> ParsedItem | None:
    if not row.is_priced:
        return None
    quantity = _quantity(row.quantity)
    unit_price = _paise(row.rate)
    line_total = _paise(row.amount)
    if quantity is None or unit_price is None or line_total is None:
        return None
    name, variant = _split_variant(printed_name) if kind is LineKind.ITEM else (printed_name, None)
    return _item(line_no, kind, parent, name, variant, quantity, unit_price, line_total)


def _combo_component(row: _Row, line_no: int, parent: int, name: str) -> ParsedItem | None:
    """Combo components are informational: printed with a quantity, priced 0. Without a
    quantity the row does not match that convention and is not read."""
    quantity = _quantity(row.quantity) if row.is_quantity_only else None
    if quantity is None:
        return None
    return _item(line_no, LineKind.COMBO_COMPONENT, parent, name, None, quantity, 0, 0)


def _item(
    line_no: int,
    kind: LineKind,
    parent: int | None,
    name: str,
    variant: str | None,
    quantity: Decimal,
    unit_price: int,
    line_total: int,
) -> ParsedItem:
    return ParsedItem(
        line_no=line_no,
        line_kind=kind,
        parent_line_no=parent,
        raw_name=name,
        variant_raw=variant,
        is_veg=None,  # not printed on the merchant invoice
        quantity=quantity,
        quantity_unit=None,
        unit_price=unit_price,
        line_total=line_total,
    )


def _split_variant(printed_name: str) -> tuple[str, str | None]:
    match = _VARIANT.fullmatch(printed_name)
    if match is None:
        return printed_name, None
    return match["name"], match["variant"]


def _quantity(text: str | None) -> Decimal | None:
    """A plain positive number; anything else (including NaN or Infinity) is unreadable."""
    if text is None or _QUANTITY.fullmatch(text) is None:
        return None
    return Decimal(text)


def _paise(text: str | None) -> int | None:
    if text is None:
        return None
    try:
        return parse_money(text)
    except MoneyParseError:
        return None


# --- Summary: charges, taxes, grand total ------------------------------------------------------


def _split_at_grand_total(rows: Sequence[_Row]) -> tuple[list[_Row], _Row | None]:
    """Summary rows before "Grand Total", and the "Grand Total" row (rows after it are footer)."""
    grand_total_label = labels.GRAND_TOTAL_LABEL.casefold()
    for index, row in enumerate(rows):
        if row.label == grand_total_label:
            return list(rows[:index]), row
    return list(rows), None


def _find_grand_total(row: _Row | None) -> int | None:
    return None if row is None else _paise(row.amount)


def _extract_charges(rows: Sequence[_Row]) -> tuple[list[ParsedCharge], bool]:
    """Charges in printed order, and whether every row could be read."""
    charges: list[ParsedCharge] = []
    all_readable = True
    for row in rows:
        amount = _paise(row.amount) if row.is_amount_only else None
        if amount is None:
            all_readable = False
            continue
        charges.append(_extract_tax(row, amount) or _extract_fee(row, amount))
    return charges, all_readable


def _extract_tax(row: _Row, amount: int) -> ParsedCharge | None:
    """A food-tax row such as "CGST @ 2.5%"; ``None`` if the label is not exactly that.

    Merchant-invoice tax is on food (packaging included), so ``taxed_charge_kind`` is ``None``.
    A label with extra words (e.g. tax on a named fee) is not guessed: it falls through to the
    charge map and is flagged as unknown.
    """
    match = labels.TAX_LABEL_PATTERN.fullmatch(row.description.strip())
    if match is None:
        return None
    rate_bp = Decimal(match["rate"]) * _BASIS_POINTS_PER_PERCENT
    if rate_bp != rate_bp.to_integral_value():
        return None
    return ParsedCharge(
        kind=ChargeKind.TAX,
        label_raw=row.description,
        amount=amount,
        tax_component=TaxComponent(match["component"].lower()),
        tax_rate_bp=int(rate_bp),
        taxed_charge_kind=None,
        discount_funder=None,
    )


def _extract_fee(row: _Row, amount: int) -> ParsedCharge:
    """A fee, tip, discount or round-off, mapped only through ``labels.CHARGE_LABELS``.

    An unmapped label is kept as ``other``; the caller then adds ``unknown_charge_label``.
    """
    kind, funder = labels.CHARGE_LABELS.get(row.label, (ChargeKind.OTHER, None))
    return ParsedCharge(
        kind=kind,
        label_raw=row.description,
        amount=amount,
        tax_component=None,
        tax_rate_bp=None,
        taxed_charge_kind=None,
        discount_funder=funder,
    )
