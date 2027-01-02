"""Printed labels of Swiggy's bills, in one place so a layout change touches one file.

From 21 real bills (18 of Toing orders, 3 of a Swiggy one); see
``docs/parsers/swiggy-layout.md``. Labels are as they read once the page is arranged
(``columns.arrange``).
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
from app.parsers.gst import GSTIN_PATTERN
from app.parsers.logos import SWIGGY, TOING, logo_line
from app.parsers.models import ChargeKind, TaxComponent
from app.parsers.redaction import AllowList, HeaderField, TableEnd
from app.parsers.timeutil import DatetimeFormat, Precision

ORDER_ID_LABEL = "Order ID"
DATE_LABEL = "Date of Invoice"
RESTAURANT_NAME_LABEL = "Restaurant Name"
RESTAURANT_GSTIN_LABEL = "Restaurant GSTIN"
RESTAURANT_FSSAI_LABEL = "Restaurant FSSAI License"
ADDRESS_LABEL = "Address"
# Not printed: what ``columns.arrange`` leaves of the restaurant's address.
RESTAURANT_CITY_LABEL = "Restaurant City"
DELIVERY_PARTNER_LABEL = "Delivery Partner Name"
NO_GSTIN = "-"

TABLE_HEADER = (
    "Sr No Description Unit Of Measure Quantity Unit Price Amount(Rs.) Discount "
    "Net Assessable Value(Rs.)"
)
# The fee bill's header is printed on three lines.
FEE_TABLE_HEADER = "Sr Unit Of Unit Price (Incl of Amount Net Amount (Incl of Net Assessable Value"
FEE_TABLE_HEADER_BELOW = (
    "Description HSN Quantity Discount",
    "No Measure GST) (Rs.) GST) (Rs.)",
)
TABLE_HEADERS = (TABLE_HEADER, FEE_TABLE_HEADER)
UNIT = "OTH"
SUBTOTAL_LABEL = "Subtotal"
TAXES_LABEL = "Taxes Rate"
TOTAL_TAXES_LABEL = "Total taxes"
INVOICE_TOTAL_LABEL = "Invoice Total"
DISCOUNT_LABEL = "Discount"
TAX_LABELS: Mapping[str, TaxComponent] = {
    "IGST": TaxComponent.IGST,
    "CGST": TaxComponent.CGST,
    "SGST/UTGST": TaxComponent.SGST,
    "State CESS": TaxComponent.CESS,
}

# Lower-case printed label -> charge kind. Any other row of a delivery or fee bill, and any row of
# a food bill that reads like a charge, is ``other`` and flags the bill for review.
CHARGE_LABELS: Mapping[str, ChargeKind] = {
    "order packing charges": ChargeKind.PACKAGING,
    "delivery fee": ChargeKind.DELIVERY,
    "quick mode fee": ChargeKind.QUICK_MODE,
    "platform fee": ChargeKind.PLATFORM,
}
LOOKS_LIKE_A_CHARGE = re.compile(r"\b(?:charges?|fees?)$", re.IGNORECASE)
# The fee bill prints the order ID only in its row: "Quick Mode Fee for Order (<id>)".
FEE_ROW = re.compile(r"(?P<label>\S.*?) for Order \((?P<order_id>\d{15})\)")

TOING_LOGO = logo_line(TOING)
SWIGGY_LOGO = logo_line(SWIGGY)
# One of them is on every bill; the snapshot keeps them, so it is recognised too.
ISSUED_BY = "Invoice issued by Swiggy Limited"
INVOICE_FROM = "Invoice From: Swiggy Limited"
# The logo is part of the layout: a food or fee bill has Toing's or none.
FINGERPRINT_ANCHORS = (
    TOING_LOGO,
    SWIGGY_LOGO,
    RESTAURANT_NAME_LABEL,
    RESTAURANT_FSSAI_LABEL,
    DELIVERY_PARTNER_LABEL,
    *TABLE_HEADERS,
    SUBTOTAL_LABEL,
    INVOICE_TOTAL_LABEL,
)

# Two people's data: the customer's name and address, and the delivery partner's name.
PERSON_BLOCK_START = (
    "Invoice To",
    "Legal Name",
    "Customer Address",
    DELIVERY_PARTNER_LABEL,
)
PERSON_BLOCK_END = ("GSTIN", ORDER_ID_LABEL, "Category", "Delivery Partner GSTIN")
ALLOW_LIST = AllowList(
    table_headers=TABLE_HEADERS,
    table_ends=(TableEnd(INVOICE_TOTAL_LABEL, 1),),
    header_lines=(
        re.compile(rf"{re.escape(TOING_LOGO)}|{re.escape(SWIGGY_LOGO)}"),
        re.compile(rf"{ISSUED_BY} \(formerly", re.IGNORECASE),
        re.compile(
            rf"{INVOICE_FROM} \(formerly known as Swiggy Private Limited and Bundl "
            r"Technologies Private Limited\)",
            re.IGNORECASE,
        ),
    ),
    header_fields=(
        HeaderField(ORDER_ID_LABEL, re.compile(r"\d{15}")),
        HeaderField(DATE_LABEL, re.compile(r"\d{2}-\d{2}-\d{4}")),
        HeaderField(
            RESTAURANT_NAME_LABEL,
            re.compile(NO_CUSTOMER_WORDS + ONE_CELL, re.IGNORECASE),
            free_text=True,
        ),
        HeaderField(RESTAURANT_GSTIN_LABEL, re.compile(rf"{GSTIN_PATTERN.pattern}|{NO_GSTIN}")),
        HeaderField(RESTAURANT_FSSAI_LABEL, re.compile(r"\d{14}")),
        HeaderField(
            RESTAURANT_CITY_LABEL,
            re.compile(NO_CUSTOMER_WORDS + r"[a-z]{2,30}(?: [a-z]{2,30}){0,2}", re.IGNORECASE),
            last_part=True,
        ),
    ),
    # Nothing under the totals row is needed, so nothing there is kept.
    footer_lines=(),
    customer_name_labels=("Invoice To:", "Legal Name:", f"{DELIVERY_PARTNER_LABEL}:"),
    known_header_labels=("State", "Place of Supply"),
    # The columns are apart already; ``columns`` marks a gap inside a value.
    max_word_gap_pt=float("inf"),
)
# Dropped wherever they are, also inside the table.
INSTRUCTION_PATTERNS = (
    INSTRUCTION_LINE,
    CONTACT_LINE,
    re.compile(INDIAN_MOBILE),
    EMAIL,
)
# The real bills' producer, and the synthetic fixtures'.
KNOWN_PRODUCERS = frozenset({"openhtmltopdf.com", "synthetic-generator"})
DATETIME_FORMATS = (DatetimeFormat("%d-%m-%Y", Precision.DATE),)
