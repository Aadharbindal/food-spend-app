"""Synthetic Zomato invoice PDFs for tests. No real invoice data ever goes here.

``build_zomato_invoice`` mirrors the REAL layout described in ``docs/parsers/zomato-layout.md``
(page 1: the merchant invoice issued on the restaurant's behalf; page 2: the platform-fee
invoice; page 3, on some: the bill issued on the delivery partner's behalf; a file may hold any of
them), with made-up names, numbers and IDs. Column positions are chosen for the vendored font, not
copied: the parser reads columns from the header words, so only the structure matters.
The rounding follows the real invoices: each tax amount is rounded to the paisa, while row
totals and summary taxes are computed from the unrounded tax.
"""

import io
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path

from reportlab.lib.pagesizes import A4, LETTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from app.parsers.charges import ROUND_OFF_LABEL
from app.parsers.models import (
    ChargeKind,
    DiscountFunder,
    DocKind,
    LineKind,
    Merchant,
    ParsedCharge,
    ParsedItem,
    Platform,
    ReviewReason,
    TaxComponent,
)
from app.parsers.timeutil import IST, Precision
from app.parsers.zomato import labels
from app.tools.expected import ExpectedInvoice

# Fonts are vendored (see fonts/README.md) and loaded by repo-relative path, so fixtures render
# identically on every machine. DejaVu Sans draws Latin text and the rupee sign; Noto Sans
# Devanagari draws Hindi, because DejaVu has no Devanagari glyphs and Noto has no Latin ones.
_FONT_DIR = Path(__file__).parent.parent / "fonts"
_FONT_NAME = "DejaVuSans"
_DEVANAGARI_FONT_NAME = "NotoSansDevanagari"
_DEVANAGARI_RANGE = range(0x0900, 0x0980)
_PRODUCER = "synthetic-generator"
_MARGIN = 50  # build_simple_pdf only
_SIMPLE_LINE_HEIGHT = 16
_SIMPLE_FONT_SIZE = 10

pdfmetrics.registerFont(TTFont(_FONT_NAME, str(_FONT_DIR / "DejaVuSans.ttf")))
pdfmetrics.registerFont(
    TTFont(_DEVANAGARI_FONT_NAME, str(_FONT_DIR / "NotoSansDevanagari-Regular.ttf"))
)

# Fake personal data: every fixture carries these, so PII-absence tests can search for them.
# Shares no word with any fake restaurant name (that would stub the name, see HeaderField).
CUSTOMER_NAME = "Demo Person"
CUSTOMER_ADDRESS = "1 Test Lane"
CUSTOMER_INSTRUCTION = "Test instruction leave at door"  # users type landmarks into addresses
CUSTOMER_PHONE = "9000000000"
LEGAL_ENTITY_NAME = "Test Proprietor"  # the restaurant owner's personal name
DELIVERY_PARTNER_NAME = "Sample Rider"  # a person's name too; on delivery bills and summaries
FAKE_PII_MARKERS = (
    CUSTOMER_NAME,
    CUSTOMER_ADDRESS,
    CUSTOMER_INSTRUCTION,
    CUSTOMER_PHONE,
    LEGAL_ENTITY_NAME,
)

_PAISE_PER_RUPEE = 100
_BASIS_POINTS = 10_000
_TAX_COMPONENTS = (TaxComponent.CGST, TaxComponent.SGST)
_OPERATOR = "ETERNAL LIMITED (FORMERLY KNOWN AS ZOMATO LIMITED)"


def new_canvas(buffer: io.BytesIO, pagesize: tuple[float, float]) -> Canvas:
    """A canvas whose output bytes depend only on what is drawn.

    ``invariant`` fixes the creation date and document ID; compression is off so the bytes do
    not depend on the zlib build of the machine.
    """
    canvas = Canvas(buffer, pagesize=pagesize, invariant=1, pageCompression=0)
    canvas.setProducer(_PRODUCER)
    return canvas


def build_simple_pdf(lines: list[str], producer: str = _PRODUCER) -> bytes:
    """One A4 page with each string drawn on its own row, top to bottom."""
    buffer = io.BytesIO()
    canvas = new_canvas(buffer, A4)
    canvas.setProducer(producer)
    canvas.setFont(_FONT_NAME, _SIMPLE_FONT_SIZE)
    _, page_height = A4
    for row, text in enumerate(lines):
        canvas.drawString(_MARGIN, page_height - _MARGIN - row * _SIMPLE_LINE_HEIGHT, text)
    canvas.save()
    return buffer.getvalue()


# --- The invoice description (what a human would write down for one order) -----------------


@dataclass(frozen=True)
class SynthItem:
    """One item row. ``printed_lines`` is the name as wrapped on the invoice; joined with
    spaces it must read ``raw_name`` plus `` (variant)`` when there is a variant."""

    raw_name: str
    quantity: int
    gross: int  # paise, quantity x unit price
    discount: int = 0
    variant: str | None = None
    printed_lines: tuple[str, ...] = ()  # default: the whole name on one line

    def lines(self) -> tuple[str, ...]:
        printed = f"{self.raw_name} ({self.variant})" if self.variant else self.raw_name
        return self.printed_lines or (printed,)


@dataclass(frozen=True)
class SynthCharge:
    """A restaurant charge row between "Item(s) Total" and "Total Value" (taxed like food)."""

    printed_lines: tuple[str, ...]
    gross: int
    kind: ChargeKind
    discount: int = 0

    @property
    def label(self) -> str:
        return " ".join(self.printed_lines)


@dataclass(frozen=True)
class SynthFee:
    """A row of the platform-fee table."""

    label: str
    taxable: int
    kind: ChargeKind


PACKAGING = SynthCharge(
    ("Restaurant Packaging Charge", "(This is decided & charged by", "the restaurant)"),
    3000,
    ChargeKind.PACKAGING,
)
# The same charge without its note (1 of 73 invoices in the second real batch).
PLAIN_PACKAGING = SynthCharge(("Restaurant Packaging Charge",), 3000, ChargeKind.PACKAGING)
PLATFORM_FEE = SynthFee("Platform fee", 1200, ChargeKind.PLATFORM)


@dataclass(frozen=True)
class SynthMerchant:
    name: str = "Test Kitchen"
    address: str = "10 Sample Road, Test Nagar, Jaipur"
    gstin: str | None = "08ABCDE1234F1Z5"  # None prints "UNREGISTERED"
    fssai: str = "12345678901234"
    # Where the address ends; stated here so the golden never calls the parser's rule.
    city: str | None = "Jaipur"
    # The state the parser must derive from the GSTIN's state code (08 = Rajasthan); None when
    # the restaurant is unregistered. Stated here so the golden never calls the parser's table.
    state: str | None = "Rajasthan"


@dataclass(frozen=True)
class SynthInvoice:
    """Everything needed to print one invoice and to derive its golden ``expected.json``."""

    order_id: str  # "" prints the settled sentences without an order ID (damaged)
    ordered_on: datetime  # midnight IST; printed as DD/MM/YYYY and YYYY-MM-DD
    items: tuple[SynthItem, ...]
    charges: tuple[SynthCharge, ...] = ()
    fees: tuple[SynthFee, ...] = (PLATFORM_FEE,)
    merchant: SynthMerchant = field(default_factory=SynthMerchant)
    with_merchant_page: bool = True  # False: a file with only the order's fee bills
    with_platform_page: bool = True
    # The taxable fee on the delivery partner's bill; None: the file has no such page.
    delivery_fee: int | None = None
    food_rate_bp: int = 250  # per component, merchant table
    fee_rate_bp: int = 900  # per component, platform table (the rate is not printed there)
    # Paise added to the first item's printed Total (and so to every total above it), to build
    # an invoice whose row Total is off by more than rounding can explain.
    first_row_total_skew: int = 0
    # Real platform pages print "Amount of 14.16 settled ..." with the ₹ glyph extracted as a
    # line of its own just below (4/5 samples, the default); True prints "₹14.16" inline (1/5).
    rupee_inline: bool = False
    # The newer platform page (63 of 73 invoices in the second real batch): the settled sentence
    # brackets the order ID and date and has no full stop, and the fee's Total is printed
    # unrounded, with three decimals ("17.582").
    bracketed_platform_ref: bool = False
    # The merchant table header with its tax columns wrapped over three lines (4 of 73).
    wrapped_merchant_header: bool = False
    review_reasons: tuple[ReviewReason, ...] = ()  # intrinsic to the document, see expected


# --- Arithmetic, derived from the description only -----------------------------------------


def round_paise(value: Decimal) -> int:
    """To the paisa, half to even (0.125 -> 0.12, as on real invoices)."""
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_EVEN))


@dataclass(frozen=True)
class _PrintedRow:
    """One taxed row with every number as it is printed."""

    gross: int
    discount: int
    net: int
    exact_tax: Decimal  # per component, unrounded
    tax: int  # per component, rounded
    total: int


def _printed_row(gross: int, discount: int, rate_bp: int, skew: int = 0) -> _PrintedRow:
    net = gross - discount
    exact = Decimal(net * rate_bp) / _BASIS_POINTS
    total = round_paise(net + exact * len(_TAX_COMPONENTS)) + skew
    return _PrintedRow(gross, discount, net, exact, round_paise(exact), total)


def _item_rows(spec: SynthInvoice) -> list[_PrintedRow]:
    return [
        _printed_row(
            item.gross,
            item.discount,
            spec.food_rate_bp,
            spec.first_row_total_skew if index == 0 else 0,
        )
        for index, item in enumerate(spec.items)
    ]


def _charge_rows(spec: SynthInvoice) -> list[_PrintedRow]:
    return [_printed_row(c.gross, c.discount, spec.food_rate_bp) for c in spec.charges]


def _fee_rows(spec: SynthInvoice) -> list[_PrintedRow]:
    return [_printed_row(fee.taxable, 0, spec.fee_rate_bp) for fee in spec.fees]


def _delivery_rows(spec: SynthInvoice) -> list[_PrintedRow]:
    fee = spec.delivery_fee
    return [] if fee is None else [_printed_row(fee, 0, spec.fee_rate_bp)]


@dataclass(frozen=True)
class _PrintedTotals:
    gross: int
    discount: int
    net: int
    tax: int  # per component, rounded from the unrounded sum
    total: int


def _totals(rows: list[_PrintedRow]) -> _PrintedTotals:
    return _PrintedTotals(
        gross=sum(row.gross for row in rows),
        discount=sum(row.discount for row in rows),
        net=sum(row.net for row in rows),
        tax=round_paise(sum((row.exact_tax for row in rows), Decimal(0))),
        total=sum(row.total for row in rows),
    )


def merchant_total(spec: SynthInvoice) -> int:
    return _totals([*_item_rows(spec), *_charge_rows(spec)]).total


def platform_total(spec: SynthInvoice) -> int:
    return _totals(_fee_rows(spec)).total


def grand_total(spec: SynthInvoice) -> int:
    food = merchant_total(spec) if spec.with_merchant_page else 0
    platform = platform_total(spec) if spec.with_platform_page else 0
    return food + platform + _totals(_delivery_rows(spec)).total


def doc_kind(spec: SynthInvoice) -> DocKind:
    if not spec.with_merchant_page:
        return DocKind.FEE_INVOICE
    has_fees = spec.with_platform_page or spec.delivery_fee is not None
    return DocKind.COMBINED if has_fees else DocKind.MERCHANT_TAX_INVOICE


# --- Golden expected.json, written from the description and never from parser output -------


def expected_invoice(spec: SynthInvoice) -> ExpectedInvoice:
    """What a correct parse of ``build_zomato_invoice(spec)`` looks like (ruling R17).

    Items keep their gross value (unit price = gross / quantity); the discount column becomes one
    negative DISCOUNT charge with an unknown funder; restaurant charges follow; taxes are summed
    per column, rate and taxed charge (food tax has ``taxed_charge_kind=None``); then the platform
    fees and their taxes (no printed rate). ``review_reasons`` never lists ``new_fingerprint``.
    """
    return ExpectedInvoice(
        platform=Platform.ZOMATO,
        doc_kind=doc_kind(spec),
        external_order_id=spec.order_id,
        ordered_at=spec.ordered_on,
        ordered_at_precision=Precision.DATE,
        merchant=Merchant(
            name_raw=spec.merchant.name,
            gstin=spec.merchant.gstin,
            fssai=spec.merchant.fssai,
            city=spec.merchant.city,
            state=spec.merchant.state,
        )
        if spec.with_merchant_page
        else None,
        items=expected_items(spec.items) if spec.with_merchant_page else [],
        charges=[*_expected_charges(spec), *_expected_round_off(spec)],
        grand_total=grand_total(spec),
        review_reasons=list(spec.review_reasons),
    )


def expected_items(items: tuple[SynthItem, ...]) -> list[ParsedItem]:
    return [
        ParsedItem(
            line_no=line_no,
            line_kind=LineKind.ITEM,
            parent_line_no=None,
            raw_name=item.raw_name,
            variant_raw=item.variant,
            is_veg=None,
            quantity=Decimal(item.quantity),
            quantity_unit=None,
            unit_price=item.gross // item.quantity,
            line_total=item.gross,
        )
        for line_no, item in enumerate(items, start=1)
    ]


def _expected_round_off(spec: SynthInvoice) -> list[ParsedCharge]:
    """The derived round-off row: grand total minus items and charges, when non-zero. A spec
    expected to fail arithmetic gets none (the parser leaves the residual visible)."""
    charges = _expected_charges(spec)
    residual = (
        grand_total(spec)
        - sum(item.gross for item in spec.items if spec.with_merchant_page)
        - sum(charge.amount for charge in charges)
    )
    if residual == 0 or ReviewReason.ARITHMETIC_MISMATCH in spec.review_reasons:
        return []
    return [expected_charge(ChargeKind.ROUND_OFF, ROUND_OFF_LABEL, residual)]


def expected_charge(kind: ChargeKind, label: str, amount: int, **extra: object) -> ParsedCharge:
    fields: dict[str, object] = {
        "tax_component": None,
        "tax_rate_bp": None,
        "taxed_charge_kind": None,
        "discount_funder": None,
    }
    return ParsedCharge.model_validate(
        {"kind": kind, "label_raw": label, "amount": amount, **fields, **extra}
    )


def _expected_taxes(
    groups: list[tuple[ChargeKind | None, list[_PrintedRow]]],
    tax_labels: tuple[str, str],
    rate_bp: int | None,
) -> list[ParsedCharge]:
    taxes: list[ParsedCharge] = []
    for taxed_kind, rows in groups:
        if not rows:
            continue
        for component, label in zip(_TAX_COMPONENTS, tax_labels, strict=True):
            taxes.append(
                expected_charge(
                    ChargeKind.TAX,
                    label,
                    sum(row.tax for row in rows),
                    tax_component=component,
                    tax_rate_bp=rate_bp,
                    taxed_charge_kind=taxed_kind,
                )
            )
    return taxes


def _by_kind(
    kinds: list[ChargeKind], rows: list[_PrintedRow]
) -> list[tuple[ChargeKind, list[_PrintedRow]]]:
    """Rows grouped by charge kind, in first-seen order."""
    grouped: dict[ChargeKind, list[_PrintedRow]] = {}
    for kind, row in zip(kinds, rows, strict=True):
        grouped.setdefault(kind, []).append(row)
    return list(grouped.items())


def _expected_charges(spec: SynthInvoice) -> list[ParsedCharge]:
    charges = _expected_merchant_charges(spec) if spec.with_merchant_page else []
    if spec.with_platform_page:
        charges += [expected_charge(fee.kind, fee.label, fee.taxable) for fee in spec.fees]
        fee_groups = _by_kind([fee.kind for fee in spec.fees], _fee_rows(spec))
        charges += _expected_taxes(list(fee_groups), labels.PLATFORM_TAX_LABELS, None)
    if spec.delivery_fee is not None:
        charges.append(expected_charge(ChargeKind.DELIVERY, _DELIVERY_FEE_LABEL, spec.delivery_fee))
        charges += _expected_taxes(
            [(ChargeKind.DELIVERY, _delivery_rows(spec))],
            labels.MERCHANT_TAX_LABELS,
            spec.fee_rate_bp,
        )
    return charges


def _expected_merchant_charges(spec: SynthInvoice) -> list[ParsedCharge]:
    item_rows, charge_rows = _item_rows(spec), _charge_rows(spec)
    charges = [expected_charge(c.kind, c.label, c.gross) for c in spec.charges]
    discount = sum(row.discount for row in (*item_rows, *charge_rows))
    if discount:
        charges.append(
            expected_charge(
                ChargeKind.DISCOUNT,
                labels.DISCOUNT_LABEL,
                -discount,
                discount_funder=DiscountFunder.UNKNOWN,
            )
        )
    food: list[tuple[ChargeKind | None, list[_PrintedRow]]] = [(None, item_rows)]
    charge_groups = _by_kind([c.kind for c in spec.charges], charge_rows)
    charges += _expected_taxes(
        [*food, *charge_groups], labels.MERCHANT_TAX_LABELS, spec.food_rate_bp
    )
    return charges


# --- Printing -------------------------------------------------------------------------------

# Merchant page (page 1): 7 pt text, rows 10.5 pt apart, wrapped lines 8.3 pt apart (as real).
_M_FONT = 7
_M_TEXT_X = 48
_M_FIELD_X = 43
_M_FIELD_TOPS = (105, 121.5, 129.8, 138, 146.3, 154.5, 162.8, 171)
_M_ROW_PITCH = 10.5
_M_WRAP_PITCH = 8.3
_M_HEADER_WRAP = 4.2  # keeps the wrapped header clear of the rows 10.5 pt below it
# Column title -> x0 (each title is drawn as one string, so its space splits the words);
# numbers are right-aligned to the right edge of their column title.
_M_HEADER = (
    ("Particulars", 81),
    ("Gross value", 175),
    ("Discount", 232),
    ("Net value", 280),
    ("CGST (Rate)", 325),
    ("CGST (INR)", 375),
    ("SGST (Rate)", 421),
    ("SGST (INR)", 471),
    ("Total", 540),
)
_M_GROSS, _M_DISCOUNT, _M_NET = 216, 263, 314
_M_CGST_RATE, _M_CGST, _M_SGST_RATE, _M_SGST, _M_TOTAL = 368, 414, 464, 509, 560
_DELIVERY_FEE_LABEL = "Fee for delivery services"
# Platform page (page 2): 9 pt text.
_P_FONT = 9
_P_X = 48
_P_RIGHT_X = 358
_P_HEADER = (
    ("Sr.No", 68),
    ("Particulars", 144),
    ("Taxable Amount", 262),
    ("CGST", 392),
    ("SGST", 458),
    ("Total", 522),
)
_P_SERIAL_X, _P_LABEL_X = 78, 116
_P_TAXABLE, _P_CGST, _P_SGST, _P_TOTAL = 320, 416, 482, 544
_P_ROW_PITCH = 20.3


def format_amount(paise: int) -> str:
    """``15120`` -> ``151.20`` (no currency sign or grouping, as in the tables)."""
    rupees, fraction = divmod(paise, _PAISE_PER_RUPEE)
    return f"{rupees}.{fraction:02d}"


def _item_gross(paise: int) -> str:
    """An item's gross value is printed without decimals when it is whole rupees ("189")."""
    rupees, fraction = divmod(paise, _PAISE_PER_RUPEE)
    return str(rupees) if fraction == 0 else format_amount(paise)


def _rate(rate_bp: int) -> str:
    return f"{Decimal(rate_bp) / 100:.2f}%"


class PageDrawing:
    """Draws on one page with y measured from the TOP, like the extracted ``top`` values."""

    def __init__(self, canvas: Canvas, font_size: float, height: float = LETTER[1]) -> None:
        self._canvas = canvas
        self._size = font_size
        self._height = height

    def text(self, x: float, top: float, text: str) -> None:
        y = self._height - top - self._size
        for font, run in _script_runs(text):
            self._canvas.setFont(font, self._size)
            self._canvas.drawString(x, y, run)
            x += pdfmetrics.stringWidth(run, font, self._size)

    def width(self, text: str) -> float:
        return pdfmetrics.stringWidth(text, _FONT_NAME, self._size)

    def right(self, x_right: float, top: float, text: str) -> None:
        self._canvas.setFont(_FONT_NAME, self._size)
        self._canvas.drawRightString(x_right, self._height - top - self._size, text)

    def words(self, top: float, placed: tuple[tuple[str, float], ...]) -> None:
        for word, x in placed:
            self.text(x, top, word)


def _script_runs(text: str) -> list[tuple[str, str]]:
    """Split ``text`` into (font name, run) pieces: Devanagari runs use the Noto font."""
    runs: list[tuple[str, str]] = []
    for char in text:
        font = _DEVANAGARI_FONT_NAME if ord(char) in _DEVANAGARI_RANGE else _FONT_NAME
        if runs and runs[-1][0] == font:
            runs[-1] = (font, runs[-1][1] + char)
        else:
            runs.append((font, char))
    return runs


def _dmy(spec: SynthInvoice) -> str:
    return spec.ordered_on.strftime("%d/%m/%Y")


def _ymd(spec: SynthInvoice) -> str:
    return spec.ordered_on.strftime("%Y-%m-%d")


def _order_ref(spec: SynthInvoice, label: str) -> str:
    """ "against Order ID 8000000001 dated 2026-12-05." (the ID is left out when empty)."""
    order = f"{label} {spec.order_id}" if spec.order_id else label
    return f"against {order} dated {_ymd(spec)}."


def _platform_order_ref(spec: SynthInvoice) -> str:
    if spec.bracketed_platform_ref:
        return f"against Order id ({spec.order_id}) dated ({_ymd(spec)})"
    return _order_ref(spec, "Order id")


def _draw_merchant_page(page: PageDrawing, spec: SynthInvoice) -> None:
    merchant = spec.merchant
    page.text(282, 56, "Tax Invoice")
    page.text(248, 75.5, "ORIGINAL FOR RECIPIENT")
    fields = [
        "Tax Invoice on behalf of -",
        f"Legal Entity Name: {LEGAL_ENTITY_NAME}",
        f"Restaurant Name: {merchant.name}",
        f"Restaurant Address: {merchant.address}",
        f"Restaurant GSTIN: {merchant.gstin or labels.UNREGISTERED_GSTIN}",
        f"Restaurant FSSAI: {merchant.fssai}",
        "Invoice No.: 26SYNTH0000001",
        f"Invoice Date: {_dmy(spec)}",
    ]
    for top, text in zip(_M_FIELD_TOPS, fields, strict=True):
        page.text(_M_FIELD_X, top, text)
    _draw_customer(page, 187.5)
    page.text(_M_FIELD_X, 228.9, "HSN Code: 996331")
    page.text(_M_FIELD_X, 237.2, "Service Description: Restaurant Service")
    _draw_merchant_header(page, 258.9, wrapped=spec.wrapped_merchant_header)
    top = _draw_merchant_rows(page, spec, 269.4)
    paid = format_amount(merchant_total(spec))
    sentences = [
        f"Amount (in words): {amount_in_words(merchant_total(spec))}",
        f"Amount of INR {paid} settled digitally {_order_ref(spec, 'Order ID')}",
        "Supply attracts reverse charge : No",
        *_SECTION_9_5_NOTE,
        # Not a line of the real layout: the footer allow-list drops it unread.
        "Synthetic invoice for tests; every name and number on it is made up.",
    ]
    for index, text in enumerate(sentences):
        page.text(_M_FIELD_X, top + 7.5 + 16.5 * index, text)
    page.text(45, 695.3, f"For {_OPERATOR}")
    for index, text in enumerate(_OPERATOR_IDS):
        page.text(45, 711.8 + 8.3 * index, text)
    page.text(423, 751.5, "Authorised Signatory")
    for index, text in enumerate(_LEGAL_NOTES):
        page.text(45, 760 + 8.3 * index, text)


def _draw_customer(page: PageDrawing, top: float) -> None:
    """The customer block, with a wrapped address line (free text typed by the user)."""
    lines = (
        f"Customer Name: {CUSTOMER_NAME}",
        f"Delivery Address: {CUSTOMER_ADDRESS}, Sample Nagar,",
        f"{CUSTOMER_INSTRUCTION}, {CUSTOMER_PHONE}, 302000",
        "State name and Place of Supply: Rajasthan (8)",
    )
    for index, text in enumerate(lines):
        page.text(_M_FIELD_X, top + index * _M_WRAP_PITCH, text)


def _draw_delivery_page(page: PageDrawing, spec: SynthInvoice) -> None:
    """The delivery partner's bill: the merchant page's table with one fee in it."""
    page.text(282, 56, "Tax Invoice")
    page.text(248, 75.5, "ORIGINAL FOR RECIPIENT")
    page.text(_M_FIELD_X, 108, "Tax Invoice on behalf of -")
    page.text(_M_FIELD_X, 129, f"Delivery Partner / Vendor Name: {DELIVERY_PARTNER_NAME}")
    page.text(_M_FIELD_X, 139, "Delivery Partner / Vendor State: Rajasthan")
    page.text(_M_FIELD_X, 150, "Invoice No. : 26SYNTH800000001")
    page.text(_M_FIELD_X, 160, f"Invoice Date : {_dmy(spec)}")
    _draw_customer(page, 181)
    page.text(_M_FIELD_X, 223, "HSN Code : 996813")
    page.text(_M_FIELD_X, 234, "Service Description : Local delivery service")
    _draw_merchant_header(page, 265, wrapped=True)
    rows = _delivery_rows(spec)
    totals = _totals(rows)
    top = _draw_taxed_row(
        page,
        283,
        [_DELIVERY_FEE_LABEL],
        rows[0],
        format_amount(rows[0].gross),
        _rate(spec.fee_rate_bp),
    )
    _draw_summary_row(page, top, labels.MERCHANT_TOTAL_LABEL, totals)
    paid = format_amount(totals.total)
    page.text(_M_FIELD_X, 318, f"Amount (in words): {amount_in_words(totals.total)}")
    page.text(
        _M_FIELD_X,
        339,
        f"Amount of INR {paid} settled through digital mode/payment received "
        f"against Order Id: {spec.order_id} dated {_dmy(spec)}.",
    )
    page.text(_M_FIELD_X, 360, "Supply attracts reverse charge : No")
    page.text(45, 714, f"For {_OPERATOR}")
    for index, text in enumerate(_OPERATOR_IDS):
        page.text(45, 735 + 10 * index, text)
    page.text(423, 771, "Authorised Signatory")


# Fixed footer text in the shape of the real layout (operator identifiers are fake values).
_SECTION_9_5_NOTE = (
    "This invoice covers only those items for which Eternal issues the tax invoice on behalf of "
    "the restaurant partner under Section 9(5) of the CGST Act, 2017. For",
    "all other items, the invoice shall be issued by the restaurant partner directly.",
)
_OPERATOR_IDS = (
    "Eternal PAN: AAAAA0000A",
    "Eternal CIN: U00000AA0000AAA000000",
    "Eternal GST : 08AAAAA0000A1Z0",
    "Eternal FSSAI : 00000000000000",
)
_LEGAL_NOTES = (
    "For food safety complaints and grievances, click here to access the food safety connect "
    "app of FSSAI - IoS: Food Safety Connect App , Android:",
    "Food Safety Connect App",
    "Please refer to https://www.zomato.com/conditions for current version of full terms and "
    "conditions which are incorporated in this invoice by reference.",
)
_ONES = [
    "Zero",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
]
_TENS = ["_", "_", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]
# Indian grouping, largest first: (size, name).
_SCALES = ((10_000_000, "Crore"), (100_000, "Lakh"), (1000, "Thousand"), (100, "Hundred"))


def _number_in_words(number: int) -> str:
    """ "One Lakh Twenty Three Thousand Four Hundred Fifty Six" (Indian grouping)."""
    for size, name in _SCALES:
        if number >= size:
            head, rest = divmod(number, size)
            tail = f" {_number_in_words(rest)}" if rest else ""
            return f"{_number_in_words(head)} {name}{tail}"
    if number < len(_ONES):
        return _ONES[number]
    tens, ones = divmod(number, 10)
    return _TENS[tens] + (f" {_ONES[ones]}" if ones else "")


def amount_in_words(paise: int) -> str:
    """ "One Hundred Fifty One Rupees And Twenty Paisa Only", as printed under the table."""
    rupees, fraction = divmod(paise, _PAISE_PER_RUPEE)
    paisa = f" And {_number_in_words(fraction)} Paisa" if fraction else ""
    return f"{_number_in_words(rupees)} Rupees{paisa} Only"


def _draw_merchant_header(page: PageDrawing, top: float, *, wrapped: bool) -> None:
    """The column titles, on one line or with "CGST (Rate)" and the like split over the lines
    above ("CGST") and below ("(Rate)") the others, as real: 5.25 pt apart."""
    if not wrapped:
        page.words(top, _M_HEADER)
        return
    for title, x in _M_HEADER:
        tax, _, unit = title.partition(" (")
        if unit:
            page.text(x, top - _M_HEADER_WRAP, tax)
            page.text(x, top + _M_HEADER_WRAP, f"({unit}")
        else:
            page.text(x, top, title)


def _draw_merchant_rows(page: PageDrawing, spec: SynthInvoice, top: float) -> float:
    """Item rows, Item(s) Total, charge rows and Total Value; returns the top after them."""
    item_rows, charge_rows = _item_rows(spec), _charge_rows(spec)
    rate = _rate(spec.food_rate_bp)
    for item, row in zip(spec.items, item_rows, strict=True):
        lines = list(item.lines())
        lines[0] = f"{item.quantity} x {lines[0]}"
        top = _draw_taxed_row(page, top, lines, row, _item_gross(row.gross), rate)
    _draw_summary_row(page, top, labels.ITEMS_TOTAL_LABEL, _totals(item_rows))
    top += _M_ROW_PITCH
    for charge, row in zip(spec.charges, charge_rows, strict=True):
        top = _draw_taxed_row(
            page, top, list(charge.printed_lines), row, format_amount(row.gross), rate
        )
    every = _totals([*item_rows, *charge_rows])
    page.text(_M_TEXT_X, top, labels.MERCHANT_TOTAL_LABEL)
    _draw_numbers(
        page,
        top,
        [
            (_M_NET, format_amount(every.net)),
            (_M_CGST, format_amount(every.tax)),
            (_M_SGST, format_amount(every.tax)),
            (_M_TOTAL, format_amount(every.total)),
        ],
    )
    return top + _M_ROW_PITCH


def _draw_summary_row(page: PageDrawing, top: float, label: str, totals: _PrintedTotals) -> None:
    """A totals row with all six amounts."""
    page.text(_M_TEXT_X, top, label)
    _draw_numbers(
        page,
        top,
        [
            (_M_GROSS, format_amount(totals.gross)),
            (_M_DISCOUNT, format_amount(totals.discount)),
            (_M_NET, format_amount(totals.net)),
            (_M_CGST, format_amount(totals.tax)),
            (_M_SGST, format_amount(totals.tax)),
            (_M_TOTAL, format_amount(totals.total)),
        ],
    )


def _draw_taxed_row(
    page: PageDrawing,
    top: float,
    lines: list[str],
    row: _PrintedRow,
    gross: str,
    rate: str,
) -> float:
    """Text lines 8.3 pt apart with the numbers level with their vertical middle (so: on the
    line itself for 1 line, between the lines for 2, on the middle line for 3, as real)."""
    for index, text in enumerate(lines):
        page.text(_M_TEXT_X, top + index * _M_WRAP_PITCH, text)
    middle = top + (len(lines) - 1) * _M_WRAP_PITCH / 2
    _draw_numbers(
        page,
        middle,
        [
            (_M_GROSS, gross),
            (_M_DISCOUNT, format_amount(row.discount)),
            (_M_NET, format_amount(row.net)),
            (_M_CGST_RATE, rate),
            (_M_CGST, format_amount(row.tax)),
            (_M_SGST_RATE, rate),
            (_M_SGST, format_amount(row.tax)),
            (_M_TOTAL, format_amount(row.total)),
        ],
    )
    return top + (len(lines) - 1) * _M_WRAP_PITCH + _M_ROW_PITCH


def _draw_numbers(page: PageDrawing, top: float, cells: list[tuple[float, str]]) -> None:
    for x_right, text in cells:
        page.right(x_right, top, text)


def _draw_platform_page(page: PageDrawing, spec: SynthInvoice) -> None:
    page.text(238, 60.9, "ORIGINAL FOR RECIPIENT")
    page.text(_P_X, 104.9, "Tax Invoice")
    page.text(56, 137, _OPERATOR)
    page.text(_P_X, 158.7, "Address: 1 Operator Street, Sample City, 100001")
    page.text(_P_RIGHT_X, 158.7, "PAN: AAAAA0000A")
    page.text(_P_X, 190.2, "State: Rajasthan")
    page.text(_P_RIGHT_X, 190.2, "GSTIN: 08AAAAA0000A1Z0")
    page.text(_P_X, 200.7, "Email ID: help@example.com")
    page.text(_P_RIGHT_X, 200.7, f"Invoice Date: {_ymd(spec)}")
    page.text(_P_X, 211.2, "Invoice No: ZSYNTH000000001")
    page.text(56, 242.7, "Customer Details")
    page.text(_P_X, 264.5, f"Name: {CUSTOMER_NAME}")
    page.text(_P_RIGHT_X, 264.5, "GSTIN: UNREGISTERED")
    page.text(_P_X, 275, f"Delivery Address: {CUSTOMER_ADDRESS}, Sample Nagar,")
    page.text(_P_RIGHT_X, 275, "Place of Supply: Rajasthan(8)")
    page.text(_P_X, 285.5, f"{CUSTOMER_INSTRUCTION}, {CUSTOMER_PHONE}")
    page.text(56, 306.5, "Service Details")
    page.text(_P_X, 328.2, "HSN Code: 999799")
    page.text(_P_RIGHT_X, 328.2, "Supply Description: Other Services N.E.C")
    page.words(360.5, _P_HEADER)
    top = 380.7
    for serial, (fee, row) in enumerate(zip(spec.fees, _fee_rows(spec), strict=True), start=1):
        page.text(_P_SERIAL_X, top, str(serial))
        page.text(_P_LABEL_X, top, fee.label)
        _draw_platform_numbers(page, top, spec, row)
        top += _P_ROW_PITCH
    totals = _totals(_fee_rows(spec))
    page.text(53, top, labels.PLATFORM_TOTAL_LABEL)
    _draw_platform_numbers(page, top, spec, totals)
    _draw_platform_settled(page, top + 36.7, spec)
    page.text(_P_X, top + 47.2, "Tax is not payable on reverse charge basis")
    page.text(254, 611, f"For {_OPERATOR}")
    page.text(439, 698.7, "Authorized Signatory")


def _draw_platform_settled(page: PageDrawing, top: float, spec: SynthInvoice) -> None:
    """ "Amount of [₹]14.16 settled ... against Order id ... dated ...". By default the ₹ is
    drawn 3.5 pt lower in the gap before the amount, so it is extracted as its own line, as in
    most real samples, leaving the real 7 pt gap between "of" and the amount."""
    paid = _platform_amount(spec, _totals(_fee_rows(spec)))
    tail = f"settled through digital mode/payment received {_platform_order_ref(spec)}"
    if spec.rupee_inline:
        page.text(_P_X, top, f"Amount of ₹{paid} {tail}")
        return
    lead = "Amount of"
    amount_x = _P_X + page.width(lead) + _SETTLED_RUPEE_GAP
    page.text(_P_X, top, lead)
    page.text(amount_x - page.width("₹"), top + 3.5, "₹")
    page.text(amount_x, top, f"{paid} {tail}")


_SETTLED_RUPEE_GAP = 7.0  # pt, as measured on the real platform pages


def _draw_platform_numbers(
    page: PageDrawing, top: float, spec: SynthInvoice, row: _PrintedRow | _PrintedTotals
) -> None:
    amounts = (*map(format_amount, (row.net, row.tax, row.tax)), _platform_amount(spec, row))
    for x_right, amount in zip((_P_TAXABLE, _P_CGST, _P_SGST, _P_TOTAL), amounts, strict=True):
        page.right(x_right, top, amount)


def _platform_amount(spec: SynthInvoice, row: _PrintedRow | _PrintedTotals) -> str:
    """The Total cell: rounded to the paisa, or (newer page) unrounded with three decimals."""
    if not spec.bracketed_platform_ref:
        return format_amount(row.total)
    exact = Decimal(row.net * (_BASIS_POINTS + spec.fee_rate_bp * len(_TAX_COMPONENTS)))
    return f"{exact / _BASIS_POINTS / _PAISE_PER_RUPEE:.3f}"


def build_zomato_invoice(spec: SynthInvoice) -> bytes:
    """Render ``spec`` as a Zomato invoice PDF (Letter pages); identical bytes on every run.

    Hindi limitation: reportlab does no Devanagari shaping, so the page shows unshaped glyphs.
    Text extraction still returns the logical code points for the strings in ``specs.py``, which
    is all the parser needs; those strings are asserted in the tests.
    """
    buffer = io.BytesIO()
    canvas = new_canvas(buffer, LETTER)
    if spec.with_merchant_page:
        _draw_merchant_page(PageDrawing(canvas, _M_FONT), spec)
        canvas.showPage()
    if spec.with_platform_page:
        _draw_platform_page(PageDrawing(canvas, _P_FONT), spec)
        canvas.showPage()
    if spec.delivery_fee is not None:
        _draw_delivery_page(PageDrawing(canvas, _M_FONT), spec)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def ist_date(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, tzinfo=IST)
