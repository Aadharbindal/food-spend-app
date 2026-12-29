"""Printed labels of Zomato invoices, in one place so a layout change touches one file.

Derived from two batches of real invoices (5, then 73 of another user); see
``docs/parsers/zomato-layout.md``. One PDF holds two tax invoices for one order: the merchant
invoice Eternal issues "on behalf of" the restaurant, then Eternal's own platform-fee invoice.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from app.parsers.gst import GSTIN_PATTERN
from app.parsers.models import ChargeKind
from app.parsers.money import PRINTED_AMOUNT, PRINTED_UNROUNDED_AMOUNT
from app.parsers.redaction import AllowList, HeaderField, RedactionLabels, TableEnd
from app.parsers.timeutil import DatetimeFormat, Precision

__all__ = [
    "ALLOW_LIST",
    "CHARGE_LABELS",
    "CUSTOMER_BLOCK_END",
    "CUSTOMER_BLOCK_START",
    "CUSTOMER_NAME_LABELS",
    "DATETIME_FORMATS",
    "DISCOUNT_LABEL",
    "FINGERPRINT_ANCHORS",
    "FIXED_FOOTER_LINE_PATTERNS",
    "FOOTER_LINE_PATTERNS",
    "HEADER_FIELDS",
    "HEADER_LINE_PATTERNS",
    "INSTRUCTION_PATTERNS",
    "INSTRUCTION_WORDS",
    "INVOICE_DATE_LABEL",
    "INVOICE_NO_LABEL",
    "KNOWN_HEADER_LABELS",
    "ITEMS_TOTAL_LABEL",
    "ITEM_LINE_PATTERN",
    "LAYOUT_ANCHORS",
    "MERCHANT_ANCHORS",
    "MERCHANT_TABLE_HEADER",
    "MERCHANT_TABLE_HEADERS",
    "MERCHANT_TAX_LABELS",
    "MERCHANT_TOTAL_LABEL",
    "PARSER_FIELD_LABELS",
    "PLATFORM_ANCHORS",
    "PLATFORM_TABLE_HEADER",
    "PLATFORM_TAX_LABELS",
    "PLATFORM_TOTAL_LABEL",
    "REDACTION_LABELS",
    "RESTAURANT_ADDRESS_LABEL",
    "RESTAURANT_FSSAI_LABEL",
    "RESTAURANT_GSTIN_LABEL",
    "RESTAURANT_NAME_LABEL",
    "SETTLED_PATTERN",
    "WRAPPED_MERCHANT_TABLE_HEADER",
    "WRAPPED_MERCHANT_TABLE_HEADER_BELOW",
    "TOTALS_ROW_AMOUNTS",
    "UNREGISTERED_GSTIN",
    "ZOMATO_MARKERS",
]

# --- Tables --------------------------------------------------------------------------------
# Each table header, word for word as extracted. Its words also give the column x positions.
MERCHANT_TABLE_HEADER = (
    "Particulars Gross value Discount Net value CGST (Rate) CGST (INR) SGST (Rate) SGST (INR) Total"
)
# The same header with its four tax titles wrapped (4 of 73 invoices): "CGST CGST SGST SGST" is a
# line above it (dropped as an unknown header line) and "(Rate) (INR) (Rate) (INR)" the line
# below it, which must be there. The columns, and so the numbers of every row, are the same.
WRAPPED_MERCHANT_TABLE_HEADER = "Particulars Gross value Discount Net value Total"
WRAPPED_MERCHANT_TABLE_HEADER_BELOW = "(Rate) (INR) (Rate) (INR)"
MERCHANT_TABLE_HEADERS = (MERCHANT_TABLE_HEADER, WRAPPED_MERCHANT_TABLE_HEADER)
PLATFORM_TABLE_HEADER = "Sr.No Particulars Taxable Amount CGST SGST Total"
# Labels of the merchant table's summary rows: items subtotal, then the whole merchant invoice.
ITEMS_TOTAL_LABEL = "Item(s) Total"
MERCHANT_TOTAL_LABEL = "Total Value"
PLATFORM_TOTAL_LABEL = "Total"
# Both totals rows ("Total Value", "Total") print 4 amounts, each with paise: net (or taxable)
# amount, CGST, SGST, total. So does every real totals row; only that shape ends a table. The
# platform Total alone may be printed unrounded, with a third decimal (63 of 73: "17.582").
TOTALS_ROW_AMOUNTS = 4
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
RESTAURANT_ADDRESS_LABEL = "Restaurant Address"
RESTAURANT_GSTIN_LABEL = "Restaurant GSTIN"
RESTAURANT_FSSAI_LABEL = "Restaurant FSSAI"
INVOICE_DATE_LABEL = "Invoice Date"
INVOICE_NO_LABEL = "Invoice No"  # printed "Invoice No.:" (merchant) and "Invoice No:" (platform)
# What a restaurant without GST registration prints in place of its GSTIN.
UNREGISTERED_GSTIN = "UNREGISTERED"
# "Amount of INR 151.20 settled digitally against Order ID 8000000001 dated 2026-12-05." (merchant)
# "Amount of 14.16 settled through digital mode/payment received against Order id 8000000001
# dated 2026-12-05." (platform; the ₹ sign is usually extracted as a line of its own, sometimes
# inline as "₹14.16"). The only place the order ID is printed.
# The two printed wordings exactly (any case), with an amount-shaped amount, so no free text can
# ride along in the footer.
SETTLED_PATTERN = re.compile(
    rf"Amount of (?:INR )?(?P<amount>₹?(?:{PRINTED_UNROUNDED_AMOUNT}|{PRINTED_AMOUNT})) settled "
    r"(?:digitally|through digital mode/payment received) against Order ID "
    r"(?:(?P<order_id>\d+) dated (?P<date>\d{4}-\d{2}-\d{2})\."
    r"|\((?P<bracketed_order_id>\d+)\) dated \((?P<bracketed_date>\d{4}-\d{2}-\d{2})\))",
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
# What the layout fingerprint is taken over: a wrapped table header is a layout of its own.
FINGERPRINT_ANCHORS: tuple[str, ...] = (*LAYOUT_ANCHORS, WRAPPED_MERCHANT_TABLE_HEADER)

# --- Redaction -----------------------------------------------------------------------------
# A customer block runs from a line starting with a start label up to the first line starting
# with an end label; both become label-only stubs. Merchant page: "Customer Name:" ..
# "Delivery Address:" (may wrap) .. "State name and Place of Supply" (the customer's state).
# Platform page: "Customer Details", "Name: .. GSTIN: UNREGISTERED", "Delivery Address: ..
# Place of Supply: ..", then "Service Details". Every page must be a complete part (its table
# header, a block opened above it, its totals row), or the invoice is flagged and no snapshot is
# kept.
CUSTOMER_BLOCK_START: tuple[str, ...] = (
    "Customer Name",
    "Customer Details",
    "Delivery Address",
    "Name:",
)
# The labels whose value is the customer's own name (merchant and platform page).
CUSTOMER_NAME_LABELS: tuple[str, ...] = ("Customer Name", "Name:")
# "HSN Code" closes the merchant block even if the place-of-supply line is ever missing.
CUSTOMER_BLOCK_END: tuple[str, ...] = (
    "State name and Place of Supply",
    "HSN Code",
    "Service Details",
)

# --- Allow-lists (see ``AllowList``): outside the tables only these lines survive ------------
# Everything else there is dropped unread: the restaurant owner's "Legal Entity Name" and its
# wrapped lines, the restaurant address but for its city, the operator's address and
# contact lines, and any customer line whose label drifted, above or below a table. Values are
# constrained as tightly as the samples allow, and a line that reads as two columns (a word gap
# over 10 pt; the widest real gap above the tables is 3.3 pt) never survives.
#
# Header, fixed lines (whole line, any case):
HEADER_LINE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"Tax Invoice",
        r"ORIGINAL FOR RECIPIENT",
        r"Tax Invoice on behalf of -",
        r"ETERNAL LIMITED \(FORMERLY KNOWN AS ZOMATO LIMITED\)",
    )
)
# The restaurant name is free text, so it is held to one cell: words joined by single spaces,
# no colon (no second "Label:" on the line), and, as a last guard only, no customer words. As a
# free-text field it is also stubbed when it shares a word with the customer's name or wraps
# (see ``HeaderField``). A customer name joined at normal word spacing that shares no word with
# the printed customer name still cannot be told from a longer restaurant name by text rules;
# the schema therefore never publishes a name before several users report it (spec, merchants).
_NO_CUSTOMER_WORDS = (
    r"(?!.*\b(?:customer|recipient|buyer|consignee|bill(?:ed)?\s+to|ship(?:ped)?\s+to"
    r"|deliver(?:y|ed)?\s+(?:to|address)|ordered\s+by|contact|user)\b)"
)
_ONE_CELL = r"[^\s:]+(?: [^\s:]+)*"
# Header fields (only those the parser reads; the invoice number is not one of them, so its
# line is dropped rather than kept as a one-word slot). A field printed with a value that does
# not fit (or on a two-column line) is kept as a label-only stub, which the parser flags as a
# missing field. Formats are matched case-sensitively where the format is (a GSTIN is upper
# case, exactly as ``app.parsers.gst`` reads it); labels match in any case.
HEADER_FIELDS: tuple[HeaderField, ...] = (
    HeaderField(
        RESTAURANT_NAME_LABEL,
        re.compile(_NO_CUSTOMER_WORDS + _ONE_CELL, re.IGNORECASE),
        free_text=True,
    ),
    HeaderField(
        # Blank on 9 of 73 invoices: the restaurant gave no GSTIN.
        RESTAURANT_GSTIN_LABEL,
        re.compile(rf"(?:{GSTIN_PATTERN.pattern}|{UNREGISTERED_GSTIN})?"),
    ),
    HeaderField(RESTAURANT_FSSAI_LABEL, re.compile(r"\d{14}")),
    HeaderField(
        # All 75 real food orders print it as "..., <city>". Up to three words of letters only: a
        # PIN code, a plot number or a phone number is not a city.
        RESTAURANT_ADDRESS_LABEL,
        re.compile(_NO_CUSTOMER_WORDS + r"[a-z]{2,30}(?: [a-z]{2,30}){0,2}", re.IGNORECASE),
        last_part=True,
    ),
    HeaderField(INVOICE_DATE_LABEL, re.compile(r"\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2}")),
)
# Footer (below each table's totals row): the fixed lines of the real layout. Operator
# identifiers are matched by shape, never by value; the operator's communication address is
# not kept (free text the parser never reads).
_AMOUNT_WORDS = (
    r"(?:Zero|One|Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten|Eleven|Twelve|Thirteen|Fourteen"
    r"|Fifteen|Sixteen|Seventeen|Eighteen|Nineteen|Twenty|Thirty|Forty|Fifty|Sixty|Seventy"
    r"|Eighty|Ninety|Hundred|Thousand|Lakhs?|Crores?|Rupees?|And|Paisa)"
)
# Fixed wording with only shaped slots: exempt from the word-gap rule (see ``AllowList``). Real
# platform settled lines show a 7 pt gap where the rupee sign was extracted onto its own line.
FIXED_FOOTER_LINE_PATTERNS: tuple[re.Pattern[str], ...] = (
    SETTLED_PATTERN,
    re.compile(r"₹"),  # the platform settled line's rupee sign, extracted on a line of its own
)
FOOTER_LINE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(rf"Amount \(in words\): (?:{_AMOUNT_WORDS} )+Only"),
    re.compile(r"Supply attracts reverse charge : (?:No|Yes)"),
    re.compile(r"Tax is not payable on reverse charge basis"),
    re.compile(
        r"This invoice covers only those items for which Eternal issues the tax invoice on "
        r"behalf of the restaurant partner under Section 9\(5\) of the CGST Act, 2017\. For"
    ),
    re.compile(
        r"all other items, the invoice shall be issued by the restaurant partner directly\."
    ),
    re.compile(r"For ETERNAL LIMITED \(FORMERLY KNOWN AS ZOMATO LIMITED\)"),
    re.compile(r"Eternal PAN: [A-Z]{5}\d{4}[A-Z]"),
    re.compile(r"Eternal CIN: [A-Z]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}"),
    re.compile(rf"Eternal GST : {GSTIN_PATTERN.pattern}"),
    re.compile(r"Eternal FSSAI : \d{14}"),
    re.compile(r"Authori[sz]ed Signatory"),
    re.compile(
        r"For food safety complaints and grievances, click here to access the food safety "
        r"connect app of FSSAI - IoS: Food Safety Connect App , Android:"
    ),
    re.compile(r"Food Safety Connect App"),
    re.compile(
        r"Please refer to https://www\.zomato\.com/conditions for current version of full "
        r"terms and conditions which are incorporated in this invoice by reference\."
    ),
)
# Header labels besides the fields and block starts, in the real order of the merchant page:
# what a line under "Restaurant Name" may start with without being read as the name wrapping
# (on all 5 real files that line is "Restaurant Address:"). Their lines are dropped.
KNOWN_HEADER_LABELS: tuple[str, ...] = (
    INVOICE_NO_LABEL,
    "Legal Entity Name",
    "HSN Code",
    "Service Description",
)
ALLOW_LIST = AllowList(
    table_headers=(*MERCHANT_TABLE_HEADERS, PLATFORM_TABLE_HEADER),
    table_ends=(
        TableEnd(MERCHANT_TOTAL_LABEL, TOTALS_ROW_AMOUNTS),
        TableEnd(PLATFORM_TOTAL_LABEL, TOTALS_ROW_AMOUNTS, unrounded_total=True),
    ),
    header_lines=HEADER_LINE_PATTERNS,
    header_fields=HEADER_FIELDS,
    footer_lines=FOOTER_LINE_PATTERNS,
    fixed_footer_lines=FIXED_FOOTER_LINE_PATTERNS,
    customer_name_labels=CUSTOMER_NAME_LABELS,
    known_header_labels=KNOWN_HEADER_LABELS,
)

# Whole lines dropped wherever they appear: free-text instructions, the restaurant owner's
# personal name ("Legal Entity Name", dropped for data minimisation), the customer GSTIN and any
# contact detail. Inside the tables (between header and totals) this is the only filter; the
# table reader flags any line it cannot place.
_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
# 10 digits starting 6-9, optionally written "98765 43210" or "98765-43210", optionally
# prefixed "+91", "91" or "0" (with a space or hyphen). Not part of a longer number or amount.
_INDIAN_MOBILE = r"(?<![\d.])(?:(?:\+?91|0)[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d|\.\d)"
# A Zomato order ID is 10 digits starting with 8, exactly like a mobile number. Only the exact
# printed form is exempt: "against Order ID 8000000001" or "against Order id (8000000001)" in
# the settled sentence (any case), and
# an invoice number that contains a letter ("Invoice No.: 26ABCD0001"). "Order No 98765...",
# "Order #...", "Order ID 98765 43210" and the like are not the printed form and are dropped.
_ID_LABEL = (
    r"\bagainst\s+order\s+id\s+(?:\d{10}(?!\d)|\(\d{10}\))"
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

# Whole words (any case) that make a name's continuation line look like a customer's
# instruction rather than part of a dish name; see ``dish_name.looks_like_dish_name``.
INSTRUCTION_WORDS: tuple[str, ...] = (
    "please",
    "pls",
    "plz",
    "ring",
    "bell",
    "call",
    "phone",
    "gate",
    "floor",
    "flat",
    "door",
    "deliver",
    "delivery",
    "address",
    "landmark",
    "near",
    "less",
    "extra",
    "spicy",
    "no",
    "dont",
    "don't",
    "without",
    "cutlery",
    "note",
    "instruction",
    # Hinglish
    "kripya",
    "bajao",
    "bajana",
    "ghanti",
    "darwaza",
    "darwaze",
    "rakh",
    "rakhna",
    "rakhdo",
    "bhaiya",
    "mat",
)

REDACTION_LABELS = RedactionLabels(
    block_start_labels=CUSTOMER_BLOCK_START,
    block_end_labels=CUSTOMER_BLOCK_END,
    line_drop_patterns=INSTRUCTION_PATTERNS,
    allow_list=ALLOW_LIST,
    # Real samples (5 of 5) and the synthetic fixtures (tests/fixtures/synth).
    known_producers=frozenset({"GPL Ghostscript 9.55.0", "synthetic-generator"}),
)

# --- Charges -------------------------------------------------------------------------------
# Normalised (lower-case, single-spaced) printed label -> charge kind. Labels of wrapped rows are
# joined with single spaces before the lookup. Only labels seen in the real samples are mapped
# (ruling R15): any other label, even a plausible one like "Delivery charge" or a tip, is kept as
# ``other`` and flags the invoice for review until a real invoice shows where and how it prints.
_PACKAGING_NOTE = "(this is decided & charged by the restaurant)"
CHARGE_LABELS: Mapping[str, ChargeKind] = {
    f"restaurant packaging charge {_PACKAGING_NOTE}": ChargeKind.PACKAGING,  # merchant table
    "restaurant packaging charge": ChargeKind.PACKAGING,  # the same without its note
    "platform fee": ChargeKind.PLATFORM,  # platform table
    "pay on delivery fee": ChargeKind.PAYMENT_FEE,  # platform table
}

# Tried in order; the first match decides the precision. The merchant page prints
# "Invoice Date: 05/12/2026"; the settled sentence and the platform page print "2026-12-05".
DATETIME_FORMATS: tuple[DatetimeFormat, ...] = (
    DatetimeFormat("%Y-%m-%d", Precision.DATE),
    DatetimeFormat("%d/%m/%Y", Precision.DATE),
)
