"""Printed labels of the "order delivered" email of Swiggy and Toing, in one place so a layout
change touches one file. From one real email of each; see ``docs/parsers/swiggy-layout.md``.
Labels are as they read once the email is arranged (``email_fields.arrange``).
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from app.parsers.browser import BROWSER_PRODUCER
from app.parsers.free_text import (
    CONTACT_LINE,
    EMAIL,
    INDIAN_MOBILE,
    INSTRUCTION_LINE,
    NO_CUSTOMER_WORDS,
    ONE_CELL,
)
from app.parsers.mail import MAIL_PRODUCER
from app.parsers.models import Brand, ChargeKind
from app.parsers.money import PRINTED_AMOUNT
from app.parsers.redaction import AllowList, HeaderField, TableEnd
from app.parsers.swiggy.labels import CHARGE_LABELS as BILL_CHARGE_LABELS
from app.parsers.timeutil import DatetimeFormat, Precision

# --- As printed -----------------------------------------------------------------------------------

JOURNEY_HEADER = "ORDER JOURNEY"
TABLE_HEADER = "BILL DETAILS"
# The subject: "Your Swiggy order was delivered on time".
SUBJECT = re.compile(r".*\bYour (?P<app>Swiggy|Toing) order was delivered\b.*", re.IGNORECASE)
SENDER = re.compile(r"(?:Swiggy|Toing) <[^<>\s]+> (?P<sent>.+)", re.IGNORECASE)
# "Tue, 29 Dec 2026 at 12:18" or "Tue, Dec 29, 2026 at 12:18 PM": Gmail follows the user's language.
SENT_ON = re.compile(
    r"(?P<day>\d{1,2}) (?P<month>[A-Z][a-z]{2}) (?P<year>\d{4})\b"
    r"|(?P<us_month>[A-Z][a-z]{2}) (?P<us_day>\d{1,2}), (?P<us_year>\d{4})\b"
)
STEP_TIME = re.compile(r"[A-Z][a-z]{2} \d{1,2}, \d{1,2}:\d{2} [AP]M")
ORDER_ID_LINE = re.compile(r"Order ID: \d{15}")
PAID_LINE = re.compile(rf"Paid Via .*?(?P<amount>₹\s?{PRINTED_AMOUNT})", re.IGNORECASE)
# What a browser prints at the top and bottom of every page.
BROWSER_LINES = (
    re.compile(r"https?://\S+(?: \d+/\d+)?"),
    re.compile(r"\d{1,2}/\d{1,2}/\d{2,4}, \d{1,2}:\d{2}.* Gmail - .*"),
)
# "Delivery Fee with GST | 3.4 kms": how far the user lives from the restaurant is not kept.
DISTANCE = re.compile(r" \| [\d.]+ kms?\b", re.IGNORECASE)

# --- As arranged ----------------------------------------------------------------------------------

APP_LABEL = "Order App"
CUSTOMER_NAME_LABEL = "Customer Name"
DELIVERY_ADDRESS_LABEL = "Delivery Address"
RESTAURANT_NAME_LABEL = "Restaurant Name"
RESTAURANT_CITY_LABEL = "Restaurant City"
ORDER_ID_LABEL = "Order ID"
ORDER_TIME_LABEL = "Order Time"
TOTAL_LABEL = "Paid"
BRANDS: Mapping[str, Brand | None] = {"Swiggy": None, "Toing": Brand.TOING}
SAVING_LINE = re.compile(
    rf"(?P<amount>₹\s?{PRINTED_AMOUNT}) saved with (?P<label>[A-Z0-9][A-Z0-9 ]{{0,39}})",
    re.IGNORECASE,
)
FINGERPRINT_ANCHORS = (
    APP_LABEL,
    CUSTOMER_NAME_LABEL,
    RESTAURANT_NAME_LABEL,
    ORDER_ID_LABEL,
    ORDER_TIME_LABEL,
    TABLE_HEADER,
    f"{TOTAL_LABEL} ₹",
)
KNOWN_PRODUCERS = frozenset({BROWSER_PRODUCER, MAIL_PRODUCER, "synthetic-generator"})
PERSON_BLOCK_START = (CUSTOMER_NAME_LABEL, DELIVERY_ADDRESS_LABEL)
PERSON_BLOCK_END = (RESTAURANT_NAME_LABEL,)
ALLOW_LIST = AllowList(
    table_headers=(TABLE_HEADER,),
    table_ends=(TableEnd(TOTAL_LABEL, 1, whole_rupees=True),),
    header_lines=(SAVING_LINE,),
    header_fields=(
        HeaderField(APP_LABEL, re.compile("|".join(BRANDS))),
        HeaderField(
            RESTAURANT_NAME_LABEL,
            re.compile(NO_CUSTOMER_WORDS + ONE_CELL, re.IGNORECASE),
            free_text=True,
        ),
        HeaderField(
            RESTAURANT_CITY_LABEL,
            re.compile(NO_CUSTOMER_WORDS + r"[a-z]{2,30}(?: [a-z]{2,30}){0,2}", re.IGNORECASE),
        ),
        HeaderField(ORDER_ID_LABEL, re.compile(r"\d{15}")),
        HeaderField(
            ORDER_TIME_LABEL, re.compile(r"\d{1,2} [A-Z][a-z]{2} \d{4}, \d{2}:\d{2} [AP]M")
        ),
    ),
    # Nothing under the total is needed, so nothing there is kept.
    footer_lines=(),
    customer_name_labels=(f"{CUSTOMER_NAME_LABEL}:",),
    # The amounts are in a column of their own.
    max_word_gap_pt=float("inf"),
)
# Dropped wherever they are, also inside the table.
INSTRUCTION_PATTERNS = (INSTRUCTION_LINE, CONTACT_LINE, re.compile(INDIAN_MOBILE), EMAIL)
DATETIME_FORMATS = (DatetimeFormat("%d %b %Y, %I:%M %p", Precision.MINUTE),)

# --- The bill's lines -----------------------------------------------------------------------------

TAXES_LABEL = "Taxes"
# Swiggy prints "Platform fee with GST", Toing "Delivery Fee": the same fee.
WITH_GST = re.compile(r" with GST$", re.IGNORECASE)
# Lower-case label without " with GST" -> kind. Any other is kept and flags the order for review.
CHARGE_LABELS: Mapping[str, ChargeKind] = {
    **BILL_CHARGE_LABELS,
    "quick mode": ChargeKind.QUICK_MODE,
}
# Something taken off is a known discount when its label says so; that it adds up to what was paid
# is checked all the same.
DISCOUNT_LABEL = re.compile(
    r".*\b(?:discount|coupon|offer|promo|savings?|free delivery)\b.*", re.IGNORECASE
)
