"""Tests for the Zomato merchant tax-invoice parser, against the synthetic fixtures.

Bulk checks run in-process on the extracted document (``parse_document``), because the
sandbox child is invisible to coverage and costs about a second per spawn. The real sandbox
path is still exercised once per fixture: ``test_sandboxed_outcome_equals_in_process`` proves
it returns exactly the same outcome.
"""

from collections.abc import Callable
from dataclasses import replace
from functools import cache
from pathlib import Path

import pytest
from tests.fixtures.synth.build_all import FIXTURE_DIR, SPECS
from tests.fixtures.synth.generate import FAKE_PII_MARKERS, build_simple_pdf
from tests.golden import comparable, load_expected

from app.parsers.base import UnsupportedDocKind
from app.parsers.document import ExtractedDocument, Line, Word, load_document
from app.parsers.fingerprint import layout_fingerprint
from app.parsers.models import (
    ChargeKind,
    DiscountFunder,
    DocKind,
    LineKind,
    ParsedInvoice,
    ReviewReason,
    TaxComponent,
)
from app.parsers.pipeline import ErrorCode, ParseOutcome, parse_document
from app.parsers.registry import default_registry
from app.parsers.sandbox import parse_pdf_sandboxed
from app.parsers.zomato import labels
from app.parsers.zomato.merchant_invoice import ZomatoMerchantInvoiceParser

FIXTURES = sorted(SPECS)
PARSER = ZomatoMerchantInvoiceParser()

PLATFORM_FEE_LINES = [
    "Tax Invoice",
    "Zomato Limited",
    "Invoice Number: ZPF0000000001",
    "Invoice Date: 20/04/2022",
    "Order ID: 7000000099",
    "Platform Fee ₹10.00",
    "CGST @ 9% ₹0.90",
    "SGST @ 9% ₹0.90",
]


def pdf_path(name: str) -> Path:
    return FIXTURE_DIR / f"{name}.pdf"


@cache
def extracted(name: str) -> ExtractedDocument:
    return load_document(pdf_path(name).read_bytes())


@cache
def outcome_of(name: str) -> ParseOutcome:
    return parse_document(extracted(name), default_registry())


def invoice_of(name: str) -> ParsedInvoice:
    invoice = outcome_of(name).invoice
    assert invoice is not None
    return invoice


# --- Editing ``zomato_basic`` word by word, to build damaged documents -----------------------

WordEdit = Callable[[Word], Word | None]
DAMAGE_BASE = "zomato_basic"


def parse_edited(edit: WordEdit) -> ParsedInvoice:
    """Parse ``zomato_basic`` after rewriting (or dropping, on ``None``) each of its words."""
    pages = []
    for page in extracted(DAMAGE_BASE).pages:
        lines: list[Line] = []
        for line in page.lines:
            words = tuple(w for w in (edit(word) for word in line.words) if w is not None)
            if words:
                text = " ".join(word.text for word in words)
                lines.append(replace(line, text=text, words=words))
        pages.append(replace(page, lines=tuple(lines)))
    return PARSER.parse(replace(extracted(DAMAGE_BASE), pages=tuple(pages)))


def line_tops(prefix: str) -> set[float]:
    """Heights of the ``zomato_basic`` lines starting with ``prefix``."""
    tops = {
        line.top
        for page in extracted(DAMAGE_BASE).pages
        for line in page.lines
        if line.text.startswith(prefix)
    }
    assert tops, prefix
    return tops


def on_any(word: Word, tops: set[float]) -> bool:
    return any(abs(word.top - top) < 1 for top in tops)


def retext(old: str, new: str | None, *, on_line: str = "") -> WordEdit:
    """Rewrite (or drop, on ``None``) word ``old`` on lines starting with ``on_line``."""
    tops = line_tops(on_line)

    def edit(word: Word) -> Word | None:
        if word.text != old or not on_any(word, tops):
            return word
        return None if new is None else replace(word, text=new)

    return edit


def drop_line(prefix: str) -> WordEdit:
    """Remove the whole line starting with ``prefix``."""
    tops = line_tops(prefix)
    return lambda word: None if on_any(word, tops) else word


# --- Golden comparison and the real sandbox path -------------------------------------------


@pytest.mark.parametrize("name", FIXTURES)
def test_parse_matches_golden(name: str) -> None:
    expected = load_expected(pdf_path(name))
    # Dicts, so a failure shows a field-by-field diff.
    assert comparable(invoice_of(name)).model_dump() == expected.model_dump()


@pytest.mark.parametrize("name", FIXTURES)
def test_status_follows_review_reasons(name: str) -> None:
    expected = load_expected(pdf_path(name))
    outcome = outcome_of(name)
    assert outcome.status == ("needs_review" if expected.review_reasons else "parsed")
    assert outcome.error_code is None


@pytest.mark.parametrize("name", FIXTURES)
def test_fixture_fingerprints_are_known(name: str) -> None:
    """So ``new_fingerprint`` never appears for a fixture (ruling R9)."""
    invoice = invoice_of(name)
    assert invoice.layout_fingerprint in PARSER.known_fingerprints
    assert ReviewReason.NEW_FINGERPRINT not in invoice.review_reasons


@pytest.mark.parametrize("name", FIXTURES)
def test_sandboxed_outcome_equals_in_process(name: str) -> None:
    assert parse_pdf_sandboxed(pdf_path(name).read_bytes()) == outcome_of(name)


@pytest.mark.parametrize("name", FIXTURES)
def test_parser_metadata(name: str) -> None:
    invoice = invoice_of(name)
    assert invoice.parser_version == "zomato-merchant-1.0.0"
    assert invoice.doc_kind is DocKind.MERCHANT_TAX_INVOICE
    assert invoice.confidence == (0.8 if invoice.review_reasons else 1.0)


# --- Specific behaviours ---------------------------------------------------------------------


def test_wrapped_item_name_joined() -> None:
    names = [item.raw_name for item in invoice_of("zomato_wrapped_names").items]
    assert names == [item.name for item in SPECS["zomato_wrapped_names"].items]


def test_repeated_table_header_on_page_two_is_not_an_item() -> None:
    items = invoice_of("zomato_multipage").items
    assert [item.line_no for item in items] == list(range(1, 15))
    assert not any(item.raw_name.startswith("Description") for item in items)
    assert items[7].raw_name == "Test Dish 08"  # first row of page 2


def test_unicode_names_preserved() -> None:
    names = [item.raw_name.encode() for item in invoice_of("zomato_unicode_names").items]
    assert names == [n.encode() for n in ("पनीर टिक्का", "दाल मखनी", "Chocolate Shake ★")]


@pytest.mark.parametrize("name", FIXTURES)
def test_no_customer_pii_anywhere(name: str) -> None:
    outcome = outcome_of(name)
    assert outcome.snapshot is not None
    dumped = outcome.model_dump_json()
    for marker in FAKE_PII_MARKERS:
        assert marker not in dumped


@pytest.mark.parametrize("name", FIXTURES)
def test_snapshot_reparse_identical(name: str) -> None:
    snapshot = outcome_of(name).snapshot
    assert snapshot is not None
    reparsed = parse_document(ExtractedDocument.from_json(snapshot.to_json()), default_registry())
    assert reparsed.invoice == outcome_of(name).invoice


def test_missing_order_id_needs_review() -> None:
    outcome = outcome_of("zomato_missing_order_id")
    assert outcome.status == "needs_review"
    assert outcome.invoice is not None
    assert outcome.invoice.external_order_id == ""
    assert outcome.invoice.review_reasons == [ReviewReason.MISSING_FIELD]


def test_unknown_charge_label_needs_review() -> None:
    """Ruling R11: an unmapped label is kept as ``other`` AND flagged, never guessed."""
    invoice = invoice_of("zomato_unknown_charge_label")
    assert invoice.review_reasons == [ReviewReason.UNKNOWN_CHARGE_LABEL]
    others = [charge for charge in invoice.charges if charge.kind is ChargeKind.OTHER]
    assert [(c.label_raw, c.amount) for c in others] == [("Handling Fee", 2500)]


def test_tax_components() -> None:
    taxes = [c for c in invoice_of("zomato_basic").charges if c.kind is ChargeKind.TAX]
    assert [(t.tax_component, t.tax_rate_bp, t.taxed_charge_kind) for t in taxes] == [
        (TaxComponent.CGST, 250, None),
        (TaxComponent.SGST, 250, None),
    ]
    assert [t.label_raw for t in taxes] == ["CGST @ 2.5%", "SGST @ 2.5%"]


def test_coupon_discount_funder() -> None:
    discounts = [
        c for c in invoice_of("zomato_coupon_discount").charges if c.kind is ChargeKind.DISCOUNT
    ]
    assert [(d.amount, d.discount_funder) for d in discounts] == [
        (-5000, DiscountFunder.MERCHANT),
        (-2000, DiscountFunder.PLATFORM),
    ]


def test_addons_and_combo_components_point_at_their_parent() -> None:
    items = invoice_of("zomato_addons_combo").items
    assert [(i.line_kind, i.parent_line_no, i.raw_name) for i in items] == [
        (LineKind.ITEM, None, "Paneer Pizza"),
        (LineKind.ADDON, 1, "Extra Cheese"),
        (LineKind.ITEM, None, "Family Meal Combo"),
        (LineKind.COMBO_COMPONENT, 3, "Butter Naan"),
        (LineKind.COMBO_COMPONENT, 3, "Dal Makhani"),
    ]


def test_variant_split_from_name() -> None:
    items = invoice_of("zomato_qty_variants").items
    assert [(i.raw_name, i.variant_raw) for i in items] == [
        ("Chicken Biryani", "Half"),
        ("Chicken Biryani", "Full"),
    ]


def test_detect_scores() -> None:
    merchant = PARSER.detect(extracted("zomato_basic"))
    assert merchant.score >= 0.9
    assert merchant.doc_kind is DocKind.MERCHANT_TAX_INVOICE
    plain = load_document(build_simple_pdf(["Monthly electricity bill", "Amount due 500.00"]))
    assert PARSER.detect(plain).score < 0.6


def test_platform_fee_invoice_is_detected_as_such() -> None:
    detection = PARSER.detect(load_document(build_simple_pdf(PLATFORM_FEE_LINES)))
    assert detection.doc_kind is DocKind.PLATFORM_FEE_INVOICE
    assert detection.score >= 0.6


def test_platform_fee_unsupported() -> None:
    """Task 10 moved to SP2: the document is recognised, then refused with a clear code."""
    outcome = parse_pdf_sandboxed(build_simple_pdf(PLATFORM_FEE_LINES))
    assert outcome == ParseOutcome.failed(ErrorCode.UNSUPPORTED_INVOICE_TYPE)


def test_parse_refuses_platform_fee_invoice() -> None:
    with pytest.raises(UnsupportedDocKind):
        PARSER.parse(load_document(build_simple_pdf(PLATFORM_FEE_LINES)))


def test_platform_fee_charge_on_merchant_invoice_stays_merchant() -> None:
    """Both platform-fee anchors on a restaurant's invoice do not make it a platform-fee one."""
    lines = ["Tax Invoice on behalf of Test Kitchen", *PLATFORM_FEE_LINES]
    detection = PARSER.detect(load_document(build_simple_pdf(lines)))
    assert detection.doc_kind is DocKind.MERCHANT_TAX_INVOICE


def test_redaction_labels_are_the_zomato_labels() -> None:
    assert PARSER.redaction_labels() is labels.REDACTION_LABELS


def test_default_registry_selects_the_zomato_parser() -> None:
    selected = default_registry().select(extracted("zomato_basic"))
    assert selected is not None
    assert isinstance(selected[0], ZomatoMerchantInvoiceParser)


def test_fingerprint_is_the_layout_fingerprint() -> None:
    expected = layout_fingerprint(extracted("zomato_basic"), labels.MERCHANT_INVOICE_ANCHORS)
    assert invoice_of("zomato_basic").layout_fingerprint == expected


# --- Damaged documents: flagged for review, never guessed ----------------------------------


@pytest.mark.parametrize(
    ("edit", "reasons"),
    [
        pytest.param(drop_line("Invoice Date"), [ReviewReason.MISSING_FIELD], id="no-date"),
        pytest.param(
            retext("20", "99", on_line="Invoice Date"),
            [ReviewReason.MISSING_FIELD],
            id="unparseable-date",
        ),
        pytest.param(
            drop_line("Tax Invoice on behalf of"), [ReviewReason.MISSING_FIELD], id="no-merchant"
        ),
        pytest.param(
            drop_line("Grand Total"),
            [ReviewReason.MISSING_FIELD, ReviewReason.ARITHMETIC_MISMATCH],
            id="no-grand-total",
        ),
        pytest.param(
            retext("₹357.00", "₹3x7.00", on_line="Grand Total"),
            [ReviewReason.MISSING_FIELD, ReviewReason.ARITHMETIC_MISMATCH],
            id="unparseable-grand-total",
        ),
        pytest.param(
            retext("₹357.00", None, on_line="Grand Total"),
            [ReviewReason.MISSING_FIELD, ReviewReason.ARITHMETIC_MISMATCH],
            id="grand-total-without-amount",
        ),
        pytest.param(
            retext("₹250.00", "₹2x0.00", on_line="Chicken Dum Biryani"),
            [ReviewReason.MISSING_FIELD, ReviewReason.ARITHMETIC_MISMATCH],
            id="unparseable-item-amount",
        ),
        pytest.param(
            retext("1", "one", on_line="Chicken Dum Biryani"),
            [ReviewReason.MISSING_FIELD, ReviewReason.ARITHMETIC_MISMATCH],
            id="unparseable-quantity",
        ),
        pytest.param(
            retext("Chicken", "Add:", on_line="Chicken Dum Biryani"),
            [ReviewReason.MISSING_FIELD, ReviewReason.ARITHMETIC_MISMATCH],
            id="addon-before-any-item",
        ),
        pytest.param(
            retext("₹250.00", None, on_line="Chicken Dum Biryani"),
            [ReviewReason.MISSING_FIELD, ReviewReason.ARITHMETIC_MISMATCH],
            id="item-row-without-amount",
        ),
        pytest.param(
            retext("Butter", "Includes:", on_line="Butter Naan"),
            [ReviewReason.MISSING_FIELD, ReviewReason.ARITHMETIC_MISMATCH],
            id="priced-combo-component",
        ),
        pytest.param(
            retext("₹8.50", None, on_line="SGST"),
            [ReviewReason.MISSING_FIELD, ReviewReason.ARITHMETIC_MISMATCH],
            id="text-only-summary-row",
        ),
        pytest.param(
            retext("₹8.50", "₹8.5x", on_line="CGST"),
            [ReviewReason.MISSING_FIELD, ReviewReason.ARITHMETIC_MISMATCH],
            id="unparseable-charge-amount",
        ),
        pytest.param(
            retext("2.5%", "2.555%", on_line="CGST"),
            [ReviewReason.UNKNOWN_CHARGE_LABEL],
            id="tax-rate-not-whole-basis-points",
        ),
        pytest.param(
            # No table: no items, no charges and the stand-in total 0, so the sum agrees.
            retext("Description", "Item"),
            [ReviewReason.MISSING_FIELD],
            id="no-table-header",
        ),
    ],
)
def test_damaged_document_needs_review(edit: WordEdit, reasons: list[ReviewReason]) -> None:
    assert parse_edited(edit).review_reasons == reasons


def test_orphan_continuation_line_is_flagged() -> None:
    """A name line before any item has nothing to join, so it cannot be read."""
    tops = line_tops("Chicken Dum Biryani")
    numbers = {"1", "₹250.00"}
    invoice = parse_edited(lambda w: None if w.text in numbers and on_any(w, tops) else w)
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons
    assert [item.raw_name for item in invoice.items] == ["Butter Naan"]


def test_missing_values_use_flagged_stand_ins() -> None:
    assert parse_edited(drop_line("Grand Total")).grand_total == 0
    assert parse_edited(drop_line("Invoice Date")).ordered_at.year == 1970
    assert parse_edited(drop_line("Tax Invoice on behalf of")).merchant is None
