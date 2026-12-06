"""Synthetic invoice PDFs for tests. No real invoice data ever goes here.

``build_zomato_merchant_invoice`` reproduces the PROVISIONAL layout in
``docs/parsers/zomato-layout.md``. Where that document leaves a detail open (exact table
headers, summary labels) the choices are made here and listed in ``build_zomato_merchant_invoice``'s
docstring, so the Task 9 parser and these fixtures change together.
"""

import io
import math
import textwrap
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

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
from app.parsers.timeutil import Precision, parse_ist_datetime
from app.parsers.zomato import labels
from app.tools.expected import ExpectedInvoice

# Fonts are vendored (see fonts/README.md) and loaded by repo-relative path, so fixtures render
# identically on every machine. DejaVu Sans draws Latin text and the rupee sign; Noto Sans
# Devanagari draws Hindi, because DejaVu has no Devanagari glyphs and Noto has no Latin ones.
_FONT_DIR = Path(__file__).parent.parent / "fonts"
_FONT_NAME = "DejaVuSans"
_DEVANAGARI_FONT_NAME = "NotoSansDevanagari"
_DEVANAGARI_RANGE = range(0x0900, 0x0980)
_FONT_SIZE = 10
_LINE_HEIGHT = 16
_WRAP_LINE_HEIGHT = 12  # between the wrapped lines of one name: closer than between rows
_MARGIN = 50
_PRODUCER = "synthetic-generator"

pdfmetrics.registerFont(TTFont(_FONT_NAME, str(_FONT_DIR / "DejaVuSans.ttf")))
pdfmetrics.registerFont(
    TTFont(_DEVANAGARI_FONT_NAME, str(_FONT_DIR / "NotoSansDevanagari-Regular.ttf"))
)

# Fake customer: every fixture carries these, so PII-absence tests can search for them.
CUSTOMER_NAME = "Test Customer"
CUSTOMER_PHONE = "9000000000"
CUSTOMER_ADDRESS = "1 Test Lane"
CUSTOMER_INSTRUCTION = "Test instruction leave at door"
FAKE_PII_MARKERS = (CUSTOMER_NAME, CUSTOMER_PHONE, CUSTOMER_ADDRESS, CUSTOMER_INSTRUCTION)

# Table columns: the description is left-aligned at the margin, numbers right-aligned.
_QTY_RIGHT_X = 340
_RATE_RIGHT_X = 450
_AMOUNT_RIGHT_X = 545
_WRAP_WIDTH_CHARS = 28
# Footer naming the e-commerce operator (GST Section 9(5)); provisional wording.
_OPERATOR_FOOTER = "Supplied through Zomato (e-commerce operator)"
_TAX_COMPONENTS = ((TaxComponent.CGST, "CGST"), (TaxComponent.SGST, "SGST"))
_PAISE_PER_RUPEE = 100
_BASIS_POINTS = 10_000


def _new_canvas(buffer: io.BytesIO) -> Canvas:
    """A canvas whose output bytes depend only on what is drawn.

    ``invariant`` fixes the creation date and document ID; compression is off so the bytes do
    not depend on the zlib build of the machine.
    """
    canvas = Canvas(buffer, pagesize=A4, invariant=1, pageCompression=0)
    canvas.setProducer(_PRODUCER)
    canvas.setFont(_FONT_NAME, _FONT_SIZE)
    return canvas


def build_simple_pdf(lines: list[str], producer: str = _PRODUCER) -> bytes:
    """One A4 page with each string drawn on its own row, top to bottom."""
    buffer = io.BytesIO()
    canvas = _new_canvas(buffer)
    canvas.setProducer(producer)
    _, page_height = A4
    for row, text in enumerate(lines):
        canvas.drawString(_MARGIN, page_height - _MARGIN - row * _LINE_HEIGHT, text)
    canvas.save()
    return buffer.getvalue()


# --- The invoice description (what a human would write down for one order) -----------------


@dataclass(frozen=True)
class SynthAddon:
    name: str
    unit_price: int  # paise; quantity equals the parent line's quantity


@dataclass(frozen=True)
class SynthComponent:
    """One dish inside a combo. Informational: it has no price of its own."""

    name: str
    quantity: int


@dataclass(frozen=True)
class SynthItem:
    name: str
    quantity: int
    unit_price: int  # paise
    variant: str | None = None
    addons: tuple[SynthAddon, ...] = ()
    combo_components: tuple[SynthComponent, ...] = ()


@dataclass(frozen=True)
class SynthCharge:
    """A fee, tip or discount line. ``amount`` is signed paise, so discounts are negative."""

    label: str
    amount: int
    kind: ChargeKind
    funder: DiscountFunder | None = None


@dataclass(frozen=True)
class SynthMerchant:
    name: str = "Test Kitchen"
    address: str = "10 Sample Road"
    city: str = "Jaipur"
    state: str = "Rajasthan"
    gstin: str = "08ABCDE1234F1Z5"
    fssai: str = "12345678901234"


@dataclass(frozen=True)
class SynthInvoice:
    """Everything needed to print one invoice and to derive its golden ``expected.json``."""

    order_id: str  # "" prints the "Order ID:" label with no value
    invoice_number: str
    printed_date: str  # exactly as printed; must parse with ``labels.DATETIME_FORMATS``
    ordered_at: datetime
    ordered_at_precision: Precision
    items: tuple[SynthItem, ...]
    charges: tuple[SynthCharge, ...] = ()
    merchant: SynthMerchant = field(default_factory=SynthMerchant)
    tax_rate_bp: int = 250  # per component (CGST and SGST), on items and packaging minus discounts
    round_to_rupee: bool = False
    wrap_item_names: bool = False
    pages: int = 1
    review_reasons: tuple[ReviewReason, ...] = ()  # intrinsic to the document, see expected


def parse_printed_date(spec: SynthInvoice) -> tuple[datetime, Precision]:
    """Parse the printed date the way the parser will (used to keep specs honest)."""
    return parse_ist_datetime(spec.printed_date, formats=labels.DATETIME_FORMATS)


# --- Arithmetic, derived from the description only -----------------------------------------


def _line_total(item: SynthItem) -> int:
    return item.quantity * item.unit_price


def _priced_lines_total(spec: SynthInvoice) -> int:
    """Items plus their add-ons (combo components carry no price)."""
    return sum(
        _line_total(item) + sum(addon.unit_price * item.quantity for addon in item.addons)
        for item in spec.items
    )


def _taxable_base(spec: SynthInvoice) -> int:
    """Items and packaging (taxed like food, per the layout doc) minus discounts."""
    taxed_kinds = (ChargeKind.DISCOUNT, ChargeKind.PACKAGING)
    taxed_charges = sum(c.amount for c in spec.charges if c.kind in taxed_kinds)
    return _priced_lines_total(spec) + taxed_charges


def _tax_amount(spec: SynthInvoice) -> int:
    """Tax per component in paise, rounded half up with integers only."""
    return (_taxable_base(spec) * spec.tax_rate_bp + _BASIS_POINTS // 2) // _BASIS_POINTS


def _total_before_round_off(spec: SynthInvoice) -> int:
    charges = sum(c.amount for c in spec.charges)
    return _priced_lines_total(spec) + charges + _tax_amount(spec) * len(_TAX_COMPONENTS)


def _round_off(spec: SynthInvoice) -> int:
    """Signed paise needed to reach the nearest whole rupee (half up); 0 when not rounding."""
    if not spec.round_to_rupee:
        return 0
    total = _total_before_round_off(spec)
    nearest = (total + _PAISE_PER_RUPEE // 2) // _PAISE_PER_RUPEE * _PAISE_PER_RUPEE
    return nearest - total


def grand_total(spec: SynthInvoice) -> int:
    return _total_before_round_off(spec) + _round_off(spec)


def _tax_label(name: str, spec: SynthInvoice) -> str:
    rate = Decimal(spec.tax_rate_bp) / 100
    return f"{name} @ {rate.normalize():f}%"


# --- Golden expected.json, written from the description and never from parser output -------


def expected_invoice(spec: SynthInvoice) -> ExpectedInvoice:
    """What a correct parse of ``build_zomato_merchant_invoice(spec)`` looks like.

    Conventions the parser must follow: ``raw_name`` excludes the printed "(variant)" and
    ``variant_raw`` holds it; combo components are ``COMBO_COMPONENT`` lines priced 0; discounts
    are negative; food tax charges have ``taxed_charge_kind=None``. ``review_reasons`` lists only
    what is intrinsic to the document, not ``new_fingerprint`` (that depends on the registry).
    """
    return ExpectedInvoice(
        platform=Platform.ZOMATO,
        doc_kind=DocKind.MERCHANT_TAX_INVOICE,
        external_order_id=spec.order_id,
        ordered_at=spec.ordered_at,
        ordered_at_precision=spec.ordered_at_precision,
        merchant=Merchant(
            name_raw=spec.merchant.name,
            gstin=spec.merchant.gstin,
            fssai=spec.merchant.fssai,
            city=spec.merchant.city,
            state=spec.merchant.state,
        ),
        items=_expected_items(spec),
        charges=_expected_charges(spec),
        grand_total=grand_total(spec),
        review_reasons=list(spec.review_reasons),
    )


def _expected_items(spec: SynthInvoice) -> list[ParsedItem]:
    parsed: list[ParsedItem] = []

    def add(
        kind: LineKind,
        parent: int | None,
        name: str,
        variant: str | None,
        quantity: int,
        unit_price: int,
    ) -> int:
        line_no = len(parsed) + 1
        parsed.append(
            ParsedItem(
                line_no=line_no,
                line_kind=kind,
                parent_line_no=parent,
                raw_name=name,
                variant_raw=variant,
                is_veg=None,
                quantity=Decimal(quantity),
                quantity_unit=None,
                unit_price=unit_price,
                line_total=quantity * unit_price,
            )
        )
        return line_no

    for item in spec.items:
        parent = add(LineKind.ITEM, None, item.name, item.variant, item.quantity, item.unit_price)
        for addon in item.addons:
            add(LineKind.ADDON, parent, addon.name, None, item.quantity, addon.unit_price)
        for component in item.combo_components:
            add(LineKind.COMBO_COMPONENT, parent, component.name, None, component.quantity, 0)
    return parsed


def _expected_charges(spec: SynthInvoice) -> list[ParsedCharge]:
    charges = [
        ParsedCharge(
            kind=charge.kind,
            label_raw=charge.label,
            amount=charge.amount,
            tax_component=None,
            tax_rate_bp=None,
            taxed_charge_kind=None,
            discount_funder=charge.funder,
        )
        for charge in spec.charges
    ]
    charges.extend(
        ParsedCharge(
            kind=ChargeKind.TAX,
            label_raw=_tax_label(name, spec),
            amount=_tax_amount(spec),
            tax_component=component,
            tax_rate_bp=spec.tax_rate_bp,
            taxed_charge_kind=None,
            discount_funder=None,
        )
        for component, name in _TAX_COMPONENTS
    )
    round_off = _round_off(spec)
    if round_off:
        charges.append(
            ParsedCharge(
                kind=ChargeKind.ROUND_OFF,
                label_raw="Round Off",
                amount=round_off,
                tax_component=None,
                tax_rate_bp=None,
                taxed_charge_kind=None,
                discount_funder=None,
            )
        )
    return charges


# --- Printing -------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Row:
    """One printed row: free text, or a table row with right-aligned number columns."""

    description: str = ""
    quantity: str = ""
    rate: str = ""
    amount: str = ""
    wrapped: bool = False  # a wrapped continuation of the name above: tighter leading


def format_rupees(paise: int) -> str:
    """``-12345650`` -> ``-₹1,23,456.50`` (Indian digit grouping)."""
    rupees, fraction = divmod(abs(paise), _PAISE_PER_RUPEE)
    digits = str(rupees)
    head, tail = digits[:-3], digits[-3:]
    pairs = [head[max(i - 2, 0) : i] for i in range(len(head), 0, -2)][::-1]
    grouped = ",".join([*pairs, tail])
    sign = "-" if paise < 0 else ""
    return f"{sign}₹{grouped}.{fraction:02d}"


def _header_rows(spec: SynthInvoice) -> list[_Row]:
    merchant = spec.merchant
    texts = [
        "Tax Invoice",
        "ORIGINAL For Recipient",
        f"Tax Invoice on behalf of {merchant.name}",
        merchant.address,
        f"City: {merchant.city}",
        f"State: {merchant.state}",
        f"GSTIN: {merchant.gstin}",
        f"FSSAI: {merchant.fssai}",
        "",
        # Customer block: runs up to the first "Order ID" / "Invoice Number" / "Description".
        f"Customer Name: {CUSTOMER_NAME}",
        f"Delivery Address: {CUSTOMER_ADDRESS}",
        f"Phone: {CUSTOMER_PHONE}",
        f"Special Instructions: {CUSTOMER_INSTRUCTION}",
        "",
        f"Invoice Number: {spec.invoice_number}",
        f"Invoice Date: {spec.printed_date}",
        f"Order ID: {spec.order_id}".rstrip(),
        "",
        "Restaurant Service (HSN/SAC 996331)",
    ]
    return [_Row(text) for text in texts]


_TABLE_HEADER = _Row("Description", "Qty", "Rate", "Amount")


def _item_groups(spec: SynthInvoice) -> list[list[_Row]]:
    """One group of rows per item (its wrapped lines, add-ons and combo components)."""
    groups: list[list[_Row]] = []
    for item in spec.items:
        printed = f"{item.name} ({item.variant})" if item.variant else item.name
        rows = _wrapped_rows(printed, item.quantity, item.unit_price, spec.wrap_item_names)
        rows.extend(
            _priced_row(f"Add: {addon.name}", item.quantity, addon.unit_price)
            for addon in item.addons
        )
        rows.extend(
            _Row(f"Includes: {part.name}", str(part.quantity)) for part in item.combo_components
        )
        groups.append(rows)
    return groups


def _priced_row(description: str, quantity: int, unit_price: int) -> _Row:
    return _Row(
        description,
        str(quantity),
        format_rupees(unit_price),
        format_rupees(quantity * unit_price),
    )


def _wrapped_rows(name: str, quantity: int, unit_price: int, wrap: bool) -> list[_Row]:
    """The first row carries the numbers; wrapped continuation lines carry only text."""
    pieces = textwrap.wrap(name, _WRAP_WIDTH_CHARS) if wrap else [name]
    first = _priced_row(pieces[0], quantity, unit_price)
    return [first, *(_Row(piece, wrapped=True) for piece in pieces[1:])]


def _summary_rows(spec: SynthInvoice) -> list[_Row]:
    rows = [_Row(charge.label, amount=format_rupees(charge.amount)) for charge in spec.charges]
    rows.extend(
        _Row(_tax_label(name, spec), amount=format_rupees(_tax_amount(spec)))
        for _, name in _TAX_COMPONENTS
    )
    if round_off := _round_off(spec):
        rows.append(_Row("Round Off", amount=format_rupees(round_off)))
    rows.append(_Row("Grand Total", amount=format_rupees(grand_total(spec))))
    rows.extend([_Row(), _Row("Authorised Signatory"), _Row(_OPERATOR_FOOTER)])
    return rows


def _pages(spec: SynthInvoice) -> list[list[_Row]]:
    """Rows per page. Items are split across pages (never mid-item) and every page after the
    first repeats the table header; the header block is on page 1, the summary on the last."""
    groups = _item_groups(spec)
    per_page = math.ceil(len(groups) / spec.pages)
    chunks = [groups[start : start + per_page] for start in range(0, len(groups), per_page)]
    pages = [[_TABLE_HEADER, *(row for group in chunk for row in group)] for chunk in chunks]
    pages[0] = [*_header_rows(spec), *pages[0]]
    pages[-1] = [*pages[-1], *_summary_rows(spec)]
    capacity = (A4[1] - 2 * _MARGIN) // _LINE_HEIGHT
    if len(pages) != spec.pages or any(len(page) > capacity for page in pages):
        raise ValueError(f"invoice does not fit on exactly {spec.pages} page(s)")
    return pages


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


def _draw_mixed_script(canvas: Canvas, x: float, y: float, text: str) -> None:
    """Draw left-aligned text, switching font per script run."""
    for font, run in _script_runs(text):
        canvas.setFont(font, _FONT_SIZE)
        canvas.drawString(x, y, run)
        x += pdfmetrics.stringWidth(run, font, _FONT_SIZE)
    canvas.setFont(_FONT_NAME, _FONT_SIZE)


def _draw_row(canvas: Canvas, row: _Row, y: float) -> None:
    _draw_mixed_script(canvas, _MARGIN, y, row.description)
    canvas.drawRightString(_QTY_RIGHT_X, y, row.quantity)
    canvas.drawRightString(_RATE_RIGHT_X, y, row.rate)
    canvas.drawRightString(_AMOUNT_RIGHT_X, y, row.amount)


def build_zomato_merchant_invoice(spec: SynthInvoice) -> bytes:
    """Render ``spec`` as a Zomato merchant tax invoice PDF; identical bytes on every run.

    Choices this generator makes where the layout document leaves the wording open (ASSUMED,
    like the document itself): table header ``Description / Qty / Rate / Amount`` (Amount is the
    gross line amount; discounts, fees, taxes and ``Grand Total`` are summary rows under the
    table), ``City:`` / ``State:`` lines under the restaurant address, and a free-text
    ``Includes:`` row per combo component. Amounts carry the rupee sign. A wrapped name keeps
    its numbers on the first line, and its continuation lines use tighter leading than the gap
    between rows (as table cells do). The page ends with a line naming Zomato as the operator.

    Hindi limitation: reportlab does no Devanagari shaping, so the page shows unshaped glyphs
    (matras and conjuncts may look wrong). Text extraction still returns the logical code points
    for the strings in ``specs.py``, which is all the parser needs; those strings are asserted
    in the tests and must be re-checked if changed.
    """
    buffer = io.BytesIO()
    canvas = _new_canvas(buffer)
    page_height = A4[1]
    for page_rows in _pages(spec):
        canvas.setFont(_FONT_NAME, _FONT_SIZE)  # showPage resets the graphics state
        y = page_height - _MARGIN
        for index, row in enumerate(page_rows):
            if index:
                y -= _WRAP_LINE_HEIGHT if row.wrapped else _LINE_HEIGHT
            _draw_row(canvas, row, y)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()
