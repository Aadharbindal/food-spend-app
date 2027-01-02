"""Synthetic "Your Swiggy order was delivered" emails, printed to a PDF from a mail program;
everything in them is made up.

``build_swiggy_email`` mirrors ``docs/parsers/swiggy-layout.md``: the mail's head, what was saved,
the two steps of the order journey, then the bill with its amounts at the right, which may go on
on the next page. Each belongs to the order of the bills in ``swiggy.py`` with the same order ID.
"""

import html
import io
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from email.message import EmailMessage

from tests.fixtures.synth.generate import (
    CUSTOMER_ADDRESS,
    CUSTOMER_INSTRUCTION,
    CUSTOMER_NAME,
    CUSTOMER_PHONE,
    PageDrawing,
    SynthItem,
    SynthMerchant,
    expected_charge,
    expected_items,
    new_canvas,
)
from tests.fixtures.synth.swiggy import SWIGGY_ORDER_ID
from tests.fixtures.synth.zomato_summary import SynthLine, expected_line, rupees

from app.parsers.charges import ROUND_OFF_LABEL
from app.parsers.models import (
    Brand,
    ChargeKind,
    DocKind,
    Merchant,
    Platform,
    ReviewReason,
)
from app.parsers.timeutil import IST, Precision
from app.tools.expected import ExpectedInvoice

CUSTOMER_EMAIL = "demo.person@example.com"
EMAIL_PII_MARKERS = (
    CUSTOMER_NAME,
    CUSTOMER_ADDRESS,
    CUSTOMER_INSTRUCTION,
    CUSTOMER_PHONE,
    CUSTOMER_EMAIL,
    "Sample Road",  # where the restaurant is
    " kms",  # how far that is from the customer
    "Via Bank",
)
_PAGE = (595.0, 841.0)
_FONT = 9
_HEAD_X, _LEFT, _STEP_X, _RIGHT = 6.5, 135.5, 177.5, 461.2
_WRAP, _ROW_PITCH, _GAP = 13.5, 25.5, 50.0


@dataclass(frozen=True)
class SynthEmail:
    """``lines`` are the charges as the parser should name them; ``distance`` is printed after the
    delivery fee's. ``savings`` are printed above the bill; with ``savings_count`` the bill leaves
    them out and the total does not."""

    app: str
    order_id: str
    items: tuple[SynthItem, ...]
    lines: tuple[SynthLine, ...]
    paid: int
    brand: Brand | None = None
    sent: str = "Sat, 7 Nov 2026 at 12:18"
    ordered_at: datetime = datetime(2026, 11, 5, 23, 35, tzinfo=IST)
    merchant: SynthMerchant = field(default_factory=lambda: SynthMerchant(gstin=None, state=None))
    address_end: str = "Jaipur"  # of the delivery address
    distance: str = " | 3.5 kms"
    savings: tuple[tuple[str, int], ...] = ()
    savings_count: bool = False
    # How many of the bill's lines are on the first page; None: all.
    rows_on_first_page: int | None = None
    paid_lines: tuple[tuple[str, int], ...] = ()  # default: all by bank
    review_reasons: tuple[ReviewReason, ...] = ()


_TOING = SynthEmail(
    app="Toing",
    brand=Brand.TOING,
    order_id="800000000000001",
    items=(SynthItem("Masala Dosa", 2, 24000),),
    lines=(
        SynthLine("Order Packing Charges", 1500, ChargeKind.PACKAGING),
        SynthLine("Delivery Fee", 2050, ChargeKind.DELIVERY),
        SynthLine("Quick Mode", 1000, ChargeKind.QUICK_MODE),
        SynthLine("Taxes", 1556, ChargeKind.TAX),
    ),
    savings=(("Promotional Savings", 5000),),
    savings_count=True,
    paid=25100,
)
SWIGGY_EMAIL_SPECS: dict[str, SynthEmail] = {
    # Its discount is only above the bill, and the taxes are a line.
    "toing_email": _TOING,
    # Prices with GST in them, the discounts in the bill, and a page that ends in the middle of it.
    "swiggy_email": SynthEmail(
        app="Swiggy",
        order_id=SWIGGY_ORDER_ID,
        items=(SynthItem("Veg Thali", 1, 16000), SynthItem("Butter Roti", 3, 5000)),
        lines=(
            SynthLine("Platform fee with GST", 1499, ChargeKind.PLATFORM),
            SynthLine("Discount Applied (TEST50)", -9999, ChargeKind.DISCOUNT),
            SynthLine("Delivery Fee with GST", 2151, ChargeKind.DELIVERY),
            SynthLine("Extra discount for you", -3000, ChargeKind.DISCOUNT),
        ),
        savings=(("TEST50 coupon", 10000), ("Free Delivery", 2200), ("Promotional Savings", 3000)),
        paid=11700,
        rows_on_first_page=5,
    ),
    # A long name on two lines, a price that does not divide, the year before, two ways of paying,
    # an address that is cut short, and a charge nobody has seen yet.
    "swiggy_email_unknown_charge": SynthEmail(
        app="Swiggy",
        order_id="800000000000004",
        sent="Fri, Jan 1, 2027 at 2:03 PM",
        ordered_at=datetime(2026, 12, 31, 9, 5, tzinfo=IST),
        merchant=SynthMerchant(
            address="10 Sample Road, Test Nagar, Jaip…", city=None, gstin=None, state=None
        ),
        items=(
            SynthItem(
                "Hyderabadi Chicken Dum Biryani Family Pack",
                2,
                38000,
                variant="Large",
                printed_lines=("Hyderabadi Chicken Dum Biryani", "Family Pack (Large)"),
            ),
        ),
        lines=(SynthLine("Rain fee", 1500, ChargeKind.OTHER),),
        paid=39500,
        paid_lines=(("Wallet", 9500), ("Bank", 30000)),
        review_reasons=(ReviewReason.UNKNOWN_CHARGE_LABEL,),
    ),
}


def expected_swiggy_email(email: SynthEmail) -> ExpectedInvoice:
    """What a correct parse of ``build_swiggy_email(email)`` looks like."""
    lines = list(email.lines)
    if email.savings_count:
        lines += [SynthLine(name, -saved, ChargeKind.DISCOUNT) for name, saved in email.savings]
    charges = [expected_line(line) for line in lines]
    rounding = email.paid - sum(i.gross for i in email.items) - sum(ln.amount for ln in lines)
    if rounding:
        charges.append(expected_charge(ChargeKind.ROUND_OFF, ROUND_OFF_LABEL, rounding))
    merchant = email.merchant
    return ExpectedInvoice(
        platform=Platform.SWIGGY,
        brand=email.brand,
        doc_kind=DocKind.ORDER_SUMMARY,
        external_order_id=email.order_id,
        ordered_at=email.ordered_at,
        ordered_at_precision=Precision.MINUTE,
        merchant=Merchant(
            name_raw=merchant.name, gstin=None, fssai=None, city=merchant.city, state=None
        ),
        items=[
            item.model_copy(update={"unit_price": round(item.line_total / int(item.quantity))})
            for item in expected_items(email.items)
        ],
        charges=charges,
        grand_total=email.paid,
        review_reasons=list(email.review_reasons),
    )


def build_swiggy_email(email: SynthEmail) -> bytes:
    """Render ``email`` as a PDF; identical bytes on every run."""
    buffer = io.BytesIO()
    canvas = new_canvas(buffer, _PAGE)
    page = PageDrawing(canvas, _FONT, _PAGE[1])
    _draw_head(page, email)
    top = _draw_journey(page, email, 394)
    page.text(_LEFT, top + 30, f"Order ID: {email.order_id}")
    page.text(_LEFT, top + 65, "BILL DETAILS")
    top += 65 + _ROW_PITCH
    for number, (names, amount) in enumerate(_printed_rows(email)):
        if number == email.rows_on_first_page:
            canvas.showPage()
            top = 20.0
        page.right(_RIGHT, top, amount)
        for name in names:
            page.text(_LEFT, top, name)
            top += _WRAP
        top += _ROW_PITCH - _WRAP
    page.text(_LEFT, top, "Disclaimer: Attached is the invoice for the restaurant services.")
    page.text(_LEFT, top + _WRAP, f"[Quoted text hidden] {CUSTOMER_EMAIL}")
    canvas.save()
    return buffer.getvalue()


def _draw_head(page: PageDrawing, email: SynthEmail) -> None:
    page.text(_HEAD_X, 62, f"Your {email.app} order was delivered on time")
    page.text(_HEAD_X, 78, "1 message")
    page.text(_HEAD_X, 100, f"{email.app} <noreply@example.com>")
    page.right(590, 100, email.sent)
    page.text(_HEAD_X, 112, f"To: {CUSTOMER_EMAIL}")
    page.text(_LEFT, 258, "Delivery in 28 mins!")
    page.text(_LEFT, 285, f"{rupees(sum(saved for _, saved in email.savings))} saved on this order")
    for line, (name, saved) in enumerate(email.savings):
        page.text(152, 310 + line * _ROW_PITCH, f"{rupees(saved)} saved with {name}")


def _draw_journey(page: PageDrawing, email: SynthEmail, top: float) -> float:
    page.text(_LEFT, top, "ORDER JOURNEY")
    top += 20
    restaurant = (email.merchant.name, email.merchant.address)
    customer = (
        CUSTOMER_NAME,
        f"{CUSTOMER_ADDRESS}, {CUSTOMER_INSTRUCTION}, {CUSTOMER_PHONE},",
        email.address_end,
    )
    for lines in (restaurant, customer):
        for text in lines:
            page.text(_STEP_X, top, text)
            top += _WRAP
        page.text(_STEP_X, top, f"{email.ordered_at:%b} {_time(email.ordered_at)}")
        top += 20
    return top


def _time(moment: datetime) -> str:
    """ "5, 11:35 PM": without leading zeros."""
    return f"{moment.day}, {moment:%I:%M %p}".replace(", 0", ", ")


def _printed_rows(email: SynthEmail) -> list[tuple[tuple[str, ...], str]]:
    """Each line of the bill: the lines of its label, and the amount."""
    dishes: list[tuple[tuple[str, ...], str]] = []
    for item in email.items:
        *start, end = item.lines()
        dishes.append(((*start, f"{end} x{item.quantity}"), rupees(item.gross)))
    charges = [
        ((line.label + (email.distance if line.kind is ChargeKind.DELIVERY else ""),), line.amount)
        for line in email.lines
    ]
    paid = [
        ((f"Paid Via {way}",), sum_) for way, sum_ in email.paid_lines or (("Bank", email.paid),)
    ]
    return [
        *dishes,
        *((names, rupees(amount).replace("-", "- ")) for names, amount in [*charges, *paid]),
    ]


def build_swiggy_message(
    email: SynthEmail,
    attachments: Sequence[bytes] = (),
    sent: str = "Sat, 07 Nov 2026 06:48:00 +0000",
    sender: str = "noreply@example.com",
) -> bytes:
    """``email`` as it is sent: one HTML part built like the real one (a journey in a table beside
    its icons, one table row for each line of the bill), and the bills as attachments."""
    message = EmailMessage()
    message["Subject"] = f"Your {email.app} order was delivered on time"
    message["From"] = f"{email.app} <{sender}>"
    message["To"] = CUSTOMER_EMAIL
    message["Date"] = sent
    message.set_content(_html(email), subtype="html")
    for number, content in enumerate(attachments):
        name = f"{number}.pdf"
        message.add_attachment(
            content, maintype="application", subtype="octet-stream", filename=name
        )
    return message.as_bytes()


def _html(email: SynthEmail) -> str:
    def step(name: str, address: str) -> str:
        when = f"{email.ordered_at:%b} {_time(email.ordered_at)}"
        lines = "".join(f"<p>{html.escape(text)}</p>" for text in (name, address, when))
        return f"<td><div>{lines}</div></td></tr>"

    icons = "<td rowspan='2'><table><tr><td><img></td></tr></table></td>"
    address = f"{CUSTOMER_ADDRESS}, {CUSTOMER_INSTRUCTION}, {CUSTOMER_PHONE}, {email.address_end}"
    savings = "".join(
        f"<tr><td><img></td><td><span>{rupees(saved)}</span> saved with\n {name}</td></tr>"
        for name, saved in email.savings
    )
    bill = "".join(
        f"<tr><td>{html.escape(' '.join(names))}</td><td></td>"
        f"<td><span>{amount.replace('₹', '&#8377;')}</span></td></tr>"
        for names, amount in _printed_rows(email)
    )
    return (
        "<html><head><title>Order</title><style>p { color: red }</style></head><body>"
        f"<h1>Delivery in 28 mins!</h1><table>{savings}</table>"
        f"<p>ORDER JOURNEY</p><table><tr>{icons}"
        f"{step(email.merchant.name, email.merchant.address)}"
        f"<tr>{step(CUSTOMER_NAME, address)}</table>"
        f"<div><span>Order ID: <span>{email.order_id}</span></span></div><br>"
        f"<table><tr><td colspan='3'><div>BILL DETAILS</div></td></tr>{bill}</table>"
        "<p><b>Disclaimer</b>: Attached is the invoice for the restaurant services.</p>"
        "</body></html>"
    )
