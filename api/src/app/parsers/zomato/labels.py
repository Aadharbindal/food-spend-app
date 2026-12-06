"""Printed labels of Zomato invoices, in one place so a layout change touches one file.

Derived from 5 real invoices (one city, two months: Oct-Nov 2026); see
``docs/parsers/zomato-layout.md``. One PDF holds two tax invoices for one order: the merchant
invoice Eternal issues "on behalf of" the restaurant, then Eternal's own platform-fee invoice.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from app.parsers.models import ChargeKind
from app.parsers.redaction import RedactionLabels
from app.parsers.timeutil import DatetimeFormat, Precision

__all__ = [
    "CHARGE_LABELS",
    "CUSTOMER_BLOCK_END",
    "CUSTOMER_BLOCK_START",
    "DATETIME_FORMATS",
    "DISCOUNT_LABEL",
    "HEADER_LINE_PATTERNS",
    "INSTRUCTION_PATTERNS",
    "INVOICE_DATE_LABEL",
    "ITEMS_TOTAL_LABEL",
    "ITEM_LINE_PATTERN",
    "LAYOUT_ANCHORS",
    "MERCHANT_ANCHORS",
    "MERCHANT_TABLE_HEADER",
    "MERCHANT_TAX_LABELS",
    "MERCHANT_TOTAL_LABEL",
    "PARSER_FIELD_LABELS",
    "PLATFORM_ANCHORS",
    "PLATFORM_TABLE_HEADER",
    "PLATFORM_TAX_LABELS",
    "PLATFORM_TOTAL_LABEL",
    "REDACTION_LABELS",
    "RESTAURANT_FSSAI_LABEL",
    "RESTAURANT_GSTIN_LABEL",
    "RESTAURANT_NAME_LABEL",
    "SETTLED_PATTERN",
    "UNREGISTERED_GSTIN",
    "ZOMATO_MARKERS",
]

# --- Tables --------------------------------------------------------------------------------
# Each table header, word for word as extracted. Its words also give the column x positions.
MERCHANT_TABLE_HEADER = (
    "Particulars Gross value Discount Net value CGST (Rate) CGST (INR) SGST (Rate) SGST (INR) Total"
)
PLATFORM_TABLE_HEADER = "Sr.No Particulars Taxable Amount CGST SGST Total"
# Labels of the merchant table's summary rows: items subtotal, then the whole merchant invoice.
ITEMS_TOTAL_LABEL = "Item(s) Total"
MERCHANT_TOTAL_LABEL = "Total Value"
PLATFORM_TOTAL_LABEL = "Total"
# Tax columns in printed order, as the label kept on each tax charge (the printed header).
MERCHANT_TAX_LABELS = ("CGST (INR)", "SGST (INR)")
PLATFORM_TAX_LABELS = ("CGST", "SGST")
# The merchant table's per-row discount column; the parser emits one charge with this label.
DISCOUNT_LABEL = "Discount"
# An item row starts "<quantity> x <name>", e.g. "2 x Butter Naan". A fractional or zero
# quantity still starts a row (so it cannot be glued to the item above), but the table reader
# rejects it: only whole quantities of at least 1 were seen.
ITEM_LINE_PATTERN = re.compile(r"(?P<quantity>\d+(?:\.\d+)?)\s+x\s+(?P<name>\S.*)")

# --- Header fields (all outside the customer block, ruling R6a) -----------------------------
RESTAURANT_NAME_LABEL = "Restaurant Name"
RESTAURANT_GSTIN_LABEL = "Restaurant GSTIN"
RESTAURANT_FSSAI_LABEL = "Restaurant FSSAI"
INVOICE_DATE_LABEL = "Invoice Date"
# What a restaurant without GST registration prints in place of its GSTIN.
UNREGISTERED_GSTIN = "UNREGISTERED"
# "Amount of INR 151.20 settled digitally against Order ID 8000000001 dated 2026-12-05." (merchant)
# "Amount of 14.16 settled through digital mode/payment received against Order id 8000000001
# dated 2026-12-05." (platform; the ₹ sign is usually extracted as a line of its own, sometimes
# inline as "₹14.16"). The only place the order ID is printed.
SETTLED_PATTERN = re.compile(
    r"Amount of\s+(?:INR\s+)?(?P<amount>\S+)\s+settled\b.*?\bagainst Order ID\s+"
    r"(?P<order_id>\d+)\s+dated\s+(?P<date>\d{4}-\d{2}-\d{2})\.?",
    re.IGNORECASE,
)

PARSER_FIELD_LABELS: tuple[str, ...] = (
    MERCHANT_TABLE_HEADER,
    PLATFORM_TABLE_HEADER,
    ITEMS_TOTAL_LABEL,
    MERCHANT_TOTAL_LABEL,
    PLATFORM_TOTAL_LABEL,
    RESTAURANT_NAME_LABEL,
    RESTAURANT_GSTIN_LABEL,
    RESTAURANT_FSSAI_LABEL,
    INVOICE_DATE_LABEL,
    "Amount of",
)

# --- Detection and fingerprint ---------------------------------------------------------------
# At least one must appear (any case) before a document is claimed as Zomato's. Both are printed
# on every page of all 5 samples ("ETERNAL LIMITED (FORMERLY KNOWN AS ZOMATO LIMITED)"). The
# bare word "Eternal" is not enough: a restaurant could be called that on another platform.
ZOMATO_MARKERS: tuple[str, ...] = ("ZOMATO LIMITED", "ETERNAL LIMITED")
# Fixed labels that identify each part. They sit OUTSIDE the customer block, so the layout
# fingerprint of the original PDF equals the fingerprint of its redacted snapshot (ruling R6a).
MERCHANT_ANCHORS: tuple[str, ...] = (
    "Tax Invoice on behalf of",
    RESTAURANT_NAME_LABEL,
    MERCHANT_TABLE_HEADER,
    ITEMS_TOTAL_LABEL,
    MERCHANT_TOTAL_LABEL,
)
PLATFORM_ANCHORS: tuple[str, ...] = (PLATFORM_TABLE_HEADER, "Service Details")
LAYOUT_ANCHORS: tuple[str, ...] = (*MERCHANT_ANCHORS, *PLATFORM_ANCHORS)

# --- Redaction -----------------------------------------------------------------------------
# A customer block runs from a line starting with a start label up to the first line starting
# with an end label; both become label-only stubs. Merchant page: "Customer Name:" ..
# "Delivery Address:" (may wrap) .. "State name and Place of Supply" (the customer's state).
# Platform page: "Customer Details", "Name: .. GSTIN: UNREGISTERED", "Delivery Address: ..
# Place of Supply: ..", then "Service Details". Every part (page with a table) must open a block
# above its table, or the invoice is flagged and no snapshot is kept.
CUSTOMER_BLOCK_START: tuple[str, ...] = (
    "Customer Name",
    "Customer Details",
    "Delivery Address",
    "Name:",
)
# "HSN Code" closes the merchant block even if the place-of-supply line is ever missing.
CUSTOMER_BLOCK_END: tuple[str, ...] = (
    "State name and Place of Supply",
    "HSN Code",
    "Service Details",
)

# The header allow-list: above each table only these lines survive (whole line, any case),
# besides the block stubs. Everything else there is dropped unread: the restaurant owner's
# "Legal Entity Name" and its wrapped lines, the operator's address and contact lines, and any
# customer line whose label drifted. Values are constrained where the layout allows it, so a
# customer label printed on the same line ("Invoice Date: .. Customer Name: ..") makes the line
# fail and be dropped. The two free-text fields also refuse customer words; such a line is
# dropped too, and a dropped restaurant name is flagged as a missing field by the parser.
_NO_CUSTOMER_WORDS = (
    r"(?!.*\b(?:customer|recipient|buyer|consignee|bill(?:ed)?\s+to|ship(?:ped)?\s+to"
    r"|deliver(?:y|ed)?\s+(?:to|address)|name\s*:))"
)
HEADER_LINE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"Tax Invoice",
        r"ORIGINAL FOR RECIPIENT",
        r"Tax Invoice on behalf of -",
        r"ETERNAL LIMITED \(FORMERLY KNOWN AS ZOMATO LIMITED\)",
        rf"Restaurant Name:\s*{_NO_CUSTOMER_WORDS}\S.*",
        rf"Restaurant Address:\s*{_NO_CUSTOMER_WORDS}\S.*",
        r"Restaurant GSTIN:\s*(?:[0-9A-Z]{15}|UNREGISTERED)",
        r"Restaurant FSSAI:\s*\d{14}",
        r"Invoice No\.?:\s*[0-9A-Z/-]+",
        r"Invoice Date:\s*(?:\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})",
    )
)

# Whole lines dropped wherever they appear: free-text instructions, the restaurant owner's
# personal name ("Legal Entity Name", dropped for data minimisation), the customer GSTIN and any
# contact detail. Below the tables this is the only filter (the allow-list covers the header).
_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
# 10 digits starting 6-9, optionally written "98765 43210" or "98765-43210", optionally
# prefixed "+91", "91" or "0" (with a space or hyphen). Not part of a longer number or amount.
_INDIAN_MOBILE = r"(?<![\d.])(?:(?:\+?91|0)[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d|\.\d)"
# A Zomato order ID is 10 digits starting with 8, exactly like a mobile number. Only the exact
# printed form is exempt: "against Order ID 8000000001" in the settled sentence (any case), and
# an invoice number that contains a letter ("Invoice No.: 26ABCD0001"). "Order No 98765...",
# "Order #...", "Order ID 98765 43210" and the like are not the printed form and are dropped.
_ID_LABEL = (
    r"\bagainst\s+order\s+id\s+\d{10}(?!\d)"
    r"|\binvoice\s+no\.?\s*:?\s*(?=[\w/-]*[a-z])[\w/-]++"
)
_MOBILE_OUTSIDE_ID_LABELS = rf"^(?:{_ID_LABEL}|(?!{_ID_LABEL}).)*?{_INDIAN_MOBILE}"
INSTRUCTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    # "Instructions", "Special Instructions: ...", "Delivery Note ring bell", "Notes", ...
    # No business or tax line the parser needs starts with these words.
    re.compile(
        r"^\s*(?:(?:special|order|delivery|cooking)\s+)?(?:instructions?|notes?|requests?)\b",
        re.IGNORECASE,
    ),
    re.compile(r"^\s*legal\s+entity\s+name\b", re.IGNORECASE),
    re.compile(r"^\s*customer\s+gstin\b", re.IGNORECASE),
    re.compile(r"^\s*(phone|mobile|mob\.?|contact|tel\.?|e-?mail)\b", re.IGNORECASE),
    re.compile(_MOBILE_OUTSIDE_ID_LABELS, re.IGNORECASE),
    re.compile(_EMAIL),
)

REDACTION_LABELS = RedactionLabels(
    block_start_labels=CUSTOMER_BLOCK_START,
    block_end_labels=CUSTOMER_BLOCK_END,
    line_drop_patterns=INSTRUCTION_PATTERNS,
    table_headers=(MERCHANT_TABLE_HEADER, PLATFORM_TABLE_HEADER),
    header_line_patterns=HEADER_LINE_PATTERNS,
)

# --- Charges -------------------------------------------------------------------------------
# Normalised (lower-case, single-spaced) printed label -> charge kind. Labels of wrapped rows are
# joined with single spaces before the lookup. Only labels seen in the real samples are mapped
# (ruling R15): any other label, even a plausible one like "Delivery charge" or a tip, is kept as
# ``other`` and flags the invoice for review until a real invoice shows where and how it prints.
_PACKAGING_NOTE = "(this is decided & charged by the restaurant)"
CHARGE_LABELS: Mapping[str, ChargeKind] = {
    f"restaurant packaging charge {_PACKAGING_NOTE}": ChargeKind.PACKAGING,  # merchant table
    "platform fee": ChargeKind.PLATFORM,  # platform table
    "pay on delivery fee": ChargeKind.PAYMENT_FEE,  # platform table
}

# Tried in order; the first match decides the precision. The merchant page prints
# "Invoice Date: 05/12/2026"; the settled sentence and the platform page print "2026-12-05".
DATETIME_FORMATS: tuple[DatetimeFormat, ...] = (
    DatetimeFormat("%Y-%m-%d", Precision.DATE),
    DatetimeFormat("%d/%m/%Y", Precision.DATE),
)
