"""Parser for the Zomato invoice PDF: the restaurant's tax invoice plus Zomato's fee invoice.

One real Zomato PDF holds two GST invoices for one order (layout in
``docs/parsers/zomato-layout.md``, from 5 real samples):

1. the merchant invoice Eternal (Zomato) issues "on behalf of" the restaurant: restaurant
   details, the item table, restaurant charges such as packaging, and ``Total Value``;
2. Eternal's own platform-fee invoice: the platform fee and similar fees, and ``Total``.

Both become ONE ``ParsedInvoice`` with ``doc_kind=COMBINED``; the grand total is what the user
paid, ``Total Value`` + platform ``Total``. A merchant-only document is parsed as
``MERCHANT_TAX_INVOICE``. A platform-only document is refused (``UnsupportedDocKind``): it has
no food items, so on its own it is not an order this product can show, and the user is asked for
the full invoice instead of being given an order with no food.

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

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.parsers.base import Detection, ParserResult, UnsupportedDocKind
from app.parsers.document import ExtractedDocument, Line
from app.parsers.fingerprint import layout_fingerprint, present_anchors
from app.parsers.gst import state_from_gstin
from app.parsers.labelled import labelled_value
from app.parsers.models import (
    ChargeKind,
    DiscountFunder,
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
    merchant_table_adds_up,
    platform_table_adds_up,
    round_off_limit,
)
from app.parsers.zomato.tables import (
    ItemRow,
    MerchantTable,
    PlatformTable,
    TaxedRow,
    read_merchant_table,
    read_platform_table,
)

__all__ = ["KNOWN_FINGERPRINTS", "PARSER_VERSION", "ROUND_OFF_LABEL", "ZomatoInvoiceParser"]

PARSER_VERSION = "zomato-invoice-2.6.0"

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
        # Synthetic fixtures: combined (2 pages) and merchant-only (1 page).
        "2f249c3951421064670be1db224d2280c83b5dc382b085c72d2b728bd3736552",
        "aea525f6704d1f73f5d98da3d6018931a6e6a8a340016c3761f494eeca270aeb",
        # Synthetic, with the wrapped header.
        "ee82a3e77a61be3734cbac1d4488b354bcaefc73851904a025f4c150b7861f35",
    }
)

# "Masala Dosa (Large)": the bracketed tail of an item name is its variant.
_VARIANT = re.compile(r"(?P<name>.+?)\s*\((?P<variant>[^()]+)\)")
# ``label_raw`` of the derived round-off charge; nothing like it is printed on the invoice.
ROUND_OFF_LABEL = "rounding (derived)"


class ZomatoInvoiceParser:
    platform = Platform.ZOMATO
    parser_version = PARSER_VERSION
    known_fingerprints = KNOWN_FINGERPRINTS

    def detect(self, doc: ExtractedDocument) -> Detection:
        """Score = fraction of the anchors of the detected kind that are present (any case).

        Without a Zomato marker the score is 0: the table wording is generic GST language, so
        another platform's invoice is never claimed.
        """
        if not present_anchors(doc, labels.ZOMATO_MARKERS):
            return Detection(score=0.0, doc_kind=DocKind.UNKNOWN)
        kind = _doc_kind(doc)
        anchors = _ANCHORS_BY_KIND[kind]
        return Detection(score=len(present_anchors(doc, anchors)) / len(anchors), doc_kind=kind)

    def parse(self, doc: ExtractedDocument) -> ParserResult:
        redacted = redact_document(doc, labels.REDACTION_LABELS)
        kind = _doc_kind(redacted)
        if kind is DocKind.PLATFORM_FEE_INVOICE:
            raise UnsupportedDocKind("Zomato platform-fee invoice without the merchant invoice")
        parts = _Parts.of(redacted, with_platform=kind is DocKind.COMBINED)
        reading = _read(parts)
        reasons = reading.reasons(
            redaction_verified=redaction_verified(redacted, labels.REDACTION_LABELS),
            header_fields_readable=not _unreadable_header_field(redacted),
        )
        invoice = ParsedInvoice(
            platform=Platform.ZOMATO,
            doc_kind=kind,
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


_ANCHORS_BY_KIND: dict[DocKind, tuple[str, ...]] = {
    DocKind.COMBINED: labels.LAYOUT_ANCHORS,
    DocKind.MERCHANT_TAX_INVOICE: labels.MERCHANT_ANCHORS,
    DocKind.PLATFORM_FEE_INVOICE: labels.PLATFORM_ANCHORS,
}


def _doc_kind(doc: ExtractedDocument) -> DocKind:
    """COMBINED with both table headers, PLATFORM_FEE_INVOICE with only the platform table,
    otherwise MERCHANT_TAX_INVOICE (a damaged merchant invoice is then flagged by ``parse``)."""
    has_platform = bool(present_anchors(doc, (labels.PLATFORM_TABLE_HEADER,)))
    has_merchant = bool(present_anchors(doc, labels.MERCHANT_ANCHORS))
    if has_platform and has_merchant:
        return DocKind.COMBINED
    if has_platform:
        return DocKind.PLATFORM_FEE_INVOICE
    return DocKind.MERCHANT_TAX_INVOICE


# --- Splitting the document into its two parts ------------------------------------------------


@dataclass(frozen=True)
class _Part:
    """One invoice inside the PDF: its table header, the lines under it on the same page, and
    every line from its header up to the next part (for the "settled" sentence)."""

    header: Line | None
    table_lines: tuple[Line, ...]
    lines: tuple[Line, ...]


@dataclass(frozen=True)
class _Parts:
    before_merchant_table: tuple[Line, ...]  # restaurant details and invoice date
    merchant: _Part
    platform: _Part | None  # None for a merchant-only document
    # A second merchant or platform table header (a repeated page, two invoices merged into
    # one PDF): only the first of each is read, so the lines of the others are never placed.
    extra_tables: bool

    @classmethod
    def of(cls, doc: ExtractedDocument, *, with_platform: bool) -> _Parts:
        located = [(page.number, line) for page in doc.pages for line in page.lines]
        merchant_headers = _header_indexes(located, labels.MERCHANT_TABLE_HEADERS)
        platform_headers = _header_indexes(located, (labels.PLATFORM_TABLE_HEADER,))
        merchant_at = next(iter(merchant_headers), None)
        platform_at = next(iter(platform_headers), None) if with_platform else None
        # The merchant part runs up to the platform table (printed after it in every sample).
        merchant_end = len(located) if platform_at is None else platform_at
        before = located[: merchant_end if merchant_at is None else merchant_at]
        return cls(
            before_merchant_table=tuple(line for _, line in before),
            merchant=_part(located, merchant_at, merchant_end),
            platform=None if not with_platform else _part(located, platform_at, len(located)),
            extra_tables=len(merchant_headers) > 1 or len(platform_headers) > 1,
        )


def _header_indexes(located: Sequence[tuple[int, Line]], headers: Sequence[str]) -> list[int]:
    return [i for i, (_, line) in enumerate(located) if line.text in headers]


def _part(located: Sequence[tuple[int, Line]], header_at: int | None, end: int) -> _Part:
    if header_at is None:
        return _Part(None, (), ())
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
    merchant_table = _merchant_table(parts.merchant)
    platform_table = None if parts.platform is None else _platform_table(parts.platform)
    settled = [_settled(part) for part in (parts.merchant, parts.platform) if part is not None]
    order_id = _only_value(s.order_id for s in settled if s is not None)
    ordered_at = _order_date(settled, parts.before_merchant_table)
    merchant = _merchant(parts.before_merchant_table)
    items = _items(merchant_table.items)
    grand_total = _grand_total(merchant_table, platform_table)
    tables_readable = (
        merchant_table.readable
        and (platform_table is None or platform_table.readable)
        and not parts.extra_tables
    )
    arithmetic_ok = (
        merchant_table_adds_up(merchant_table)
        and (platform_table is None or platform_table_adds_up(platform_table))
        and _settled_amounts_match(settled, merchant_table, platform_table)
    )
    charges = _charges(merchant_table, platform_table)
    if arithmetic_ok:
        # Only a table that checked out may explain a rounding residual; otherwise the
        # residual is left visible and the exact total check flags it.
        taxed_rows = (
            len(merchant_table.items)
            + len(merchant_table.charges)
            + (0 if platform_table is None else len(platform_table.rows))
        )
        charges += _round_off(items, charges, grand_total, taxed_rows)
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
            or merchant is None
            or not _ids_printed(parts.before_merchant_table)
            or grand_total is None
            or not items
            or not tables_readable
        ),
        arithmetic_ok=arithmetic_ok,
        tables_readable=tables_readable,
        suspect_wrapped_names=any(row.suspect_wrapped for row in merchant_table.items),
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


def _platform_table(part: _Part) -> PlatformTable:
    if part.header is None:
        return PlatformTable((), None, readable=False)
    return read_platform_table(part.header, part.table_lines)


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


def _settled_amounts_match(
    settled: Sequence[_Settled | None],
    merchant_table: MerchantTable,
    platform_table: PlatformTable | None,
) -> bool:
    """Each settled amount equals its part's printed total (when both could be read)."""
    totals = [
        merchant_table.merchant_total,
        None if platform_table is None else platform_table.total,
    ]
    return all(
        sentence is None
        or sentence.amount is None
        or total is None
        or sentence.amount == total.total
        for sentence, total in zip(settled, totals, strict=False)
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


def _grand_total(merchant_table: MerchantTable, platform_table: PlatformTable | None) -> int | None:
    """What the user paid: ``Total Value`` plus, in a combined document, the platform ``Total``."""
    parts = [merchant_table.merchant_total]
    if platform_table is not None:
        parts.append(platform_table.total)
    if any(total is None for total in parts):
        return None
    return sum(total.total for total in parts if total is not None)


# --- Items and charges -------------------------------------------------------------------------


def _items(rows: Sequence[ItemRow]) -> list[ParsedItem]:
    """One ITEM per row. ``line_total`` is the gross value (the discount becomes a charge) and
    ``unit_price`` is gross / quantity. When that does not divide exactly, the truncated price is
    kept and the exact line check of ``validate_arithmetic`` flags the invoice: never rounded
    silently."""
    items: list[ParsedItem] = []
    for line_no, row in enumerate(rows, start=1):
        quantity = row.quantity
        name, variant = _split_variant(row.label)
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


def _split_variant(printed_name: str) -> tuple[str, str | None]:
    match = _VARIANT.fullmatch(printed_name)
    if match is None:
        return printed_name, None
    return match["name"], match["variant"]


def _charges(
    merchant_table: MerchantTable, platform_table: PlatformTable | None
) -> list[ParsedCharge]:
    """Charges in a fixed order (ruling R17). Merchant part: restaurant charges, one aggregated
    discount, then taxes; platform part: fees, then taxes. Taxes are summed per column, rate and
    taxed charge (food tax has ``taxed_charge_kind=None``)."""
    merchant_fees = [(row, _charge_kind(row.label)) for row in merchant_table.charges]
    charges = [_fee(row, kind) for row, kind in merchant_fees]
    discount = sum(row.discount for row in (*merchant_table.items, *merchant_table.charges))
    if discount:
        charges.append(_discount(discount))
    food: list[tuple[TaxedRow, ChargeKind | None]] = [(row, None) for row in merchant_table.items]
    charges.extend(_taxes([*food, *merchant_fees]))
    if platform_table is not None:
        platform_fees = [(row, _charge_kind(row.label)) for row in platform_table.rows]
        charges.extend(_fee(row, kind) for row, kind in platform_fees)
        charges.extend(_taxes(platform_fees))
    return charges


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
    return [
        ParsedCharge(
            kind=ChargeKind.ROUND_OFF,
            label_raw=ROUND_OFF_LABEL,
            amount=residual,
            tax_component=None,
            tax_rate_bp=None,
            taxed_charge_kind=None,
            discount_funder=None,
        )
    ]


def _fee(row: TaxedRow, kind: ChargeKind) -> ParsedCharge:
    return ParsedCharge(
        kind=kind,
        label_raw=row.label,
        amount=row.gross,
        tax_component=None,
        tax_rate_bp=None,
        taxed_charge_kind=None,
        discount_funder=None,
    )


def _discount(total_discount: int) -> ParsedCharge:
    """The discount column summed over the merchant rows. The invoice does not say who funds
    it (restaurant or Zomato), so the funder is UNKNOWN."""
    return ParsedCharge(
        kind=ChargeKind.DISCOUNT,
        label_raw=labels.DISCOUNT_LABEL,
        amount=-total_discount,
        tax_component=None,
        tax_rate_bp=None,
        taxed_charge_kind=None,
        discount_funder=DiscountFunder.UNKNOWN,
    )


def _taxes(rows: Sequence[tuple[TaxedRow, ChargeKind | None]]) -> list[ParsedCharge]:
    """Printed tax amounts summed per (column, rate, taxed charge), in first-seen order."""
    sums: dict[tuple[str, TaxComponent, int | None, ChargeKind | None], int] = {}
    for row, taxed_kind in rows:
        for cell in row.taxes:
            key = (cell.label, cell.component, cell.rate_bp, taxed_kind)
            sums[key] = sums.get(key, 0) + cell.amount
    return [
        ParsedCharge(
            kind=ChargeKind.TAX,
            label_raw=label,
            amount=amount,
            tax_component=component,
            tax_rate_bp=rate_bp,
            taxed_charge_kind=taxed_kind,
            discount_funder=None,
        )
        for (label, component, rate_bp, taxed_kind), amount in sums.items()
    ]
