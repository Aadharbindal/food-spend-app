"""The "order delivered" email of Swiggy and Toing, on made-up ones
(tests/fixtures/synth/swiggy_email.py), printed again with something changed for each rule."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

import pytest
from tests.fixtures.synth.build_all import FIXTURE_DIR
from tests.fixtures.synth.generate import SynthItem, SynthMerchant
from tests.fixtures.synth.swiggy_email import (
    EMAIL_PII_MARKERS,
    SWIGGY_EMAIL_SPECS,
    SynthEmail,
    build_swiggy_email,
    expected_swiggy_email,
)
from tests.fixtures.synth.zomato_summary import SynthLine
from tests.golden import comparable, load_expected

from app.parsers.document import ExtractedDocument, Line, load_document
from app.parsers.field_lines import line_with_text
from app.parsers.models import ChargeKind, ParsedInvoice, ReviewReason
from app.parsers.pipeline import ErrorCode, ParseOutcome, SnapshotStatus, parse_document
from app.parsers.redaction import redact_document, redaction_verified
from app.parsers.registry import default_registry
from app.parsers.sandbox import parse_pdf_sandboxed
from app.parsers.swiggy.email import PARSER_VERSION, SwiggyEmailParser
from app.parsers.swiggy.email_fields import arrange
from app.parsers.timeutil import IST
from app.parsers.validation import counted_item_total

NAMES = sorted(SWIGGY_EMAIL_SPECS)
SWIGGY = SWIGGY_EMAIL_SPECS["swiggy_email"]
TOING = SWIGGY_EMAIL_SPECS["toing_email"]
PARSER = SwiggyEmailParser()


def document_of(email: SynthEmail) -> ExtractedDocument:
    return load_document(build_swiggy_email(email))


def parsed(doc: ExtractedDocument) -> ParseOutcome:
    return parse_document(doc, default_registry())


def invoice_of(email: SynthEmail) -> ParsedInvoice:
    invoice = parsed(document_of(email)).invoice
    assert invoice is not None
    return invoice


def with_lines(doc: ExtractedDocument, change: Callable[[Line], Line | None]) -> ExtractedDocument:
    pages = (
        replace(page, lines=tuple(new for line in page.lines if (new := change(line)) is not None))
        for page in doc.pages
    )
    return replace(doc, pages=tuple(pages))


def without(start: str) -> Callable[[Line], Line | None]:
    return lambda line: None if line.text.startswith(start) else line


def lines_total(invoice: ParsedInvoice) -> int:
    return counted_item_total(invoice.items) + sum(c.amount for c in invoice.charges)


# --- The whole path ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_emails_are_read_exactly(name: str) -> None:
    path, email = FIXTURE_DIR / f"{name}.pdf", SWIGGY_EMAIL_SPECS[name]
    assert path.read_bytes() == build_swiggy_email(email)
    assert load_expected(path) == expected_swiggy_email(email)
    outcome = parse_pdf_sandboxed(path.read_bytes())
    assert outcome.invoice is not None
    assert comparable(outcome.invoice) == expected_swiggy_email(email)
    assert outcome.invoice.parser_version == PARSER_VERSION
    assert lines_total(outcome.invoice) == outcome.invoice.grand_total == email.paid


@pytest.mark.parametrize("name", NAMES)
def test_nothing_about_the_customer_is_kept(name: str) -> None:
    doc = document_of(SWIGGY_EMAIL_SPECS[name])
    outcome = parsed(doc)
    redacted = redact_document(doc, PARSER.redaction_labels())
    assert redaction_verified(redacted, PARSER.redaction_labels())
    assert outcome.snapshot_status is SnapshotStatus.STORED
    for marker in EMAIL_PII_MARKERS:
        assert marker not in outcome.model_dump_json()
        assert marker not in redacted.to_json()


def test_the_emails_really_carry_the_personal_data() -> None:
    for marker in EMAIL_PII_MARKERS:
        assert marker in document_of(SWIGGY).text


@pytest.mark.parametrize("name", NAMES)
def test_the_stored_snapshot_reads_the_same(name: str) -> None:
    outcome = parsed(document_of(SWIGGY_EMAIL_SPECS[name]))
    assert outcome.snapshot is not None
    stored = ExtractedDocument.from_json(outcome.snapshot.to_json())
    assert parsed(stored).invoice == outcome.invoice


@pytest.mark.parametrize("name", NAMES)
def test_arranging_twice_changes_nothing(name: str) -> None:
    once = arrange(document_of(SWIGGY_EMAIL_SPECS[name]))
    assert arrange(once) == once


@pytest.mark.parametrize("rows", range(1, 8))
def test_the_page_can_end_anywhere_in_the_bill(rows: int) -> None:
    email = replace(SWIGGY, rows_on_first_page=rows)
    assert comparable(invoice_of(email)) == expected_swiggy_email(email)


def test_the_browsers_version_and_its_page_lines_do_not_matter() -> None:
    doc = replace(document_of(SWIGGY), producer="Skia/PDF m159")
    first = doc.pages[0].lines[0]
    printed = "https://mail.google.com/mail/u/0/?ik=0&view=pt 1/2"
    extra = line_with_text(printed, [replace(first.words[0], text=printed)])
    pages = tuple(replace(page, lines=(extra, *page.lines)) for page in doc.pages)
    assert parsed(replace(doc, pages=pages)).status == "parsed"


# --- What was paid ----------------------------------------------------------------------------


def test_the_savings_above_a_bill_that_has_them_are_not_taken_off_again() -> None:
    discounts = [c.amount for c in invoice_of(SWIGGY).charges if c.kind is ChargeKind.DISCOUNT]
    assert discounts == [-9999, -3000]


def test_savings_that_do_not_explain_the_gap_are_left_out() -> None:
    invoice = invoice_of(replace(TOING, savings=(("Promotional Savings", 4000),)))
    assert invoice.review_reasons == [ReviewReason.ARITHMETIC_MISMATCH]
    assert ChargeKind.DISCOUNT not in {charge.kind for charge in invoice.charges}
    assert lines_total(invoice) == invoice.grand_total == TOING.paid


@pytest.mark.parametrize("off", [100, 2500, -100])
def test_what_the_lines_do_not_explain_is_a_line_of_its_own(off: int) -> None:
    invoice = invoice_of(replace(SWIGGY, paid=11651 + off))
    assert invoice.review_reasons == [ReviewReason.ARITHMETIC_MISMATCH]
    assert (invoice.charges[-1].kind, invoice.charges[-1].amount) == (ChargeKind.OTHER, off)
    assert lines_total(invoice) == invoice.grand_total == 11651 + off


@pytest.mark.parametrize("label", ["Loyalty credit", "Refund"])
def test_an_unknown_discount_is_counted_and_sent_to_review(label: str) -> None:
    lines = (*SWIGGY.lines, SynthLine(label, -500, ChargeKind.DISCOUNT))
    email = replace(SWIGGY, lines=lines, paid=SWIGGY.paid - 500)
    assert comparable(invoice_of(email)) == expected_swiggy_email(
        replace(email, review_reasons=(ReviewReason.UNKNOWN_CHARGE_LABEL,))
    )


@pytest.mark.parametrize("start", ["Veg Thali", "Platform fee"])
def test_a_line_that_cannot_be_read_is_still_part_of_what_was_paid(start: str) -> None:
    def garble(line: Line) -> Line:
        if not line.text.startswith(start):
            return line
        words = [replace(w, text="₹?") if "₹" in w.text else w for w in line.words]
        return line_with_text(" ".join(word.text for word in words), words)

    invoice = parsed(with_lines(document_of(SWIGGY), garble)).invoice
    assert invoice is not None
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons
    assert lines_total(invoice) == invoice.grand_total == SWIGGY.paid


# --- Fields -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sent", "ordered_at"),
    [
        ("Thu, 5 Nov 2026 at 23:59", datetime(2026, 11, 5, 23, 35, tzinfo=IST)),
        ("Wed, Nov 4, 2026 at 6:10 PM", datetime(2026, 11, 5, 23, 35, tzinfo=IST)),  # another zone
        ("Mon, 4 Jan 2027 at 09:00", datetime(2026, 11, 5, 23, 35, tzinfo=IST)),
        ("Tue, 3 Nov 2026 at 09:00", datetime(2025, 11, 5, 23, 35, tzinfo=IST)),
    ],
)
def test_the_year_is_the_latest_that_is_not_after_the_email(
    sent: str, ordered_at: datetime
) -> None:
    assert invoice_of(replace(SWIGGY, sent=sent)).ordered_at == ordered_at


def test_an_order_on_a_leap_day() -> None:
    leap_day = datetime(2024, 2, 29, 20, 0, tzinfo=IST)
    email = replace(SWIGGY, ordered_at=leap_day, sent="Sat, 2 Jan 2027 at 09:00")
    assert invoice_of(email).ordered_at == leap_day


@pytest.mark.parametrize("sent", ["yesterday", "Sat, 31 Foo 2026 at 12:18"])
def test_without_the_emails_date_the_order_has_none(sent: str) -> None:
    invoice = invoice_of(replace(SWIGGY, sent=sent))
    assert invoice.ordered_at is None
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons


@pytest.mark.parametrize("address_end", ["Ajmer", "Rajasthan 302001"])
def test_the_city_needs_both_addresses_to_say_it(address_end: str) -> None:
    invoice = invoice_of(replace(SWIGGY, address_end=address_end))
    assert invoice.merchant is not None
    assert invoice.merchant.city is None
    assert invoice.review_reasons == []


def test_a_restaurant_named_like_the_customer_is_left_out() -> None:
    merchant = SynthMerchant(name="Demo Kitchen")
    invoice = invoice_of(replace(SWIGGY, merchant=merchant))
    assert invoice.merchant is None
    assert invoice.review_reasons == [ReviewReason.MISSING_FIELD]


def test_an_instruction_under_a_dish_keeps_no_snapshot() -> None:
    item = SynthItem("Dosa ring the bell", 1, 21000, printed_lines=("Dosa", "ring the bell"))
    outcome = parsed(document_of(replace(SWIGGY, items=(item,))))
    assert outcome.snapshot_status is SnapshotStatus.SKIPPED_WRAPPED_NAME


# --- Recognising the email --------------------------------------------------------------------


@pytest.mark.parametrize(
    "start", ["Your Swiggy order", "ORDER JOURNEY", "Nov 5", "Order ID", "BILL DETAILS", "Paid Via"]
)
def test_an_email_without_one_of_its_parts_is_not_claimed(start: str) -> None:
    doc = with_lines(document_of(SWIGGY), without(start))
    assert PARSER.detect(doc).score == 0.0
    assert parsed(doc).error_code is ErrorCode.NOT_SUPPORTED_INVOICE


def test_a_printed_thread_with_two_orders_is_not_claimed() -> None:
    doc = document_of(SWIGGY)
    twice = (*doc.pages, *(replace(p, number=p.number + 2) for p in doc.pages))
    assert parsed(replace(doc, pages=twice)).error_code is ErrorCode.NOT_SUPPORTED_INVOICE
