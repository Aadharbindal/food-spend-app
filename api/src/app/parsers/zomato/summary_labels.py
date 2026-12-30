"""Printed labels of Zomato's "Summary and Receipt", in one place so a layout change touches one
file. From one real summary; see ``docs/parsers/zomato-layout.md``. Labels are as they read once
the page is arranged (``summary_fields.arrange``).
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from app.parsers.free_text import (
    CONTACT_LINE,
    EMAIL,
    INDIAN_MOBILE,
    INSTRUCTION_LINE,
    NO_CUSTOMER_WORDS,
    ONE_CELL,
)
from app.parsers.models import ChargeKind
from app.parsers.redaction import AllowList, HeaderField, TableEnd
from app.parsers.timeutil import DatetimeFormat, Precision
from app.parsers.zomato import labels

TITLE = "Zomato Food Order: Summary and Receipt"
ORDER_ID_LABEL = "Order ID"
ORDER_TIME_LABEL = "Order Time"
CUSTOMER_NAME_LABEL = "Customer Name"
DELIVERY_PARTNER_LABEL = "Delivery partner's Name"
TABLE_HEADER = "Item Quantity Unit Price Total Price"
TOTAL_LABEL = "Total"
TAXES_LABEL = "Taxes"

FINGERPRINT_ANCHORS = (
    TITLE,
    ORDER_ID_LABEL,
    ORDER_TIME_LABEL,
    CUSTOMER_NAME_LABEL,
    labels.RESTAURANT_NAME_LABEL,
    TABLE_HEADER,
    TOTAL_LABEL,
)

# "Skia/PDF m128": the browser that made the PDF, with a version that changes every month.
PRODUCER = "Skia/PDF"
PRODUCER_WITH_VERSION = re.compile(rf"{re.escape(PRODUCER)} m\d+")
KNOWN_PRODUCERS = frozenset({PRODUCER, "synthetic-generator"})

# The customer's name and address, up to the restaurant's. The delivery partner's name is one
# line of its own after that, which the allow-list does not have.
PERSON_BLOCK_START = (CUSTOMER_NAME_LABEL, "Delivery Address")
PERSON_BLOCK_END = (labels.RESTAURANT_NAME_LABEL,)
ALLOW_LIST = AllowList(
    table_headers=(TABLE_HEADER,),
    table_ends=(TableEnd(TOTAL_LABEL, 1, whole_rupees=True),),
    header_lines=(re.compile(re.escape(TITLE)),),
    header_fields=(
        HeaderField(ORDER_ID_LABEL, re.compile(r"\d{10}")),
        HeaderField(ORDER_TIME_LABEL, re.compile(r"\d{1,2} [A-Z][a-z]+ \d{4}, \d{2}:\d{2} [AP]M")),
        HeaderField(
            labels.RESTAURANT_NAME_LABEL,
            re.compile(NO_CUSTOMER_WORDS + ONE_CELL, re.IGNORECASE),
            free_text=True,
        ),
        labels.RESTAURANT_CITY_FIELD,
    ),
    # Nothing under the total is needed, so nothing there is kept.
    footer_lines=(),
    customer_name_labels=(f"{CUSTOMER_NAME_LABEL}:",),
    known_header_labels=(DELIVERY_PARTNER_LABEL,),
    # The columns are apart already; ``field_line`` marks a gap inside a value.
    max_word_gap_pt=float("inf"),
)
# Dropped wherever they are, also inside the table. An order ID reads like a mobile number: only
# the whole printed field is exempt.
INSTRUCTION_PATTERNS = (
    INSTRUCTION_LINE,
    CONTACT_LINE,
    re.compile(rf"^(?!{ORDER_ID_LABEL}: \d{{10}}$).*?{INDIAN_MOBILE}", re.IGNORECASE),
    EMAIL,
)

# Normalised as ``labels.CHARGE_LABELS``, whose labels mean the same here. Any other is kept and
# flags the summary for review.
CHARGE_LABELS: Mapping[str, ChargeKind] = {
    **labels.CHARGE_LABELS,
    "delivery charge subtotal": ChargeKind.DELIVERY,
}
# The restaurant's packaging: "Restaurant Packaging Charges" on the one real summary that has it.
# Any label that is nothing but packaging is taken for it.
PACKAGING_LABEL = re.compile(
    r"(restaurant )?pack(ag)?ing( (charges?|fees?))?( subtotal)?", re.IGNORECASE
)
# Printed under the packaging's label and amount, on a line of its own.
PACKAGING_NOTE = "This is decided and charged by the restaurant"
# The discounts seen on real summaries: Zomato Gold's delivery, the restaurant's own offer, and a
# coupon with its code. One of these with an amount that is added is no discount.
DISCOUNT_LABEL = re.compile(
    r"free delivery with gold|restaurant promo|coupon - \([A-Z0-9]+\)", re.IGNORECASE
)
DATETIME_FORMATS = (DatetimeFormat("%d %B %Y, %I:%M %p", Precision.MINUTE),)
