"""Tests for the reader of Swiggy's bills, on made-up ones (tests/fixtures/synth/swiggy.py).

A damaged bill is printed again from its description with something changed, so every rule runs on
the real path: PDF, logo, columns, redaction, reading.
"""

from dataclasses import replace

import pytest
from tests.fixtures.synth.build_all import FIXTURE_DIR
from tests.fixtures.synth.generate import SynthMerchant
from tests.fixtures.synth.swiggy import (
    PACKING,
    SWIGGY_PII_MARKERS,
    SWIGGY_SPECS,
    SynthBill,
    SynthBillRow,
    build_swiggy_bill,
    expected_swiggy_invoice,
)
from tests.golden import comparable, load_expected

from app.parsers.document import ExtractedDocument, load_document
from app.parsers.logos import SWIGGY
from app.parsers.models import Brand, ChargeKind, DocKind, ParsedInvoice, ReviewReason
from app.parsers.pipeline import ErrorCode, ParseOutcome, SnapshotStatus, parse_document
from app.parsers.redaction import redact_document, redaction_verified
from app.parsers.registry import default_registry
from app.parsers.sandbox import parse_pdf_sandboxed
from app.parsers.swiggy.columns import arrange
from app.parsers.swiggy.invoice import PARSER_VERSION, SwiggyInvoiceParser

NAMES = sorted(SWIGGY_SPECS)
PARSER = SwiggyInvoiceParser()
FOOD = SWIGGY_SPECS["toing_food"]
DELIVERY = SWIGGY_SPECS["toing_delivery"]
QUICK_MODE = SWIGGY_SPECS["toing_quick_mode"]
MISSING = [ReviewReason.MISSING_FIELD]
MISMATCH = [ReviewReason.ARITHMETIC_MISMATCH]


def document_of(bill: SynthBill) -> ExtractedDocument:
    return load_document(build_swiggy_bill(bill))


def outcome_of(bill: SynthBill) -> ParseOutcome:
    return parse_document(document_of(bill), default_registry())


def parsed(bill: SynthBill) -> ParsedInvoice:
    invoice = outcome_of(bill).invoice
    assert invoice is not None
    return invoice


def misprinted(bill: SynthBill, printed: str, instead: str) -> ParsedInvoice:
    damaged = replace(bill, misprints={printed: instead})
    assert build_swiggy_bill(damaged) != build_swiggy_bill(bill)  # the text is on the bill
    return parsed(damaged)


# --- The whole path ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_committed_files_match_the_descriptions(name: str) -> None:
    pdf = FIXTURE_DIR / f"{name}.pdf"
    assert pdf.read_bytes() == build_swiggy_bill(SWIGGY_SPECS[name])
    assert load_expected(pdf) == expected_swiggy_invoice(SWIGGY_SPECS[name])


@pytest.mark.parametrize("name", NAMES)
def test_reads_every_number_and_flags_nothing(name: str) -> None:
    outcome = parse_pdf_sandboxed(build_swiggy_bill(SWIGGY_SPECS[name]))
    assert outcome.invoice is not None
    assert comparable(outcome.invoice) == expected_swiggy_invoice(SWIGGY_SPECS[name])
    assert (outcome.status, outcome.invoice.parser_version) == ("parsed", PARSER_VERSION)
    assert outcome.snapshot_status is SnapshotStatus.STORED


@pytest.mark.parametrize("name", NAMES)
def test_a_stored_snapshot_parses_to_the_same_invoice(name: str) -> None:
    outcome = outcome_of(SWIGGY_SPECS[name])
    assert outcome.snapshot is not None
    snapshot = ExtractedDocument.from_json(outcome.snapshot.to_json())
    assert parse_document(snapshot, default_registry()).invoice == outcome.invoice


@pytest.mark.parametrize("name", NAMES)
def test_no_personal_data_survives(name: str) -> None:
    doc = document_of(SWIGGY_SPECS[name])
    kept = outcome_of(SWIGGY_SPECS[name]).model_dump_json()
    redacted = redact_document(doc, PARSER.redaction_labels())
    assert redaction_verified(redacted, PARSER.redaction_labels())
    for marker in SWIGGY_PII_MARKERS:
        assert marker not in kept
        assert marker not in redacted.to_json()


def test_the_bills_really_carry_the_personal_data() -> None:
    printed = "".join(document_of(bill).text for bill in (FOOD, DELIVERY, QUICK_MODE))
    for marker in SWIGGY_PII_MARKERS:
        assert marker in printed


@pytest.mark.parametrize("name", NAMES)
def test_arranging_twice_changes_nothing(name: str) -> None:
    once = arrange(document_of(SWIGGY_SPECS[name]))
    assert arrange(once) == once


# --- The logo ---------------------------------------------------------------------------------


@pytest.mark.parametrize("bill", [FOOD, QUICK_MODE])
def test_a_bill_without_a_logo_is_plain_swiggys(bill: SynthBill) -> None:
    invoice = parsed(replace(bill, logo=None))
    assert invoice.brand is None
    assert invoice.review_reasons == []


def test_a_food_bill_with_an_unseen_logo_goes_to_review() -> None:
    invoice = parsed(replace(FOOD, logo=SWIGGY))
    assert invoice.brand is None
    assert invoice.review_reasons == [ReviewReason.NEW_FINGERPRINT]


def test_the_delivery_bill_does_not_say_toing() -> None:
    assert parsed(DELIVERY).brand is None
    assert parsed(QUICK_MODE).brand is Brand.TOING


# --- Fields -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("bill", "printed", "instead"),
    [
        (FOOD, FOOD.order_id, "12345"),
        (FOOD, FOOD.order_id, ""),
        (FOOD, "05-11-2026", "31-02-2026"),
        (FOOD, "12345678901234", "1234"),
        (FOOD, "Restaurant GSTIN:", ""),
        (DELIVERY, "05-11-2026", "Nov 5"),
        (QUICK_MODE, f"({QUICK_MODE.order_id})", "(12)"),
        (QUICK_MODE, "GST) (Rs.)", "GST) (INR)"),
    ],
)
def test_a_missing_or_odd_field_goes_to_review(bill: SynthBill, printed: str, instead: str) -> None:
    assert ReviewReason.MISSING_FIELD in misprinted(bill, printed, instead).review_reasons


def test_two_order_ids_on_one_bill_name_no_order() -> None:
    other = replace(
        QUICK_MODE, misprints={"Email ID:": "Order ID:", "help@example.com": "800000000000009"}
    )
    assert parsed(other).external_order_id == ""


@pytest.mark.parametrize(
    ("address", "city"),
    [
        ("10 Sample Road, Test Nagar, Jaipur", "Jaipur"),
        ("10 Sample Road, Test Nagar, NEW DELHI", "New Delhi"),
        ("10 Sample Road, Sector 14", None),  # what stands where the city does is not one
    ],
)
def test_the_city_is_the_part_before_the_state(address: str, city: str | None) -> None:
    invoice = parsed(replace(FOOD, merchant=SynthMerchant(address=address, city="printed")))
    assert invoice.merchant is not None
    assert invoice.merchant.city == city


def test_a_value_with_a_gap_in_it_is_not_kept() -> None:
    """Something printed beside the restaurant's name could be anyone's."""
    spaced = replace(FOOD, misprints={"Test Kitchen": "Test            Kitchen"})
    outcome = outcome_of(spaced)
    assert "Kitchen" not in outcome.model_dump_json()
    assert outcome.status == "needs_review"


def test_a_city_with_a_gap_in_it_is_not_kept() -> None:
    """Something printed beside the city could be anyone's, as for the restaurant's name."""
    spaced = replace(FOOD, misprints={"Jaipur, RAJASTHAN 302001": "Jai            pur, RAJASTHAN"})
    outcome = outcome_of(spaced)
    assert outcome.invoice is not None
    assert outcome.invoice.merchant is not None
    assert outcome.invoice.merchant.city is None
    assert "Restaurant City" not in outcome.model_dump_json()


# --- The table --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("bill", "printed", "instead"),
    [
        (FOOD, "120.00", "121.00"),  # quantity x price
        (DELIVERY, "20.50", "20.80"),  # the subtotal's tax and total
        (FOOD, "255.00", "256.00"),  # subtotal
        (FOOD, "6.38", "9.38"),  # a tax against its rate
        (FOOD, "12.76", "13.76"),  # total taxes
        (FOOD, "267.76", "268.76"),  # invoice total
        (QUICK_MODE, "11.80", "12.80"),  # the fee's price with GST in it
        (QUICK_MODE, "10.00", "11.00"),  # and without
    ],
)
def test_a_number_that_does_not_add_up_goes_to_review(
    bill: SynthBill, printed: str, instead: str
) -> None:
    assert misprinted(bill, printed, instead).review_reasons == MISMATCH


@pytest.mark.parametrize(
    ("bill", "printed", "instead"),
    [
        (FOOD, "OTH", "KG"),
        (FOOD, "2. Order Packing Charges", "3. Order Packing Charges"),
        (FOOD, "1. Masala Dosa", "Masala Dosa"),
        (FOOD, "120.00", "12O.OO"),
        (FOOD, "Subtotal", ""),
        (FOOD, "Total taxes", "Taxes in all"),
        (FOOD, "CGST", "New tax"),
        (FOOD, "Invoice Total", ""),
        (QUICK_MODE, "999799", "none"),
    ],
)
def test_a_line_that_cannot_be_read_goes_to_review_without_a_snapshot(
    bill: SynthBill, printed: str, instead: str
) -> None:
    outcome = outcome_of(replace(bill, misprints={printed: instead}))
    assert outcome.invoice is not None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is None


@pytest.mark.parametrize(("quantity", "off"), [(1, 1), (2, 2), (3, -2), (4, 3)])
def test_an_amount_is_off_by_no_more_than_the_rounded_price_explains(
    quantity: int, off: int
) -> None:
    row = SynthBillRow(("Butter Roti",), quantity, 2000, price_rounding=off)
    assert parsed(replace(FOOD, rows=(row,))).review_reasons == MISMATCH


def test_an_unknown_charge_is_kept_and_flagged() -> None:
    surge = SynthBillRow(("Rain Surge Fee",), 1, 1000, ChargeKind.OTHER)
    invoice = parsed(replace(FOOD, rows=(*FOOD.rows, surge)))
    assert [item.raw_name for item in invoice.items] == ["Masala Dosa"]
    assert (ChargeKind.OTHER, 1000) in [(c.kind, c.amount) for c in invoice.charges]
    assert invoice.review_reasons == [ReviewReason.UNKNOWN_CHARGE_LABEL]


def test_a_food_bill_with_no_dish_goes_to_review() -> None:
    assert parsed(replace(FOOD, rows=(PACKING,))).review_reasons == MISSING


def test_an_instruction_in_a_wrapped_name_keeps_the_snapshot_out() -> None:
    row = SynthBillRow(("Masala Dosa", "please ring the bell"), 1, 12000)
    assert outcome_of(replace(FOOD, rows=(row,))).snapshot is None


@pytest.mark.parametrize(
    ("bill", "names"),
    [
        (DELIVERY, ("Delivery fee", "please ring the bell")),
        (FOOD, ("please ring the bell", "and pay the charges")),
    ],
)
def test_an_instruction_in_an_unknown_charge_keeps_the_snapshot_out(
    bill: SynthBill, names: tuple[str, ...]
) -> None:
    row = SynthBillRow(names, 1, 1000, ChargeKind.OTHER)
    assert outcome_of(replace(bill, rows=(*bill.rows, row))).snapshot is None


def test_an_instruction_in_the_fee_bills_label_keeps_the_snapshot_out() -> None:
    row = SynthBillRow(("please ring the bell",), 1, 1180, ChargeKind.OTHER)
    assert outcome_of(replace(QUICK_MODE, rows=(row,))).snapshot is None


# --- Recognising the bill ---------------------------------------------------------------------


def test_detects_each_kind_of_bill() -> None:
    kinds = {name: PARSER.detect(document_of(bill)) for name, bill in SWIGGY_SPECS.items()}
    assert all(found.score == 1 for found in kinds.values())
    assert kinds["toing_food"].doc_kind is DocKind.MERCHANT_TAX_INVOICE
    assert kinds["toing_delivery"].doc_kind is DocKind.DELIVERY_FEE_INVOICE
    assert kinds["toing_quick_mode"].doc_kind is DocKind.PLATFORM_FEE_INVOICE


@pytest.mark.parametrize(
    "printed", ["Invoice issued by Swiggy Limited (formerly", "Description", "Restaurant Name:"]
)
def test_a_page_without_the_layouts_marks_is_not_claimed(printed: str) -> None:
    outcome = outcome_of(replace(FOOD, misprints={printed: "Something else"}))
    assert outcome.error_code is ErrorCode.NOT_SUPPORTED_INVOICE
