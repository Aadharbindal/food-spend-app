"""Consistency checks for the Zomato label map, plus redaction and date formats."""

import pytest
from tests.fixtures.synth.generate import build_simple_pdf

from app.parsers.document import load_document
from app.parsers.fingerprint import layout_fingerprint
from app.parsers.models import ChargeKind
from app.parsers.redaction import redact_document, redaction_verified
from app.parsers.timeutil import Precision, parse_ist_datetime
from app.parsers.zomato import labels

# The real merchant-page order: owner name (wrapped), restaurant, customer block, place of
# supply, then the table.
INVOICE_LINES = [
    "Tax Invoice on behalf of -",
    "Legal Entity Name: Test Person",
    "Wrapped Owner Surname",
    "Restaurant Name: Sample Diner",
    "Invoice Date: 05/12/2026",
    "Customer Name: Test Guest",
    "Delivery Address: 1 Example Road,",
    "Sample City, near Gate 2",
    "Customer GSTIN: 00TESTX0000X0Z0",
    "State name and Place of Supply: Testland (99)",
    "HSN Code: 996331",
    labels.MERCHANT_TABLE_HEADER,
    "1 x Dum Biryani 250 0.00 250.00",
    "Instructions: no onions please",
    "Item(s) Total 250.00",
    "Total Value 250.00 6.25 6.25 262.50",
    "Amount of INR 262.50 settled digitally against Order ID 8123456789 dated 2026-12-05.",
]
# The real platform-page order: the block runs from "Customer Details" to "Service Details".
PLATFORM_LINES = [
    "Address: 1 Operator Street, Sample City",
    "Customer Details",
    "Name: Test Guest",
    "Delivery Address: 1 Example Road,",
    "Sample City",
    "Service Details",
    labels.PLATFORM_TABLE_HEADER,
    "Total 12.00 1.08 1.08 14.16",
    "Amount of 14.16 settled through digital mode/payment received against Order id 8123456789 "
    "dated 2026-12-05.",
]
BRACKETED_SETTLED = (
    "Amount of 17.582 settled through digital mode/payment received against Order id "
    "(8123456789) dated (2026-12-05)"
)
# A minimal valid header (block start and end) and the merchant table header: lines placed
# after it are below the table, where only the drop patterns apply.
BELOW_TABLE = [
    "Customer Name: Test Guest",
    "State name and Place of Supply",
    labels.MERCHANT_TABLE_HEADER,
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
    for label, kind in labels.CHARGE_LABELS.items():
        assert label == " ".join(label.split()).lower()
        assert isinstance(kind, ChargeKind)


def test_only_charge_labels_seen_in_real_samples_are_mapped() -> None:
    """Ruling R15: a plausible but unseen label (delivery, tip, ...) must fail closed."""
    assert set(labels.CHARGE_LABELS.values()) == {
        ChargeKind.PACKAGING,
        ChargeKind.PLATFORM,
        ChargeKind.PAYMENT_FEE,
        ChargeKind.DELIVERY,
    }
    for unseen in ("delivery charge", "delivery fee", "delivery partner tip", "small cart fee"):
        assert unseen not in labels.CHARGE_LABELS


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


def test_settled_pattern_reads_the_bracketed_wording() -> None:
    match = labels.SETTLED_PATTERN.fullmatch(BRACKETED_SETTLED)
    assert match is not None
    assert match["amount"] == "17.582"
    assert (match["bracketed_order_id"], match["bracketed_date"]) == ("8123456789", "2026-12-05")


@pytest.mark.parametrize(
    "tail",
    [
        "8123456789 dated 2026-12-05",
        "(8123456789) dated 2026-12-05.",
        "8123456789 dated (2026-12-05)",
        "(8123456789) dated (2026-12-05) Demo",
    ],
)
def test_settled_pattern_never_mixes_its_two_wordings(tail: str) -> None:
    line = f"Amount of 14.16 settled through digital mode/payment received against Order id {tail}"
    assert labels.SETTLED_PATTERN.fullmatch(line) is None


def test_a_bracketed_order_id_is_not_taken_for_a_mobile_number() -> None:
    def dropped(line: str) -> bool:
        return any(pattern.search(line) for pattern in labels.INSTRUCTION_PATTERNS)

    assert not dropped(BRACKETED_SETTLED)
    assert dropped("Order (8123456789)")
    assert dropped(f"{BRACKETED_SETTLED} 9000000000")


@pytest.mark.parametrize("amount", ["1,234.50", "₹14.16", "189"])
def test_settled_pattern_accepts_printed_amounts(amount: str) -> None:
    line = f"Amount of INR {amount} settled digitally against Order ID 8123456789 dated 2026-12-05."
    match = labels.SETTLED_PATTERN.fullmatch(line)
    assert match is not None
    assert match["amount"] == amount


@pytest.mark.parametrize("amount", ["Demo", "14.1", "1.2.3", "₹", "14.16x", "INR"])
def test_settled_pattern_rejects_anything_but_an_amount(amount: str) -> None:
    line = f"Amount of INR {amount} settled digitally against Order ID 8123456789 dated 2026-12-05."
    assert labels.SETTLED_PATTERN.fullmatch(line) is None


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
    assert redaction_verified(doc, labels.REDACTION_LABELS)
    kept = redact_document(doc, labels.REDACTION_LABELS).text
    for personal in (
        "Test Person",
        "Owner Surname",
        "Test Guest",
        "Example Road",
        "Sample City",
        "00TESTX",
        "Testland",
    ):
        assert personal not in kept
    assert "no onions" not in kept
    # The order ID (10 digits starting with 8, like a mobile number) must survive.
    assert "Order ID 8123456789" in kept or "Order id 8123456789" in kept
    for business in ("State name", "Service Details", "Restaurant Name", "Dum Biryani"):
        assert business in kept or business not in "\n".join(lines)


@pytest.mark.parametrize("lines", [INVOICE_LINES, PLATFORM_LINES], ids=["merchant", "platform"])
def test_fingerprint_survives_redaction(lines: list[str]) -> None:
    """One part per page, as printed (a second table below a totals row would be footer)."""
    doc = load_document(build_simple_pdf(lines))
    redacted = redact_document(doc, labels.REDACTION_LABELS)
    anchors = labels.FINGERPRINT_ANCHORS
    assert layout_fingerprint(doc, anchors) == layout_fingerprint(redacted, anchors)


def redact_lines(lines: list[str]) -> str:
    return redact_document(load_document(build_simple_pdf(lines)), labels.REDACTION_LABELS).text


@pytest.mark.parametrize(
    "start", ["CUSTOMER NAME: Ravi K", "customer name: Ravi K", "CUSTOMER DETAILS", "NAME: Ravi K"]
)
def test_customer_block_labels_are_case_insensitive(start: str) -> None:
    doc = load_document(
        build_simple_pdf(
            [
                "Tax Invoice",
                start,
                "Ravi K",
                "Flat 4 Sample Road",
                "HSN Code: 1",
                BELOW_TABLE[-1],
                "Total Value 1.00 0.00 0.00 1.00",
            ]
        )
    )
    kept = redact_document(doc, labels.REDACTION_LABELS).text
    assert redaction_verified(doc, labels.REDACTION_LABELS)
    assert "Ravi" not in kept
    assert "Sample Road" not in kept
    assert "HSN Code" in kept  # the closing line, as a label-only stub
    assert "HSN Code: 1" not in kept


@pytest.mark.parametrize(
    "line",
    [
        "Tax Invoice",
        "ORIGINAL FOR RECIPIENT",
        "Tax Invoice on behalf of -",
        "ETERNAL LIMITED (FORMERLY KNOWN AS ZOMATO LIMITED)",
        "Restaurant Name: Sample Diner",
        "Restaurant GSTIN: 08ABCDE1234F1Z5",
        "Restaurant GSTIN: UNREGISTERED",
        "Restaurant FSSAI: 12345678901234",
        "Invoice Date: 05/12/2026",
    ],
)
def test_header_allow_list_keeps_known_business_lines(line: str) -> None:
    assert line in redact_lines([line, *BELOW_TABLE])


@pytest.mark.parametrize(
    "line",
    [
        "Invoice No.: 26ABCD0001",
        "Invoice No: ZSYNTH0001",
        "Invoice No.: CITYX",  # a one-word free slot a drifted customer value could fill
        "INVOICE NO: Testville",
    ],
)
def test_invoice_number_line_is_dropped(line: str) -> None:
    """Final review m2: the parser never reads the invoice number, so its line is not kept
    (data minimisation) instead of being a one-word slot for whatever drifts into it."""
    assert line not in redact_lines([line, *BELOW_TABLE])
    assert "Invoice No" not in [field.label for field in labels.HEADER_FIELDS]
    assert labels.INVOICE_NO_LABEL in labels.KNOWN_HEADER_LABELS


@pytest.mark.parametrize(
    "below",
    [
        "Restaurant Address: 10 Sample Road",  # the line below the name on all 5 real files
        "Legal Entity Name: Test Person",
        "HSN Code: 996331",
        "Service Description: Restaurant Service",
        "Restaurant GSTIN: 08ABCDE1234F1Z5",
        "Restaurant FSSAI: 12345678901234",
        "Invoice No.: 26ABCD0001",
        "Invoice Date: 05/12/2026",
        "Customer Name: Test Guest",
        "Delivery Address: 1 Example Road",
    ],
)
def test_every_real_header_label_ends_the_restaurant_name(below: str) -> None:
    """Finding N-1: a line under the name is its continuation unless it starts with a label
    the layout prints there; every such label of the real header is known."""
    kept = redact_lines(["Restaurant Name: Sample Diner", below, *BELOW_TABLE])
    assert "Restaurant Name: Sample Diner" in kept.splitlines()


@pytest.mark.parametrize(
    "line",
    [
        "Customer: Test Guest",  # drifted block labels (reviewer probes P1, P1b, P3, P7)
        "Name of Customer: Test Guest",
        "Recipient: Test Guest",
        "Legal Name: Test Person",
        "Legal Entity Name: Test Person",
        "Wrapped Owner Surname",  # a wrapped Legal Entity line has no label (m9)
        "State name and Place of Supply: Testland (99)",  # the customer's state (m2)
        "Invoice Date: 05/12/2026 Customer Name: Test Guest",  # two columns on one line (P9)
        "Restaurant Name: Sample Diner Customer Name: Test Guest",
        "Restaurant Address: 1 Example Road, deliver to Test Guest",
        "Restaurant FSSAI: 12345678901234 Test Guest",
        "Address: 1 Operator Street",
        "Restaurant Address: 10 Road  Delivery Location: Flat 9 Test Guest",
        "Deliver To: 1 Example Road",
    ],
)
def test_header_allow_list_drops_every_other_line(line: str) -> None:
    kept = redact_lines([line, *BELOW_TABLE])
    assert "Test Guest" not in kept
    assert line not in kept


@pytest.mark.parametrize(
    ("lines", "kept_line"),
    [
        (["Restaurant Address: 1 Example Road, Jaipur"], "Restaurant Address: Jaipur"),
        (["Restaurant Address: Jaipur"], "Restaurant Address: Jaipur"),  # redacted again
        # An address that wraps ends on the next line, so this one does not end in the city.
        (["Restaurant Address: 1 Example Road, Test Nagar", "Jaipur"], None),
        (["Restaurant Address: 1 Example Road, deliver to Guest"], None),
        (["Restaurant Address: 1 Example Road, Guest", "Customer Name: Test Guest"], None),
        (["Restaurant Address: 1 Example Road, 9876543210"], None),
        (["Restaurant Address:"], None),
        (["Restaurant Address"], None),
    ],
)
def test_only_the_city_of_the_restaurant_address_is_kept(
    lines: list[str], kept_line: str | None
) -> None:
    kept = redact_lines([*lines, *BELOW_TABLE]).splitlines()
    found = [line for line in kept if line.startswith("Restaurant Address")]
    assert found == ([] if kept_line is None else [kept_line])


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
    kept = redact_lines([*BELOW_TABLE, line, "Dum Biryani 1 250.00"])
    assert line not in kept
    assert "Dum Biryani" in kept


@pytest.mark.parametrize(
    "line",
    [
        # Mobile-shaped numbers after an order or invoice label that is not the printed
        # settled-sentence form (reviewer finding I4).
        "Order ID 98765-43210",
        "Order id: 98765 43210",
        "Order No 919876543210",
        "Order #9876543210",
        "Order ID 9876543210",
        "Order ID: 6318954358",
        "Order No 9876543210",
        "Order Number: 6318954358",
        "Order # 7123456789",
        "Invoice No 9876543210",
        "Invoice Number: 9876543210",
        "Call 919876543210",
    ],
)
def test_mobile_shaped_ids_outside_the_settled_sentence_are_dropped(line: str) -> None:
    assert line not in redact_lines([*BELOW_TABLE, line])


@pytest.mark.parametrize(
    "line",
    [
        "Total 9876.00",
        "Restaurant GSTIN: 07AABCU9603R1ZX",
        "FSSAI Lic No: 12345678901234",
        "Total 1234567890.00",
        "Total 9876543210.00",
        "FSSAI Lic No: 91234567890123",
        "Invoice No.: AB9876543210",
        "Invoice No: Z98765432100001",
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
    assert line in redact_lines([*BELOW_TABLE, line])
