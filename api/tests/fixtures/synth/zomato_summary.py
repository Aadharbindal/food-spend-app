"""Synthetic "Zomato Food Order: Summary and Receipt" PDFs; everything in them is made up.

``build_zomato_summary`` mirrors ``docs/parsers/zomato-layout.md``: labels on the left, their
values in a second column that wraps upwards (the label is level with the last line), the dishes,
then one charge a line at the right, then the terms.
"""

import io
from dataclasses import dataclass, field, replace
from datetime import datetime

from tests.fixtures.synth.generate import (
    CUSTOMER_ADDRESS,
    CUSTOMER_INSTRUCTION,
    CUSTOMER_NAME,
    CUSTOMER_PHONE,
    DELIVERY_PARTNER_NAME,
    PageDrawing,
    SynthItem,
    SynthMerchant,
    expected_charge,
    expected_items,
    new_canvas,
)

from app.parsers.charges import ROUND_OFF_LABEL
from app.parsers.models import (
    ChargeKind,
    DiscountFunder,
    DocKind,
    Merchant,
    ParsedCharge,
    Platform,
    ReviewReason,
)
from app.parsers.timeutil import IST, Precision
from app.tools.expected import ExpectedInvoice

SUMMARY_PII_MARKERS = (
    CUSTOMER_NAME,
    CUSTOMER_ADDRESS,
    CUSTOMER_INSTRUCTION,
    CUSTOMER_PHONE,
    DELIVERY_PARTNER_NAME,
)
_TITLE = "Zomato Food Order: Summary and Receipt"
_PAGE = (612.0, 792.0)
_FONT = 8
_LABEL_X, _VALUE_X = 49, 216
_WRAP, _ROW_PITCH, _TABLE_PITCH = 12.0, 20.25, 28.5
_QUANTITY_RIGHT, _UNIT_RIGHT, _AMOUNT_RIGHT, _CHARGE_LABEL_RIGHT = 373, 482, 562, 475

# How far a label with a note is above its amount, and the note below it.
_NOTED_LABEL_RISE, _NOTE_DROP = 5.0, 7.0


@dataclass(frozen=True)
class SynthLine:
    """One line under the dishes. A discount's amount is negative. With a ``note`` the label is
    printed above the amount and the note below it."""

    label: str
    amount: int
    kind: ChargeKind
    note: str = ""


PACKAGING = SynthLine(
    "Restaurant Packaging Charges",
    2000,
    ChargeKind.PACKAGING,
    note="This is decided and charged by the restaurant",
)


@dataclass(frozen=True)
class SynthSummary:
    order_id: str = "8000000020"
    ordered_at: datetime = datetime(2026, 10, 1, 19, 53, tzinfo=IST)
    merchant: SynthMerchant = field(default_factory=lambda: SynthMerchant(gstin=None, state=None))
    # The restaurant's name as wrapped; joined it is ``merchant.name``.
    name_lines: tuple[str, ...] = ()
    address_lines: tuple[str, ...] = ("10 Sample Road, Test", "Nagar, Jaipur")
    items: tuple[SynthItem, ...] = (SynthItem("Masala Dosa", 1, 24000, variant="Large"),)
    lines: tuple[SynthLine, ...] = (
        SynthLine("Taxes", 2112, ChargeKind.TAX),
        SynthLine("Delivery charge subtotal", 3570, ChargeKind.DELIVERY),
        SynthLine("Platform fee", 1490, ChargeKind.PLATFORM),
    )
    rounding: int = 0  # paise the printed total is above the sum of the printed lines
    terms_on_next_page: bool = False
    review_reasons: tuple[ReviewReason, ...] = ()


_PLAIN = SynthSummary()
SUMMARY_SPECS: dict[str, SynthSummary] = {
    # The order of the FEE_SPECS files, with the same fees.
    "zomato_summary": _PLAIN,
    # Everything that can wrap does, the total is a paisa off, and the terms need a page more.
    "zomato_summary_wrapped": replace(
        _PLAIN,
        order_id="8000000021",
        merchant=SynthMerchant(name="Test Kitchen And Sweets House", gstin=None, state=None),
        name_lines=("Test Kitchen And", "Sweets House"),
        address_lines=("Shop 4, 10 Sample Road,", "Behind The Old Market,", "Test Nagar, Jaipur"),
        items=(
            SynthItem(
                "Hyderabadi Chicken Dum Biryani Family Pack",
                2,
                190000,
                printed_lines=("Hyderabadi Chicken Dum", "Biryani Family Pack"),
            ),
            SynthItem("Plain Naan", 4, 10000),
        ),
        rounding=1,
        terms_on_next_page=True,
    ),
    # The three discounts seen on real summaries, all on one order; the coupon's code is made up.
    "zomato_summary_discount": replace(
        _PLAIN,
        order_id="8000000022",
        lines=(
            *_PLAIN.lines,
            SynthLine("Free Delivery with Gold", -3570, ChargeKind.DISCOUNT),
            SynthLine("Restaurant Promo", -5000, ChargeKind.DISCOUNT),
            SynthLine("Coupon - (TEST50)", -2500, ChargeKind.DISCOUNT),
        ),
    ),
    # As on the real summary with packaging: its name, amount and note are three lines.
    "zomato_summary_packaging": replace(
        _PLAIN,
        order_id="8000000024",
        lines=(*_PLAIN.lines[:2], PACKAGING, *_PLAIN.lines[2:]),
    ),
    # A charge the parser does not know: it is counted, and sent to review.
    "zomato_summary_unknown_charge": replace(
        _PLAIN,
        order_id="8000000023",
        lines=(*_PLAIN.lines, SynthLine("Rain fee", 1500, ChargeKind.OTHER)),
        review_reasons=(ReviewReason.UNKNOWN_CHARGE_LABEL,),
    ),
}


def summary_total(summary: SynthSummary) -> int:
    printed = sum(i.gross for i in summary.items) + sum(line.amount for line in summary.lines)
    return printed + summary.rounding


def expected_summary(summary: SynthSummary) -> ExpectedInvoice:
    """What a correct parse of ``build_zomato_summary(summary)`` looks like."""
    charges = [_expected_line(line) for line in summary.lines]
    if summary.rounding:
        charges.append(expected_charge(ChargeKind.ROUND_OFF, ROUND_OFF_LABEL, summary.rounding))
    merchant = summary.merchant
    return ExpectedInvoice(
        platform=Platform.ZOMATO,
        doc_kind=DocKind.ORDER_SUMMARY,
        external_order_id=summary.order_id,
        ordered_at=summary.ordered_at,
        ordered_at_precision=Precision.MINUTE,
        merchant=Merchant(
            name_raw=merchant.name, gstin=None, fssai=None, city=merchant.city, state=None
        ),
        items=expected_items(summary.items),
        charges=charges,
        grand_total=summary_total(summary),
        review_reasons=list(summary.review_reasons),
    )


def _expected_line(line: SynthLine) -> ParsedCharge:
    extra = {"discount_funder": DiscountFunder.UNKNOWN} if line.kind is ChargeKind.DISCOUNT else {}
    return expected_charge(line.kind, line.label, line.amount, **extra)


def rupees(paise: int) -> str:
    """ "₹1,662", "₹14.99": paise only when there are any. A discount is "-₹50"."""
    whole, fraction = divmod(abs(paise), 100)
    decimals = f".{fraction:02d}" if fraction else ""
    return f"{'-' if paise < 0 else ''}₹{whole:,}{decimals}"


def build_zomato_summary(summary: SynthSummary) -> bytes:
    """Render ``summary`` as a PDF; identical bytes on every run."""
    buffer = io.BytesIO()
    canvas = new_canvas(buffer, _PAGE)
    page = PageDrawing(canvas, _FONT, _PAGE[1])
    page.text(_LABEL_X, 43, _TITLE)
    top = _draw_fields(page, summary, 85)
    top = _draw_table(page, summary, top + 19)
    if summary.terms_on_next_page:
        canvas.showPage()
        top = 43
    page.text(52, top + 15, "Terms & Conditions (https://www.example.com/terms/) :")
    page.text(_LABEL_X, top + 32, "1. For other products in the order, the invoice is issued by")
    page.text(59, top + 40, "the Restaurant Partner directly.")
    page.text(46, 660, summary.merchant.name)
    page.text(46, 695, f"Lic. No. {summary.merchant.fssai}")
    page.text(433, 695, "Lic. No. 00000000000000")
    canvas.save()
    return buffer.getvalue()


def _draw_fields(page: PageDrawing, summary: SynthSummary, top: float) -> float:
    time = summary.ordered_at
    fields: list[tuple[str, tuple[str, ...]]] = [
        ("Order ID:", (summary.order_id,)),
        ("Order Time:", (f"{time.day} {time:%B %Y, %I:%M %p}",)),
        ("Customer Name:", (CUSTOMER_NAME,)),
        ("Delivery Address:", (f"{CUSTOMER_ADDRESS},", CUSTOMER_INSTRUCTION, CUSTOMER_PHONE)),
        ("Restaurant Name:", summary.name_lines or (summary.merchant.name,)),
        ("Restaurant Address:", summary.address_lines),
        ("Delivery partner's Name:", (DELIVERY_PARTNER_NAME,)),
    ]
    for label, values in fields:
        for value in values:
            page.text(_VALUE_X, top, value)
            top += _WRAP
        top -= _WRAP
        page.text(_LABEL_X, top, label)
        top += _ROW_PITCH
    return top


def _draw_table(page: PageDrawing, summary: SynthSummary, top: float) -> float:
    page.words(top, (("Item", 52), ("Quantity", 348), ("Unit Price", 431), ("Total Price", 505)))
    top += _TABLE_PITCH
    for item in summary.items:
        lines = item.lines()
        for index, text in enumerate(lines):
            page.text(_LABEL_X, top + index * _WRAP, text)
        middle = top + (len(lines) - 1) * _WRAP / 2
        page.right(_QUANTITY_RIGHT, middle, str(item.quantity))
        page.right(_UNIT_RIGHT, middle, rupees(item.gross // item.quantity))
        page.right(_AMOUNT_RIGHT, middle, rupees(item.gross))
        top += (len(lines) - 1) * _WRAP + _TABLE_PITCH
    total = SynthLine("Total", summary_total(summary), ChargeKind.OTHER)
    for line in (*summary.lines, total):
        page.right(_CHARGE_LABEL_RIGHT, top - (_NOTED_LABEL_RISE if line.note else 0), line.label)
        page.right(_AMOUNT_RIGHT, top, rupees(line.amount))
        if line.note:
            page.right(_CHARGE_LABEL_RIGHT, top + _NOTE_DROP, line.note)
        top += _TABLE_PITCH
    return top
