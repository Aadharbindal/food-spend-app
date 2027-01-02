"""Synthetic bills in the layout Swiggy Limited uses for a Toing or a Swiggy order; everything
is made up.

``build_swiggy_bill`` mirrors ``docs/parsers/swiggy-layout.md``: two columns of fields above the
table, names wrapped around their numbers, the totals on the right. The logo is a two-pixel
stand-in (``app.parsers.logos.SYNTHETIC_LOGOS``), never a real brand's picture.
"""

import io
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal

from PIL import Image
from reportlab.lib.utils import ImageReader
from tests.fixtures.synth.generate import (
    CUSTOMER_ADDRESS,
    CUSTOMER_INSTRUCTION,
    CUSTOMER_NAME,
    CUSTOMER_PHONE,
    PageDrawing,
    SynthMerchant,
    expected_charge,
    format_amount,
    ist_date,
    new_canvas,
    round_paise,
)

from app.parsers.charges import ROUND_OFF_LABEL
from app.parsers.logos import SWIGGY, SYNTHETIC_LOGOS, TOING
from app.parsers.models import (
    Brand,
    ChargeKind,
    DiscountFunder,
    DocKind,
    LineKind,
    Merchant,
    ParsedCharge,
    ParsedItem,
    Platform,
    TaxComponent,
)
from app.parsers.timeutil import Precision
from app.tools.expected import ExpectedInvoice

DELIVERY_PARTNER_NAME = "Sample Rider"
SWIGGY_PII_MARKERS = (
    CUSTOMER_NAME,
    CUSTOMER_ADDRESS,
    CUSTOMER_INSTRUCTION,
    CUSTOMER_PHONE,
    DELIVERY_PARTNER_NAME,
)


@dataclass(frozen=True)
class SynthBillRow:
    """``printed_lines`` is the name as wrapped. On the fee bill the prices have GST in them."""

    printed_lines: tuple[str, ...]
    quantity: int
    unit_price: int
    kind: ChargeKind | None = None  # None: a dish
    discount: int = 0
    # Paise the amount is above the unit price times the quantity: the price itself is rounded.
    price_rounding: int = 0

    @property
    def label(self) -> str:
        return " ".join(self.printed_lines)

    @property
    def amount(self) -> int:
        return self.quantity * self.unit_price + self.price_rounding


FOOD_TAXES = (("IGST", 0), ("CGST", 250), ("SGST/UTGST", 250))
FEE_TAXES = (("CGST", 900), ("SGST/UTGST", 900), ("State CESS", 0))
# The order of plain Swiggy, whose food and fee bills have no logo.
SWIGGY_ORDER_ID = "800000000000003"
_COMPONENTS = {"CGST": TaxComponent.CGST, "SGST/UTGST": TaxComponent.SGST}
PACKING = SynthBillRow(("Order Packing Charges",), 1, 1500, ChargeKind.PACKAGING)


@dataclass(frozen=True)
class SynthBill:
    doc_kind: DocKind
    rows: tuple[SynthBillRow, ...]
    logo: str | None = TOING
    order_id: str = "800000000000001"
    billed_on: datetime = field(default_factory=lambda: ist_date(2026, 11, 5))
    merchant: SynthMerchant | None = None
    taxes: tuple[tuple[str, int], ...] = FOOD_TAXES
    # Paise the printed total is below the sum of the rounded taxes (6 of 18 real bills: 1).
    rounded_down: int = 0
    # Printed text -> what to print in its place, to build a damaged bill.
    misprints: Mapping[str, str] = field(default_factory=dict[str, str])

    @property
    def is_fee(self) -> bool:
        return self.doc_kind is DocKind.PLATFORM_FEE_INVOICE


_FOOD = SynthBill(
    DocKind.MERCHANT_TAX_INVOICE,
    rows=(SynthBillRow(("Masala Dosa",), 2, 12000), PACKING),
    merchant=SynthMerchant(gstin=None, state=None),
)
SWIGGY_SPECS: dict[str, SynthBill] = {
    # The three bills of one order.
    "toing_food": _FOOD,
    "toing_delivery": SynthBill(
        DocKind.DELIVERY_FEE_INVOICE,
        rows=(SynthBillRow(("Delivery fee",), 1, 2050, ChargeKind.DELIVERY),),
        logo=SWIGGY,
        rounded_down=1,
    ),
    "toing_quick_mode": SynthBill(
        DocKind.PLATFORM_FEE_INVOICE,
        rows=(SynthBillRow(("Quick Mode Fee",), 1, 1180, ChargeKind.QUICK_MODE),),
        taxes=FEE_TAXES,
    ),
    # Wrapped names (two and three lines), a variant, discounts, free packing, a registered
    # restaurant without a readable city.
    "toing_food_wrapped": replace(
        _FOOD,
        order_id="800000000000002",
        merchant=SynthMerchant(address="10 Sample Road, Jaipur, Test Nagar,", city=None),
        rows=(
            SynthBillRow(("Hyderabadi Chicken Dum", "Biryani Family Pack"), 1, 45000, None, 4500),
            SynthBillRow(("Paneer Butter Masala", "With Naan And Raita", "(Large)"), 3, 29900),
            SynthBillRow(("Order Packing Charges",), 1, 0, ChargeKind.PACKAGING),
        ),
    ),
    # Plain Swiggy's: a unit price that is rounded, and a platform fee that is waived.
    "swiggy_food": replace(
        _FOOD,
        logo=None,
        order_id=SWIGGY_ORDER_ID,
        rows=(
            SynthBillRow(("Veg Thali",), 1, 15238),
            SynthBillRow(("Butter Roti",), 3, 1587, price_rounding=1),
        ),
    ),
    "swiggy_platform_fee": SynthBill(
        DocKind.PLATFORM_FEE_INVOICE,
        rows=(SynthBillRow(("Platform fee",), 1, 1499, ChargeKind.PLATFORM, 1499),),
        logo=None,
        order_id=SWIGGY_ORDER_ID,
        taxes=FEE_TAXES,
    ),
}


# --- Arithmetic, derived from the description only ------------------------------------------------


@dataclass(frozen=True)
class _Totals:
    subtotal: int
    taxes: tuple[int, ...]
    total_taxes: int
    total: int


def _totals(bill: SynthBill) -> _Totals:
    paid = sum(row.amount - row.discount for row in bill.rows)
    rate = sum(rate_bp for _, rate_bp in bill.taxes)
    # The fee bill's prices have GST in them; its net column and subtotal do not.
    subtotal = round_paise(Decimal(paid * 10_000) / (10_000 + rate)) if bill.is_fee else paid
    taxes = tuple(round_paise(Decimal(subtotal * bp) / 10_000) for _, bp in bill.taxes)
    total_taxes = sum(taxes) - bill.rounded_down
    return _Totals(subtotal, taxes, total_taxes, subtotal + total_taxes)


def bill_total(bill: SynthBill) -> int:
    return _totals(bill).total


def expected_swiggy_invoice(bill: SynthBill) -> ExpectedInvoice:
    """What a correct parse of ``build_swiggy_bill(bill)`` looks like."""
    dishes = [row for row in bill.rows if row.kind is None]
    merchant = bill.merchant
    return ExpectedInvoice(
        platform=Platform.SWIGGY,
        brand=Brand.TOING if bill.logo == TOING else None,
        doc_kind=bill.doc_kind,
        external_order_id=bill.order_id,
        ordered_at=bill.billed_on,
        ordered_at_precision=Precision.DATE,
        merchant=merchant
        and Merchant(
            name_raw=merchant.name,
            gstin=merchant.gstin,
            fssai=merchant.fssai,
            city=merchant.city,
            state=merchant.state,
        ),
        items=[_expected_item(line_no, row) for line_no, row in enumerate(dishes, start=1)],
        charges=_expected_charges(bill),
        grand_total=bill_total(bill),
        review_reasons=[],
    )


def _expected_item(line_no: int, row: SynthBillRow) -> ParsedItem:
    name, _, variant = row.label.partition(" (")
    return ParsedItem(
        line_no=line_no,
        line_kind=LineKind.ITEM,
        parent_line_no=None,
        raw_name=name,
        variant_raw=variant.removesuffix(")") or None,
        is_veg=None,
        quantity=Decimal(row.quantity),
        quantity_unit=None,
        unit_price=row.unit_price,
        line_total=row.amount,
    )


def _expected_charges(bill: SynthBill) -> list[ParsedCharge]:
    totals = _totals(bill)
    charges = [
        expected_charge(row.kind, row.label, totals.subtotal if bill.is_fee else row.amount)
        for row in bill.rows
        if row.kind and row.amount
    ]
    discount = sum(row.discount for row in bill.rows)
    if discount and not bill.is_fee:
        charges.append(
            expected_charge(
                ChargeKind.DISCOUNT, "Discount", -discount, discount_funder=DiscountFunder.UNKNOWN
            )
        )
    taxed = None if bill.doc_kind is DocKind.MERCHANT_TAX_INVOICE else bill.rows[0].kind
    charges += [
        expected_charge(
            ChargeKind.TAX,
            label,
            amount,
            tax_component=_COMPONENTS[label],
            tax_rate_bp=rate_bp,
            taxed_charge_kind=taxed,
        )
        for (label, rate_bp), amount in zip(bill.taxes, totals.taxes, strict=True)
        if amount
    ]
    if bill.rounded_down:
        charges.append(expected_charge(ChargeKind.ROUND_OFF, ROUND_OFF_LABEL, -bill.rounded_down))
    return charges


# --- Printing -------------------------------------------------------------------------------------

_PAGE = (842.0, 1191.0)
_FONT = 7
_LEFT, _LEFT_VALUE, _RIGHT, _RIGHT_VALUE = 35, 177, 453, 600
_WRAP = 11.3
_ROW_PITCH = 32
_TOTALS_X = 506
_HEADER = (
    ("Sr No", 28),
    ("Description", 90),
    ("Unit Of Measure", 195),
    ("Quantity", 313),
    ("Unit Price", 391),
    ("Amount(Rs.)", 479),
    ("Discount", 578),
    ("Net Assessable Value(Rs.)", 674),
)
_CELLS = (218, 325, 400, 490, 590, 700)  # unit, quantity, price, amount, discount, net
_FEE_HEADER = (
    (
        ("Sr", 24),
        ("Unit Of", 250),
        ("Unit Price (Incl of", 360),
        ("Amount", 460),
        ("Net Amount (Incl of", 590),
        ("Net Assessable Value", 700),
    ),
    (("Description", 90), ("HSN", 205), ("Quantity", 300), ("Discount", 520)),
    (("No", 23), ("Measure", 250), ("GST) (Rs.)", 360), ("GST) (Rs.)", 590)),
)
_FEE_CELLS = (200, 255, 315, 370, 465, 530, 600, 720)  # HSN, unit, quantity, five amounts


class _BillPage:
    """The page, with the bill's misprints applied to whole printed texts."""

    def __init__(self, page: PageDrawing, misprints: Mapping[str, str]) -> None:
        self._page = page
        self._misprints = misprints

    def text(self, x: float, top: float, text: str) -> None:
        printed = self._misprints.get(text, text)
        if printed:
            self._page.text(x, top, printed)

    def cells(self, top: float, texts: list[str], xs: tuple[int, ...]) -> None:
        for x, text in zip(xs, texts, strict=True):
            self.text(x, top, text)

    def fields(self, x: float, value_x: float, top: float, fields: list[tuple[str, ...]]) -> None:
        """Each a label, then its value's lines, 11.3 pt apart."""
        for label, *values in fields:
            self.text(x, top, label)
            for value in values or [""]:
                self.text(value_x, top, value)
                top += _WRAP
            top += 6


def build_swiggy_bill(bill: SynthBill) -> bytes:
    """Render ``bill`` as a PDF; identical bytes on every run."""
    buffer = io.BytesIO()
    canvas = new_canvas(buffer, _PAGE)
    if bill.logo:
        picture = Image.frombytes("RGB", (2, 1), SYNTHETIC_LOGOS[bill.logo])
        canvas.drawImage(ImageReader(picture), 40, _PAGE[1] - 90, width=80, height=50)
    page = _BillPage(PageDrawing(canvas, _FONT, _PAGE[1]), bill.misprints)
    page.text(380, 60, "TAX INVOICE")
    (_draw_fee_fields if bill.is_fee else _draw_fields)(page, bill)
    top = (_draw_fee_table if bill.is_fee else _draw_table)(page, bill, 452)
    _draw_totals(page, bill, top)
    canvas.save()
    return buffer.getvalue()


def _draw_fields(page: _BillPage, bill: SynthBill) -> None:
    delivery = bill.doc_kind is DocKind.DELIVERY_FEE_INVOICE
    customer = [
        ("Invoice To:", CUSTOMER_NAME),
        ("GSTIN:", "Unregistered"),
        ("Customer Address:", f"{CUSTOMER_ADDRESS},", CUSTOMER_INSTRUCTION, CUSTOMER_PHONE),
        *([("Customer City:", "Jaipur"), ("Customer state:", "Rajasthan")] if delivery else []),
        ("Order ID:", bill.order_id),
        ("Document:", "INV"),
        ("Invoice No:", "0000000000000001"),
        ("Date of Invoice:", bill.billed_on.strftime("%d-%m-%Y")),
        ("HSN Code:", "999999"),
    ]
    page.fields(_LEFT, _LEFT_VALUE, 171, customer)
    for line, text in enumerate(
        (
            "Invoice issued by Swiggy Limited (formerly",
            "known as Swiggy Private Limited and Bundl",
            "Technologies Private Limited) on behalf of:",
        )
    ):
        page.text(_RIGHT, 171 + line * _WRAP, text)
    seller = [("Delivery Partner Name:", DELIVERY_PARTNER_NAME), ("Delivery Partner GSTIN:", "-")]
    if bill.merchant is not None:
        *start, end = bill.merchant.address.rsplit(", ", 1)
        state = "" if bill.merchant.city is None else ", RAJASTHAN 302001"
        seller = [
            ("Restaurant Name:", bill.merchant.name),
            ("Restaurant GSTIN:", bill.merchant.gstin or "-"),
            ("Restaurant FSSAI License:", bill.merchant.fssai),
            ("Address:", f"{', '.join(start)},", f"{end}{state}"),
            ("State:", "Rajasthan"),
        ]
    seller += [("Place of Supply:", "Rajasthan"), ("Category:", "B2C")]
    page.fields(_RIGHT, _RIGHT_VALUE, 213, seller)


def _draw_fee_fields(page: _BillPage, bill: SynthBill) -> None:
    issuer = [
        (
            "Invoice From:",
            "Swiggy Limited (formerly known as Swiggy",
            "Private Limited and Bundl Technologies",
            "Private Limited)",
        ),
        ("Email ID:", "help@example.com"),
        ("Address:", "1 Operator Street, Sample City"),
        ("Invoice No:", "SYNTH00000000001"),
        ("Date of Invoice:", bill.billed_on.strftime("%d-%m-%Y")),
    ]
    page.fields(_LEFT, _LEFT_VALUE, 171, issuer)
    customer = [
        ("Invoice To:", "Customer"),
        ("Legal Name:", CUSTOMER_NAME),
        ("Address:", f"{CUSTOMER_ADDRESS},", CUSTOMER_INSTRUCTION, CUSTOMER_PHONE),
        ("Category:", "B2C"),
        ("Transaction Type:", "REG"),
    ]
    page.fields(_RIGHT, _RIGHT_VALUE, 171, customer)


def _draw_row(
    page: _BillPage,
    top: float,
    names: list[str],
    serial: int,
    cells: list[str],
    xs: tuple[int, ...],
) -> float:
    """A name's lines with the serial and the numbers level with their middle."""
    middle = (len(names) - 1) / 2
    for line, name in enumerate(names):
        prefix = f"{serial}. " if line == middle else ""
        page.text(36 if prefix else 48, top + line * _WRAP, prefix + name)
    if middle != int(middle):
        page.text(36, top + middle * _WRAP, f"{serial}.")
    page.cells(top + middle * _WRAP, cells, xs)
    return top + (len(names) - 1) * _WRAP + _ROW_PITCH


def _draw_table(page: _BillPage, bill: SynthBill, top: float) -> float:
    page.cells(top, [title for title, _ in _HEADER], tuple(x for _, x in _HEADER))
    top += _ROW_PITCH
    for serial, row in enumerate(bill.rows, start=1):
        amounts = (row.unit_price, row.amount, row.discount, row.amount - row.discount)
        cells = ["OTH", str(row.quantity), *map(format_amount, amounts)]
        top = _draw_row(page, top, list(row.printed_lines), serial, cells, _CELLS)
    return top


def _draw_fee_table(page: _BillPage, bill: SynthBill, top: float) -> float:
    for line in _FEE_HEADER:
        page.cells(top, [title for title, _ in line], tuple(x for _, x in line))
        top += _WRAP
    top += 20
    for serial, row in enumerate(bill.rows, start=1):
        paid = row.amount - row.discount
        amounts = (row.unit_price, row.amount, row.discount, paid, _totals(bill).subtotal)
        cells = ["999799", "OTH", str(row.quantity), *map(format_amount, amounts)]
        names = [f"{row.label} for Order", "", f"({bill.order_id})"]
        top = _draw_row(page, top, names, serial, cells, _FEE_CELLS)
    return top


def _draw_totals(page: _BillPage, bill: SynthBill, top: float) -> None:
    totals = _totals(bill)
    page.text(100, top, "Subtotal")
    page.text(780, top, format_amount(totals.subtotal))
    top += 40
    page.cells(top, ["Taxes", "Rate"], (_TOTALS_X, 640))
    lines = [
        (label, f"{Decimal(rate_bp) / 100:.1f}%", format_amount(amount))
        for (label, rate_bp), amount in zip(bill.taxes, totals.taxes, strict=True)
    ]
    for line in lines:
        top += 17
        page.cells(top, list(line), (_TOTALS_X, 640, 780))
        if bill.is_fee and line[0] == "SGST/UTGST":
            page.text(40, top, "HSN Code Code Description")
            page.text(40, top + 25, "999999 Services provided for a fee/commission")
    top += 34
    page.cells(top, ["Total taxes", format_amount(totals.total_taxes)], (_TOTALS_X, 780))
    page.cells(top + 26, ["Invoice Total", format_amount(totals.total)], (_TOTALS_X, 780))
    page.text(40, top + 60, "Digitally Signed by Test Signer")
