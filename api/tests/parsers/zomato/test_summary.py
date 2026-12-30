"""The "Summary and Receipt" of a Zomato order: one page with the dishes and everything paid."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from tests.fixtures.synth.build_all import FIXTURE_DIR
from tests.fixtures.synth.generate import SynthItem, SynthMerchant
from tests.fixtures.synth.zomato_summary import (
    PACKAGING,
    SUMMARY_PII_MARKERS,
    SUMMARY_SPECS,
    SynthLine,
    SynthSummary,
    build_zomato_summary,
    expected_summary,
    summary_total,
)
from tests.golden import comparable, load_expected

from app.parsers.document import ExtractedDocument, Line, load_document
from app.parsers.field_lines import line_with_text
from app.parsers.models import ChargeKind, ParsedInvoice, ReviewReason
from app.parsers.pipeline import ParseOutcome, SnapshotStatus, parse_document
from app.parsers.registry import default_registry
from app.parsers.validation import counted_item_total
from app.parsers.zomato.summary import ZomatoSummaryParser

NAMES = sorted(SUMMARY_SPECS)
PLAIN = SUMMARY_SPECS["zomato_summary"]


def document(summary: SynthSummary) -> ExtractedDocument:
    return load_document(build_zomato_summary(summary))


def parsed(doc: ExtractedDocument) -> ParseOutcome:
    return parse_document(doc, default_registry())


def invoice_of(summary: SynthSummary) -> ParsedInvoice:
    invoice = parsed(document(summary)).invoice
    assert invoice is not None
    return invoice


@pytest.mark.parametrize("name", NAMES)
def test_summaries_are_read_exactly(name: str) -> None:
    path = FIXTURE_DIR / f"{name}.pdf"
    summary = SUMMARY_SPECS[name]
    assert path.read_bytes() == build_zomato_summary(summary)
    outcome = parsed(load_document(path.read_bytes()))
    assert outcome.invoice is not None
    assert comparable(outcome.invoice) == load_expected(path)
    assert outcome.invoice.review_reasons == list(summary.review_reasons)


@pytest.mark.parametrize("name", NAMES)
def test_nobodys_name_or_address_is_kept(name: str) -> None:
    doc = document(SUMMARY_SPECS[name])
    outcome = parsed(doc)
    assert outcome.snapshot_status is SnapshotStatus.STORED
    kept = outcome.model_dump_json()
    for marker in SUMMARY_PII_MARKERS:
        assert marker in doc.text
        assert marker not in kept
    assert "Sample Road" not in kept


@pytest.mark.parametrize("name", NAMES)
def test_the_stored_snapshot_reads_the_same(name: str) -> None:
    outcome = parsed(document(SUMMARY_SPECS[name]))
    assert outcome.snapshot is not None
    stored = ExtractedDocument.from_json(outcome.snapshot.to_json())
    assert parsed(stored).invoice == outcome.invoice


def test_the_total_is_what_was_paid() -> None:
    assert invoice_of(PLAIN).grand_total == 24000 + 2112 + 3570 + 1490


@pytest.mark.parametrize("version", ["Skia/PDF m128", "Skia/PDF m141"])
def test_the_browser_version_that_made_the_pdf_does_not_matter(version: str) -> None:
    outcome = parsed(replace(document(PLAIN), producer=version))
    assert outcome.status == "parsed"


def test_an_unknown_charge_is_counted_and_sent_to_review() -> None:
    summary = replace(PLAIN, lines=(*PLAIN.lines, SynthLine("Rain fee", 1500, ChargeKind.OTHER)))
    invoice = invoice_of(summary)
    assert comparable(invoice) == replace_reasons(summary, ReviewReason.UNKNOWN_CHARGE_LABEL)


@pytest.mark.parametrize(
    "label", ["Free Delivery with Gold", "Restaurant Promo", "Coupon - (TEST70ON129)"]
)
def test_a_known_discount_needs_no_review(label: str) -> None:
    summary = replace(PLAIN, lines=(*PLAIN.lines, SynthLine(label, -5000, ChargeKind.DISCOUNT)))
    invoice = invoice_of(summary)
    assert comparable(invoice) == expected_summary(summary)
    assert invoice.review_reasons == []


@pytest.mark.parametrize(
    "label", ["Loyalty credit", "Coupon - (call me later)", "Restaurant Promo reversed"]
)
def test_an_unknown_discount_is_counted_and_sent_to_review(label: str) -> None:
    summary = replace(PLAIN, lines=(*PLAIN.lines, SynthLine(label, -5000, ChargeKind.DISCOUNT)))
    assert comparable(invoice_of(summary)) == replace_reasons(
        summary, ReviewReason.UNKNOWN_CHARGE_LABEL
    )


def test_a_discount_that_adds_to_the_total_is_sent_to_review() -> None:
    summary = replace(
        PLAIN, lines=(*PLAIN.lines, SynthLine("Restaurant Promo", 5000, ChargeKind.OTHER))
    )
    assert comparable(invoice_of(summary)) == replace_reasons(
        summary, ReviewReason.UNKNOWN_CHARGE_LABEL
    )


def replace_reasons(summary: SynthSummary, *reasons: ReviewReason) -> object:
    return expected_summary(replace(summary, review_reasons=reasons))


@pytest.mark.parametrize(
    "label",
    [
        "Restaurant packaging charge",
        "Restaurant Packaging Charges",
        "Packaging fee",
        "Packing charges subtotal",
    ],
)
def test_the_restaurants_packaging_is_part_of_what_was_paid(label: str) -> None:
    packaging = SynthLine(label, 2000, ChargeKind.PACKAGING)
    summary = replace(PLAIN, lines=(*PLAIN.lines, packaging))
    invoice = invoice_of(summary)
    assert comparable(invoice) == expected_summary(summary)
    assert invoice.review_reasons == []


@pytest.mark.parametrize(
    "changed",
    [
        replace(PACKAGING, label="Rain fee"),
        replace(PACKAGING, note="Ring the bell please"),
    ],
    ids=["another charge", "another note"],
)
def test_only_the_known_three_lines_are_read_as_packaging(changed: SynthLine) -> None:
    """Any other text around an amount is not glued to it; what was paid stays the total."""
    summary = replace(PLAIN, lines=(*PLAIN.lines, changed))
    invoice = invoice_of(summary)
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons
    assert ChargeKind.PACKAGING not in {charge.kind for charge in invoice.charges}
    assert lines_total(invoice) == invoice.grand_total == summary_total(summary)


@pytest.mark.parametrize("label", ["GST on packaging", "Packaging charge waived later"])
def test_a_charge_that_only_mentions_packaging_is_not_taken_for_it(label: str) -> None:
    summary = replace(PLAIN, lines=(*PLAIN.lines, SynthLine(label, 100, ChargeKind.OTHER)))
    assert comparable(invoice_of(summary)) == replace_reasons(
        summary, ReviewReason.UNKNOWN_CHARGE_LABEL
    )


@pytest.mark.parametrize("off", [3, 2000, -2000])
def test_what_the_lines_do_not_explain_is_a_line_of_its_own(off: int) -> None:
    """The order's total is the sum of its lines, so it is what was paid only with this one."""
    invoice = invoice_of(replace(PLAIN, rounding=off))
    assert invoice.review_reasons == [ReviewReason.ARITHMETIC_MISMATCH]
    assert invoice.grand_total == summary_total(PLAIN) + off
    assert (invoice.charges[-1].kind, invoice.charges[-1].amount) == (ChargeKind.OTHER, off)
    assert lines_total(invoice) == invoice.grand_total


@pytest.mark.parametrize("start", ["Delivery charge", "Masala Dosa"])
def test_a_line_that_cannot_be_read_is_still_part_of_what_was_paid(start: str) -> None:
    def garble(line: Line) -> Line:
        words = [w if "₹" not in w.text else replace(w, text="₹?") for w in line.words]
        text = " ".join(word.text for word in words)
        return line_with_text(text, words) if line.text.startswith(start) else line

    doc = document(PLAIN)
    pages = tuple(replace(p, lines=tuple(map(garble, p.lines))) for p in doc.pages)
    invoice = parsed(replace(doc, pages=pages)).invoice
    assert invoice is not None
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons
    assert lines_total(invoice) == invoice.grand_total == summary_total(PLAIN)


def lines_total(invoice: ParsedInvoice) -> int:
    return counted_item_total(invoice.items) + sum(c.amount for c in invoice.charges)


def test_an_instruction_under_a_dish_keeps_no_snapshot() -> None:
    item = SynthItem("Dosa ring the bell", 1, 24000, printed_lines=("Dosa", "ring the bell"))
    outcome = parsed(document(replace(PLAIN, items=(item,))))
    assert outcome.snapshot_status is SnapshotStatus.SKIPPED_WRAPPED_NAME


def test_a_restaurant_named_like_the_customer_is_left_out() -> None:
    invoice = invoice_of(replace(PLAIN, merchant=SynthMerchant(name="Demo Kitchen")))
    assert invoice.merchant is None
    assert invoice.review_reasons == [ReviewReason.MISSING_FIELD]


def test_an_address_that_ends_in_no_city_gives_none() -> None:
    summary = replace(PLAIN, address_lines=("10 Sample Road, Test", "Nagar, 302001"))
    invoice = invoice_of(summary)
    assert invoice.review_reasons == []
    assert invoice.merchant is not None
    assert invoice.merchant.city is None


def without(start: str) -> Callable[[ExtractedDocument], ExtractedDocument]:
    def drop(doc: ExtractedDocument) -> ExtractedDocument:
        return replace(
            doc,
            pages=tuple(
                replace(p, lines=tuple(ln for ln in p.lines if not ln.text.startswith(start)))
                for p in doc.pages
            ),
        )

    return drop


@pytest.mark.parametrize(
    "start", ["Order ID", "Order Time", "Restaurant Name", "Masala Dosa", "Total"]
)
def test_a_missing_field_is_sent_to_review(start: str) -> None:
    invoice = parsed(without(start)(document(PLAIN))).invoice
    assert invoice is not None
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons


def test_a_second_summary_in_the_file_is_never_dropped_quietly() -> None:
    doc = document(PLAIN)
    twice = replace(doc, pages=(*doc.pages, replace(doc.pages[0], number=2)))
    outcome = parsed(twice)
    assert outcome.invoice is not None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is None


def test_only_the_summarys_own_title_is_claimed() -> None:
    parser = ZomatoSummaryParser()
    assert parser.detect(document(PLAIN)).score == 1.0
    assert parser.detect(without("Zomato Food Order")(document(PLAIN))).score == 0.0
