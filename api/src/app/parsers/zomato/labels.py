"""Printed labels of Zomato invoices, in one place so a layout change touches one file.

PROVISIONAL: derived from public descriptions and GST invoice rules, not validated against
real invoices (see ``docs/parsers/zomato-layout.md``). The first real invoice is expected to
be flagged ``new_fingerprint`` and sent to review.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from app.parsers.models import ChargeKind, DiscountFunder
from app.parsers.redaction import RedactionLabels
from app.parsers.timeutil import DatetimeFormat, Precision

__all__ = [
    "ADDON_PREFIX",
    "CHARGE_LABELS",
    "COMBO_COMPONENT_PREFIX",
    "CUSTOMER_BLOCK_END",
    "CUSTOMER_BLOCK_START",
    "DATETIME_FORMATS",
    "GRAND_TOTAL_LABEL",
    "INSTRUCTION_PATTERNS",
    "INVOICE_DATE_LABEL",
    "MERCHANT_CITY_LABEL",
    "MERCHANT_FSSAI_LABEL",
    "MERCHANT_GSTIN_LABEL",
    "MERCHANT_INVOICE_ANCHORS",
    "MERCHANT_NAME_LABEL",
    "MERCHANT_STATE_LABEL",
    "ORDER_ID_LABEL",
    "PARSER_FIELD_LABELS",
    "PLATFORM_FEE_ANCHORS",
    "REDACTION_LABELS",
    "TABLE_HEADER",
    "TAX_LABEL_PATTERN",
    "ZOMATO_MARKERS",
]

# Fixed labels that identify the template. They must sit OUTSIDE the customer block, so the
# layout fingerprint of the original PDF equals the fingerprint of its redacted snapshot.
MERCHANT_INVOICE_ANCHORS: tuple[str, ...] = (
    "Tax Invoice",
    "Invoice Number",
    "Invoice Date",
    "Order ID",
    "Restaurant Service",
)

# The platform-fee invoice is issued by Zomato itself; parsing it is deferred to SP2.
PLATFORM_FEE_ANCHORS: tuple[str, ...] = ("Platform Fee", "Zomato Limited")

# At least one must appear (any case) before a document is claimed as Zomato's: the generic GST
# anchors above also fit other platforms' invoices. PROVISIONAL: assumed from the e-commerce
# operator lines (Zomato name, CIN, GSTIN) said to be printed on the merchant invoice.
ZOMATO_MARKERS: tuple[str, ...] = ("Zomato",)

# --- Labels the merchant-invoice parser reads ----------------------------------------------
# All sit OUTSIDE the customer block and match no drop pattern (ruling R6a), so the redacted
# snapshot still re-parses to the same invoice.

# "Tax Invoice on behalf of <restaurant>": names the merchant, and only the merchant invoice
# carries it, so it also tells a merchant invoice apart from a platform-fee invoice.
MERCHANT_NAME_LABEL = "Tax Invoice on behalf of"
ORDER_ID_LABEL = "Order ID"
INVOICE_DATE_LABEL = "Invoice Date"
MERCHANT_CITY_LABEL = "City"
MERCHANT_STATE_LABEL = "State"
MERCHANT_GSTIN_LABEL = "GSTIN"
MERCHANT_FSSAI_LABEL = "FSSAI"
# The item table header, word for word. It is repeated at the top of every later page.
TABLE_HEADER: tuple[str, str, str, str] = ("Description", "Qty", "Rate", "Amount")
ADDON_PREFIX = "Add:"
COMBO_COMPONENT_PREFIX = "Includes:"
GRAND_TOTAL_LABEL = "Grand Total"

PARSER_FIELD_LABELS: tuple[str, ...] = (
    MERCHANT_NAME_LABEL,
    ORDER_ID_LABEL,
    INVOICE_DATE_LABEL,
    MERCHANT_CITY_LABEL,
    MERCHANT_STATE_LABEL,
    MERCHANT_GSTIN_LABEL,
    MERCHANT_FSSAI_LABEL,
    *TABLE_HEADER,
    ADDON_PREFIX,
    COMBO_COMPONENT_PREFIX,
    GRAND_TOTAL_LABEL,
    *ZOMATO_MARKERS,
)

# A customer block runs from a line starting with a start label up to (not including) the
# first line starting with an end label. Everything in between is personal data.
CUSTOMER_BLOCK_START: tuple[str, ...] = (
    "Customer Name",
    "Customer Details",
    "Bill To",
    "Delivery Address",
)
CUSTOMER_BLOCK_END: tuple[str, ...] = ("Order ID", "Invoice Number", "Description")

# Whole lines dropped wherever they appear: free-text instructions, the customer GSTIN and
# any contact detail. Known limitation: a wrapped continuation line of an instruction has no
# label of its own and survives unless it also contains a phone number or email address.
_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
# 10 digits starting 6-9, optionally written "98765 43210" or "98765-43210", optionally
# prefixed "+91", "91" or "0" (with a space or hyphen). Not part of a longer number or amount.
_INDIAN_MOBILE = r"(?<![\d.])(?:(?:\+91|0)[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d|\.\d)"
# A Zomato order ID or invoice number is 10 digits like a mobile number, so the digits that
# directly follow one of these labels are skipped. Any other number on the line still counts.
_ID_LABEL = r"\b(?:order\s*(?:id|no\.?|number|#)|invoice\s*(?:no\.?|number))[\s:.#-]*[\w/-]++"
_MOBILE_OUTSIDE_ID_LABELS = rf"^(?:{_ID_LABEL}|(?!{_ID_LABEL}).)*?{_INDIAN_MOBILE}"
INSTRUCTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    # "Instructions", "Special Instructions: ...", "Delivery Note ring bell", "Notes", ...
    # No business or tax line the parser needs starts with these words.
    re.compile(
        r"^\s*(?:(?:special|order|delivery|cooking)\s+)?(?:instructions?|notes?|requests?)\b",
        re.IGNORECASE,
    ),
    re.compile(r"^\s*customer\s+gstin\b", re.IGNORECASE),
    re.compile(r"^\s*(phone|mobile|mob\.?|contact|tel\.?|e-?mail)\b", re.IGNORECASE),
    re.compile(_MOBILE_OUTSIDE_ID_LABELS, re.IGNORECASE),
    re.compile(_EMAIL),
)

REDACTION_LABELS = RedactionLabels(
    block_start_labels=CUSTOMER_BLOCK_START,
    block_end_labels=CUSTOMER_BLOCK_END,
    line_drop_patterns=INSTRUCTION_PATTERNS,
)

# Normalised (lower-case, trimmed) printed label -> charge kind and, for discounts, who pays.
# An unknown label is never guessed: the parser flags the invoice for review instead.
_MERCHANT, _PLATFORM, _UNKNOWN = (
    DiscountFunder.MERCHANT,
    DiscountFunder.PLATFORM,
    DiscountFunder.UNKNOWN,
)
CHARGE_LABELS: Mapping[str, tuple[ChargeKind, DiscountFunder | None]] = {
    "delivery charge": (ChargeKind.DELIVERY, None),
    "delivery charges": (ChargeKind.DELIVERY, None),
    "delivery fee": (ChargeKind.DELIVERY, None),
    "platform fee": (ChargeKind.PLATFORM, None),
    "convenience fee": (ChargeKind.PLATFORM, None),
    "packaging charge": (ChargeKind.PACKAGING, None),
    "packaging charges": (ChargeKind.PACKAGING, None),
    "restaurant packaging charges": (ChargeKind.PACKAGING, None),
    "packing charges": (ChargeKind.PACKAGING, None),
    "small cart fee": (ChargeKind.SMALL_CART, None),
    "small order fee": (ChargeKind.SMALL_CART, None),
    "surge fee": (ChargeKind.SURGE, None),
    "surge charge": (ChargeKind.SURGE, None),
    "tip": (ChargeKind.TIP, None),
    "delivery partner tip": (ChargeKind.TIP, None),
    "donation": (ChargeKind.DONATION, None),
    "feeding india donation": (ChargeKind.DONATION, None),
    "restaurant discount": (ChargeKind.DISCOUNT, _MERCHANT),
    "restaurant offer": (ChargeKind.DISCOUNT, _MERCHANT),
    "zomato discount": (ChargeKind.DISCOUNT, _PLATFORM),
    "promo": (ChargeKind.DISCOUNT, _PLATFORM),
    "discount": (ChargeKind.DISCOUNT, _UNKNOWN),
    "round off": (ChargeKind.ROUND_OFF, None),
    "rounding off": (ChargeKind.ROUND_OFF, None),
}

# "CGST @ 2.5%", "SGST 9 %", "IGST@18%": captures the component and the printed rate.
TAX_LABEL_PATTERN = re.compile(
    r"(?P<component>CGST|SGST|IGST|CESS)\s*@?\s*(?P<rate>\d+(?:\.\d+)?)\s*%", re.IGNORECASE
)

# Tried in order; the first match decides the precision. Month names are English.
DATETIME_FORMATS: tuple[DatetimeFormat, ...] = (
    DatetimeFormat("%d %B %Y %I:%M %p", Precision.MINUTE),
    DatetimeFormat("%d %b %Y, %I:%M %p", Precision.MINUTE),
    DatetimeFormat("%d/%m/%Y %H:%M", Precision.MINUTE),
    DatetimeFormat("%d/%m/%Y", Precision.DATE),
    DatetimeFormat("%d-%m-%Y", Precision.DATE),
    DatetimeFormat("%d %B %Y", Precision.DATE),
)
