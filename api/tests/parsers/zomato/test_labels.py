"""Consistency checks for the Zomato label map, plus redaction and date formats."""

import pytest
from tests.fixtures.synth.generate import build_simple_pdf

from app.parsers.document import load_document
from app.parsers.fingerprint import layout_fingerprint
from app.parsers.models import ChargeKind, DiscountFunder
from app.parsers.redaction import has_block_start, redact_document
from app.parsers.timeutil import Precision, parse_ist_datetime
from app.parsers.zomato import labels

# The real merchant-page order: owner name, restaurant, customer block, place of supply.
INVOICE_LINES = [
    "Tax Invoice on behalf of -",
    "Legal Entity Name: Test Person",
    "Restaurant Name: Sample Diner",
    "Invoice Date: 05/12/2026",
    "Customer Name: Test Guest",
    "Delivery Address: 1 Example Road,",
    "Sample City, near Gate 2",
    "Customer GSTIN: 00TESTX0000X0Z0",
    "State name and Place of Supply: Rajasthan (8)",
    "HSN Code: 996331",
    "Instructions: no onions please",
    "1 x Dum Biryani 250 0.00 250.00",
    "Item(s) Total 250.00",
    "Amount of INR 262.50 settled digitally against Order ID 8123456789 dated 2026-12-05.",
]
# The real platform-page order: the block runs from "Customer Details" to "Service Details".
PLATFORM_LINES = [
    "Customer Details",
    "Name: Test Guest",
    "Delivery Address: 1 Example Road,",
    "Sample City",
    "Service Details",
    "Sr.No Particulars Taxable Amount CGST SGST Total",
    "Amount of 14.16 settled through digital mode against Order id 8123456789 dated 2026-12-05.",
]


def test_anchor_sets_are_non_empty_and_free_of_blanks() -> None:
    for anchors in (labels.MERCHANT_ANCHORS, labels.PLATFORM_ANCHORS, labels.ZOMATO_MARKERS):
        assert anchors
        assert all(anchor.strip() == anchor and anchor for anchor in anchors)


@pytest.mark.parametrize("anchor", labels.LAYOUT_ANCHORS)
def test_anchors_are_outside_the_customer_block(anchor: str) -> None:
    """Anchors inside the block would vanish on redaction and change the fingerprint."""
    assert not any(anchor.startswith(start) for start in labels.CUSTOMER_BLOCK_START)
    assert not any(pattern.search(anchor) for pattern in labels.INSTRUCTION_PATTERNS)


@pytest.mark.parametrize("label", labels.PARSER_FIELD_LABELS)
def test_parser_field_labels_survive_redaction(label: str) -> None:
    """Ruling R6a: every label the parser reads must be outside the redacted lines."""
    assert not any(label.casefold().startswith(s.casefold()) for s in labels.CUSTOMER_BLOCK_START)
    assert not any(pattern.search(label) for pattern in labels.INSTRUCTION_PATTERNS)


@pytest.mark.parametrize("label", labels.CUSTOMER_BLOCK_START)
def test_block_start_labels_match_no_drop_pattern(label: str) -> None:
    """The label-only stub left by redaction must itself survive redaction."""
    assert not any(pattern.search(label) for pattern in labels.INSTRUCTION_PATTERNS)


def test_charge_labels_are_lower_case_and_valid() -> None:
    for label, (kind, funder) in labels.CHARGE_LABELS.items():
        assert label == label.strip().lower()
        assert isinstance(kind, ChargeKind)
        assert funder is None or isinstance(funder, DiscountFunder)
        # Discounts always name a funder; nothing else may.
        assert (kind is ChargeKind.DISCOUNT) == (funder is not None)


def test_taxes_and_discounts_are_not_in_the_charge_map() -> None:
    """Taxes and the discount come from their own table columns, never from a row label."""
    kinds = {kind for kind, _ in labels.CHARGE_LABELS.values()}
    assert ChargeKind.TAX not in kinds
    assert ChargeKind.DISCOUNT not in kinds


@pytest.mark.parametrize(
    ("text", "quantity", "name"),
    [("1 x Kulfi (Large)", "1", "Kulfi (Large)"), ("12 x Naan", "12", "Naan")],
)
def test_item_line_pattern(text: str, quantity: str, name: str) -> None:
    match = labels.ITEM_LINE_PATTERN.fullmatch(text)
    assert match is not None
    assert (match["quantity"], match["name"]) == (quantity, name)


@pytest.mark.parametrize("text", ["Item(s) Total", "x Naan", "2x Naan", "Only special"])
def test_item_line_pattern_needs_quantity_x_name(text: str) -> None:
    assert labels.ITEM_LINE_PATTERN.fullmatch(text) is None


@pytest.mark.parametrize(
    ("line", "amount", "order_id"),
    [
        (INVOICE_LINES[-1], "262.50", "8123456789"),
        (PLATFORM_LINES[-1], "14.16", "8123456789"),
        (
            "Amount of ₹17.70 settled through digital mode/payment received against Order id "
            "8123456789 dated 2026-12-05.",
            "₹17.70",
            "8123456789",
        ),
    ],
)
def test_settled_pattern(line: str, amount: str, order_id: str) -> None:
    match = labels.SETTLED_PATTERN.fullmatch(line)
    assert match is not None
    assert (match["amount"], match["order_id"], match["date"]) == (amount, order_id, "2026-12-05")


@pytest.mark.parametrize(
    ("text", "expected", "precision"),
    [
        ("2026-12-05", "2026-12-05T00:00:00+05:30", Precision.DATE),
        ("05/12/2026", "2026-12-05T00:00:00+05:30", Precision.DATE),
    ],
)
def test_datetime_formats(text: str, expected: str, precision: Precision) -> None:
    parsed, found = parse_ist_datetime(text, formats=labels.DATETIME_FORMATS)
    assert (parsed.isoformat(), found) == (expected, precision)


@pytest.mark.parametrize("lines", [INVOICE_LINES, PLATFORM_LINES], ids=["merchant", "platform"])
def test_redaction_drops_customer_block_and_instructions_only(lines: list[str]) -> None:
    doc = load_document(build_simple_pdf(lines))
    assert has_block_start(doc, labels.REDACTION_LABELS)
    kept = redact_document(doc, labels.REDACTION_LABELS).text
    for personal in ("Test Person", "Test Guest", "Example Road", "Sample City", "00TESTX"):
        assert personal not in kept
    assert "no onions" not in kept
    # The order ID (10 digits starting with 8, like a mobile number) must survive.
    assert "Order ID 8123456789" in kept or "Order id 8123456789" in kept
    for business in ("State name", "Service Details", "Restaurant Name", "Dum Biryani"):
        assert business in kept or business not in "\n".join(lines)


def test_fingerprint_survives_redaction() -> None:
    doc = load_document(build_simple_pdf([*INVOICE_LINES, *PLATFORM_LINES]))
    redacted = redact_document(doc, labels.REDACTION_LABELS)
    anchors = labels.LAYOUT_ANCHORS
    assert layout_fingerprint(doc, anchors) == layout_fingerprint(redacted, anchors)


def redact_lines(lines: list[str]) -> str:
    return redact_document(load_document(build_simple_pdf(lines)), labels.REDACTION_LABELS).text


@pytest.mark.parametrize(
    "start", ["CUSTOMER NAME: Ravi K", "customer name: Ravi K", "CUSTOMER DETAILS", "NAME: Ravi K"]
)
def test_customer_block_labels_are_case_insensitive(start: str) -> None:
    kept = redact_lines(["Tax Invoice", start, "Ravi K", "Flat 4 Sample Road", "HSN Code: 1"])
    assert "Ravi" not in kept
    assert "Sample Road" not in kept
    assert "HSN Code: 1" in kept


@pytest.mark.parametrize(
    "line",
    [
        "Phone: 98765 43210",
        "MOBILE 9876543210",
        "Contact us 011-1234",
        "E-mail: a@b.co",
        "Tel. 0141 123",
        "Reach me on +91 9876543210 today",
        "write to someone@example.com",
        "Order Instructions: leave at door",
        "Delivery Note - ring twice",
        "COOKING REQUEST: less spicy",
        "Notes: none",
        "Instructions leave at door",
        "Special Instructions leave gate open",
        "Special Instructions",
        "Instructions",
        "Delivery Note ring",
        "Notes",
        "Order placed by Ravi 9876543210",
        "Invoice sent to 98765 43210",
        "Order No 9876543210 Ravi 9123456789",
        "Ph 9876543210 order",
        "Call 98765 43210",
        "Call +91 98765 43210",
        "Call 98765-43210",
        "Call 09876543210",
        "Legal Entity Name: Ravi K",
        "LEGAL ENTITY NAME: Ravi K",
    ],
)
def test_contact_and_instruction_lines_are_dropped_outside_the_block(line: str) -> None:
    kept = redact_lines(["Tax Invoice", line, "Dum Biryani 1 250.00"])
    assert line not in kept
    assert "Dum Biryani" in kept


@pytest.mark.parametrize(
    "line",
    [
        "Total 9876.00",
        "Restaurant GSTIN: 07AABCU9603R1ZX",
        "FSSAI Lic No: 12345678901234",
        "Order ID: 6318954358",
        "Invoice Number: 9876543210",
        "Total 1234567890.00",
        "Total 9876543210.00",
        "FSSAI Lic No: 91234567890123",
        "Order No 9876543210",
        "Order Number: 6318954358",
        "Order # 7123456789",
        "Invoice No 9876543210",
        "CGST @ 2.5% 12.50",
        "Delivery charge 20.00",
        "Restaurant FSSAI: 81234567890123",
        "Amount of INR 151.20 settled digitally against Order ID 8123456789 dated 2026-12-05.",
        "Amount of 14.16 settled through digital mode/payment received against Order id "
        "8123456789 dated 2026-12-05.",
        "1 x Kulfi 240 96.00 144.00 2.50% 3.60 2.50% 3.60 151.20",
    ],
)
def test_business_lines_are_not_dropped(line: str) -> None:
    assert line in redact_lines(["Tax Invoice", line])
