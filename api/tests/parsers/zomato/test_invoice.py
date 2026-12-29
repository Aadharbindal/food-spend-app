"""Tests for the Zomato invoice parser (merchant + platform-fee parts), on synthetic fixtures.

Bulk checks run in-process on the extracted document (``parse_document``), because the
sandbox child is invisible to coverage and costs about a second per spawn. The real sandbox
path is still exercised once per fixture: ``test_sandboxed_outcome_equals_in_process`` proves
it returns exactly the same outcome. Damaged documents are built by editing the extracted lines
of a fixture, so every rule is tested against the real geometry of the layout.
"""

from collections.abc import Callable
from dataclasses import replace
from functools import cache
from pathlib import Path

import pytest
from tests.fixtures.synth.build_all import FIXTURE_DIR, SPECS
from tests.fixtures.synth.generate import (
    CUSTOMER_ADDRESS,
    CUSTOMER_NAME,
    FAKE_PII_MARKERS,
    build_simple_pdf,
)
from tests.golden import comparable, load_expected
from tests.zomato_regions import Region, allow_listed, regions

from app.parsers.base import UnsupportedDocKind
from app.parsers.document import ExtractedDocument, Line, Word, load_document
from app.parsers.fingerprint import layout_fingerprint
from app.parsers.models import (
    ChargeKind,
    DiscountFunder,
    DocKind,
    ParsedInvoice,
    ReviewReason,
    TaxComponent,
)
from app.parsers.pipeline import ErrorCode, ParseOutcome, parse_document
from app.parsers.redaction import redact_document
from app.parsers.registry import default_registry
from app.parsers.sandbox import parse_pdf_sandboxed
from app.parsers.validation import compute_confidence
from app.parsers.zomato import labels
from app.parsers.zomato.checks import round_off_limit
from app.parsers.zomato.invoice import PARSER_VERSION, ZomatoInvoiceParser

FIXTURES = sorted(SPECS)
PARSER = ZomatoInvoiceParser()
WRAPPED_NAMES = "zomato_wrapped_names"
MISSING = [ReviewReason.MISSING_FIELD]
MISMATCH = [ReviewReason.ARITHMETIC_MISMATCH]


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


# --- Golden comparison and the real sandbox path -------------------------------------------


@pytest.mark.parametrize("name", FIXTURES)
def test_parse_matches_golden(name: str) -> None:
    assert comparable(invoice_of(name)) == load_expected(pdf_path(name))


@pytest.mark.parametrize("name", FIXTURES)
def test_status_follows_review_reasons(name: str) -> None:
    outcome = outcome_of(name)
    expected = "needs_review" if SPECS[name].review_reasons else "parsed"
    assert outcome.status == expected


@pytest.mark.parametrize("name", FIXTURES)
def test_fixture_fingerprints_are_known(name: str) -> None:
    assert invoice_of(name).layout_fingerprint in PARSER.known_fingerprints
    assert ReviewReason.NEW_FINGERPRINT not in invoice_of(name).review_reasons


@pytest.mark.parametrize("name", FIXTURES)
def test_sandboxed_outcome_equals_in_process(name: str) -> None:
    assert parse_pdf_sandboxed(pdf_path(name).read_bytes()) == outcome_of(name)


@pytest.mark.parametrize("name", FIXTURES)
def test_parser_metadata(name: str) -> None:
    invoice = invoice_of(name)
    assert invoice.parser_version == PARSER_VERSION
    assert invoice.confidence == compute_confidence(invoice.review_reasons)


# --- Safety: personal data and snapshots ----------------------------------------------------


@pytest.mark.parametrize("name", FIXTURES)
def test_no_customer_pii_anywhere(name: str) -> None:
    """Checks the outcome and the redacted document, which is the snapshot even for a fixture
    whose snapshot is skipped."""
    dumped = outcome_of(name).model_dump_json() + redacted(name).to_json()
    for marker in FAKE_PII_MARKERS:
        assert marker not in dumped


@pytest.mark.parametrize("name", FIXTURES)
def test_snapshot_reparse_identical(name: str) -> None:
    outcome = outcome_of(name)
    assert outcome.snapshot is not None
    snapshot = ExtractedDocument.from_json(outcome.snapshot.to_json())
    assert parse_document(snapshot, default_registry()).invoice == outcome.invoice


V1_SNAPSHOT = Path(__file__).parents[2] / "fixtures" / "snapshots" / "v1_zomato_single_item.json"


def redacted(name: str) -> ExtractedDocument:
    return redact_document(extracted(name), labels.REDACTION_LABELS)


def test_v1_snapshot_fixture_reparses_to_the_same_invoice() -> None:
    """The committed v1 file must stay loadable: it is what stored snapshots look like. It was
    made before redaction kept the city, so that alone is missing."""
    stored = ExtractedDocument.from_json(V1_SNAPSHOT.read_text(encoding="utf-8"))
    expected = PARSER.parse(redacted("zomato_single_item")).invoice.model_dump()
    expected["merchant"]["city"] = None
    assert PARSER.parse(stored).invoice.model_dump() == expected


@pytest.mark.parametrize("name", FIXTURES)
def test_snapshot_json_round_trip_does_not_change_the_invoice(name: str) -> None:
    """Rounding coordinates to 2 decimals must not move any parse result."""
    snapshot = redacted(name)
    stored = ExtractedDocument.from_json(snapshot.to_json())
    assert PARSER.parse(stored).invoice.model_dump() == PARSER.parse(snapshot).invoice.model_dump()


# --- What the fixtures exercise ---------------------------------------------------------------


def item_names(invoice: ParsedInvoice) -> list[tuple[str, str | None]]:
    return [(item.raw_name, item.variant_raw) for item in invoice.items]


def test_combined_document_is_one_invoice() -> None:
    invoice = invoice_of("zomato_single_item")
    assert invoice.doc_kind is DocKind.COMBINED
    # Total Value 151.20 + platform Total 14.16 (both printed): what the user paid.
    assert invoice.grand_total == 15120 + 1416


def test_wrapped_names_joined_around_their_numbers() -> None:
    assert item_names(invoice_of("zomato_wrapped_names")) == [
        ("Hyderabadi Chicken Dum Biryani Family Pack", None),
        ("Paneer Butter Masala With Naan And Raita Combo", None),
        ("Veg Club Sandwich", "Half"),
    ]


def test_unicode_names_preserved() -> None:
    names = [name for name, _ in item_names(invoice_of("zomato_unicode_names"))]
    assert names == ["पनीर टिक्का", "दाल मखनी", "Vanilla Shake ★"]


def test_items_keep_gross_value_and_unit_price() -> None:
    invoice = invoice_of("zomato_packaging_charge")
    assert [(i.quantity, i.unit_price, i.line_total) for i in invoice.items] == [
        (4, 2000, 8000),
        (1, 14000, 14000),
        (1, 12000, 12000),
    ]


def test_discount_is_one_aggregated_charge_with_unknown_funder() -> None:
    discounts = [
        c for c in invoice_of("zomato_packaging_charge").charges if c.kind is ChargeKind.DISCOUNT
    ]
    assert len(discounts) == 1
    assert discounts[0].amount == -(800 + 1600)
    assert discounts[0].discount_funder is DiscountFunder.UNKNOWN


def test_no_discount_charge_without_a_discount() -> None:
    kinds = [c.kind for c in invoice_of("zomato_pay_on_delivery").charges]
    assert ChargeKind.DISCOUNT not in kinds


def test_tax_components() -> None:
    taxes = [
        (c.label_raw, c.tax_component, c.tax_rate_bp, c.taxed_charge_kind)
        for c in invoice_of("zomato_packaging_charge").charges
        if c.kind is ChargeKind.TAX
    ]
    assert taxes == [
        ("CGST (INR)", TaxComponent.CGST, 250, None),
        ("SGST (INR)", TaxComponent.SGST, 250, None),
        ("CGST (INR)", TaxComponent.CGST, 250, ChargeKind.PACKAGING),
        ("SGST (INR)", TaxComponent.SGST, 250, ChargeKind.PACKAGING),
        ("CGST", TaxComponent.CGST, None, ChargeKind.PLATFORM),
        ("SGST", TaxComponent.SGST, None, ChargeKind.PLATFORM),
    ]


def test_pay_on_delivery_fee_is_a_payment_fee() -> None:
    charges = invoice_of("zomato_pay_on_delivery").charges
    fee = next(c for c in charges if c.label_raw == "Pay on delivery fee")
    assert (fee.kind, fee.amount) == (ChargeKind.PAYMENT_FEE, 300)
    taxed = {c.taxed_charge_kind for c in charges if c.kind is ChargeKind.TAX}
    assert ChargeKind.PAYMENT_FEE in taxed


def test_unknown_charge_label_needs_review() -> None:
    invoice = invoice_of("zomato_unknown_charge_label")
    assert invoice.review_reasons == [ReviewReason.UNKNOWN_CHARGE_LABEL]
    other = [(c.label_raw, c.amount) for c in invoice.charges if c.kind is ChargeKind.OTHER]
    assert other == [("Restaurant Handling Charge", 2000)]


def test_one_paisa_rounding_is_accepted_and_two_paisa_is_not() -> None:
    assert invoice_of("zomato_rounding_one_paisa").review_reasons == []
    assert invoice_of("zomato_rounding_two_paisa").review_reasons == MISMATCH


def test_unrounded_platform_total_is_what_was_paid_to_the_paisa() -> None:
    """The newer platform page prints 14.90 + 18% as 17.582; the user paid 17.58."""
    invoice = invoice_of(UNROUNDED)
    assert invoice.review_reasons == []
    assert invoice.grand_total == 15120 + 1758


def test_wrapped_table_header_needs_its_lower_line() -> None:
    """Without "(Rate) (INR) ..." under it, the short header is some other table's."""
    assert invoice_of(WRAPPED_HEADER).review_reasons == []
    outcome = outcome_after(WRAPPED_HEADER, drop("(Rate)", page=1))
    assert outcome.invoice is not None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is None


def test_merchant_total_with_three_decimals_is_not_read() -> None:
    """Only the platform Total was ever printed unrounded."""
    invoice = invoice_after(SINGLE, retext("Total Value", "151.20", "151.201"))
    assert invoice.grand_total is None
    assert invoice.review_reasons == MISSING


def test_missing_order_id_needs_review_and_date_falls_back_to_invoice_date() -> None:
    invoice = invoice_of("zomato_missing_order_id")
    assert invoice.external_order_id == ""
    assert invoice.review_reasons == MISSING
    assert invoice.ordered_at == SPECS["zomato_missing_order_id"].ordered_on


def test_merchant_only_document() -> None:
    invoice = invoice_of("zomato_merchant_only")
    assert invoice.doc_kind is DocKind.MERCHANT_TAX_INVOICE
    assert not [c for c in invoice.charges if c.kind is ChargeKind.PLATFORM]


def test_unregistered_restaurant_has_no_gstin() -> None:
    merchant = invoice_of("zomato_single_item").merchant
    assert merchant is not None
    assert (merchant.gstin, merchant.city, merchant.state) == (None, "Jaipur", None)


# --- Detection and wiring ---------------------------------------------------------------------


def test_detect_scores() -> None:
    combined = PARSER.detect(extracted("zomato_single_item"))
    assert (combined.score, combined.doc_kind) == (1.0, DocKind.COMBINED)
    merchant = PARSER.detect(extracted("zomato_merchant_only"))
    assert (merchant.score, merchant.doc_kind) == (1.0, DocKind.MERCHANT_TAX_INVOICE)
    plain = load_document(build_simple_pdf(["Hello, this is not an invoice"]))
    assert PARSER.detect(plain).score < 0.6


def platform_page_only(name: str = "zomato_single_item") -> ExtractedDocument:
    doc = extracted(name)
    return replace(doc, pages=doc.pages[1:])


def test_platform_fee_only_document_is_unsupported() -> None:
    doc = platform_page_only()
    detection = PARSER.detect(doc)
    assert (detection.score, detection.doc_kind) == (1.0, DocKind.PLATFORM_FEE_INVOICE)
    with pytest.raises(UnsupportedDocKind):
        PARSER.parse(doc)
    outcome = parse_document(doc, default_registry())
    assert outcome == ParseOutcome.failed(ErrorCode.UNSUPPORTED_INVOICE_TYPE)


def test_other_platforms_gst_invoice_is_not_claimed() -> None:
    swiggy_like = [
        "Tax Invoice",
        "Swiggy Limited",
        "Restaurant Name: Sample Diner",
        "Particulars Gross value Discount Net value Total",
        "Item(s) Total 100.00 0.00 100.00 105.00",
        "Total Value 100.00 105.00",
    ]
    assert PARSER.detect(load_document(build_simple_pdf(swiggy_like))).score == 0.0
    outcome = parse_pdf_sandboxed(build_simple_pdf(swiggy_like))
    assert outcome == ParseOutcome.failed(ErrorCode.NOT_SUPPORTED_INVOICE)


def test_redaction_labels_are_the_zomato_labels() -> None:
    assert PARSER.redaction_labels() is labels.REDACTION_LABELS


def test_default_registry_selects_the_zomato_parser() -> None:
    selected = default_registry().select(extracted("zomato_single_item"))
    assert selected is not None
    assert isinstance(selected[0], ZomatoInvoiceParser)


def test_fingerprint_is_the_layout_fingerprint() -> None:
    doc = extracted("zomato_single_item")
    assert invoice_of("zomato_single_item").layout_fingerprint == layout_fingerprint(
        doc, labels.FINGERPRINT_ANCHORS
    )


# --- Damaged documents: editing the extracted lines of a fixture ------------------------------

LineEdit = Callable[[int, list[Line]], list[Line]]
TABLE_X0 = 48.0  # left edge of the merchant table text in every fixture
CHAR_WIDTH_PT = 3.9


def make_line(text: str, top: float, x0: float = TABLE_X0) -> Line:
    """A line of left-aligned words, all left of the number columns."""
    words: list[Word] = []
    x = x0
    for piece in text.split():
        words.append(Word(piece, x, top, x + CHAR_WIDTH_PT * len(piece), top + 7))
        x = words[-1].x1 + 2
    return Line(text, tuple(words), top, top + 7)


def edit_lines(name: str, edit: LineEdit) -> ExtractedDocument:
    doc = extracted(name)
    pages = tuple(replace(p, lines=tuple(edit(p.number, list(p.lines)))) for p in doc.pages)
    return replace(doc, pages=pages)


def chain(*edits: LineEdit) -> LineEdit:
    def edit(page: int, lines: list[Line]) -> list[Line]:
        for step in edits:
            lines = step(page, lines)
        return lines

    return edit


def drop(prefix: str, page: int | None = None) -> LineEdit:
    """Remove the lines starting with ``prefix`` (on ``page``, or on every page)."""

    def edit(number: int, lines: list[Line]) -> list[Line]:
        if page is not None and number != page:
            return lines
        return [line for line in lines if not line.text.startswith(prefix)]

    return edit


def retext(prefix: str, old: str, new: str, page: int | None = None) -> LineEdit:
    """On lines starting with ``prefix``, rewrite every word ``old`` as ``new`` (same place)."""

    def rewrite(line: Line) -> Line:
        words = tuple(replace(w, text=new) if w.text == old else w for w in line.words)
        return replace(line, text=" ".join(w.text for w in words), words=words)

    def edit(number: int, lines: list[Line]) -> list[Line]:
        if page is not None and number != page:
            return lines
        return [rewrite(line) if line.text.startswith(prefix) else line for line in lines]

    return edit


def drop_word(prefix: str, word: str) -> LineEdit:
    """On lines starting with ``prefix``, remove every word ``word``."""

    def edit(_page: int, lines: list[Line]) -> list[Line]:
        out: list[Line] = []
        for line in lines:
            if line.text.startswith(prefix):
                words = tuple(w for w in line.words if w.text != word)
                line = replace(line, text=" ".join(w.text for w in words), words=words)
            out.append(line)
        return out

    return edit


def shifted(line: Line, dx: float = 0, dy: float = 0) -> Line:
    words = tuple(
        replace(w, x0=w.x0 + dx, x1=w.x1 + dx, top=w.top + dy, bottom=w.bottom + dy)
        for w in line.words
    )
    return replace(line, words=words, top=line.top + dy, bottom=line.bottom + dy)


def move(prefix: str, dx: float = 0, dy: float = 0) -> LineEdit:
    def edit(_page: int, lines: list[Line]) -> list[Line]:
        return [shifted(ln, dx, dy) if ln.text.startswith(prefix) else ln for ln in lines]

    return edit


def insert_after(
    prefix: str, text: str, dy: float, x0: float = TABLE_X0, page: int = 1
) -> LineEdit:
    """Insert a text line ``dy`` points below the first line starting with ``prefix``."""

    def edit(number: int, lines: list[Line]) -> list[Line]:
        if number != page:
            return lines
        at = next(i for i, line in enumerate(lines) if line.text.startswith(prefix))
        new = make_line(text, lines[at].top + dy, x0)
        return sorted([*lines, new], key=lambda line: line.top)

    return edit


def outcome_after(name: str, edit: LineEdit) -> ParseOutcome:
    return parse_document(edit_lines(name, edit), default_registry())


def invoice_after(name: str, edit: LineEdit) -> ParsedInvoice:
    """The parser's own result: edits that remove an anchor also change the fingerprint, and
    ``new_fingerprint`` (added by the pipeline) is not what these tests are about."""
    return PARSER.parse(edit_lines(name, edit)).invoice


SINGLE = "zomato_single_item"
UNROUNDED = "zomato_unrounded_platform_total"
WRAPPED_HEADER = "zomato_wrapped_table_header"
PACKAGING = "zomato_packaging_charge"
SETTLED = "Amount of"


def rewrite_line(old: str, new: str) -> LineEdit:
    """Replace the whole line ``old`` with ``new`` at the same place."""

    def edit(_page: int, lines: list[Line]) -> list[Line]:
        return [
            make_line(new, line.top, line.words[0].x0) if line.text == old else line
            for line in lines
        ]

    return edit


@pytest.mark.parametrize("name", FIXTURES)
def test_fixture_names_never_look_suspect(name: str) -> None:
    """Even the wrapped-names fixture: its continuation lines read like dish names."""
    assert PARSER.parse(extracted(name)).suspect_wrapped_names is False
    assert outcome_of(name).snapshot_status == "stored"


def test_wrapped_name_with_an_instruction_like_continuation_skips_the_snapshot() -> None:
    edit = rewrite_line("Biryani Family Pack", "please ring bell")
    outcome = outcome_after(WRAPPED_NAMES, edit)
    assert PARSER.parse(edit_lines(WRAPPED_NAMES, edit)).suspect_wrapped_names is True
    assert outcome.status == "parsed"  # no review reason for this alone
    assert outcome.snapshot is None
    assert outcome.snapshot_status == "skipped_wrapped_name"


@pytest.mark.parametrize(
    ("name", "edit", "reasons"),
    [
        pytest.param(
            SINGLE, retext(SETTLED, "151.20", "151.21", page=1), MISMATCH, id="settled-amount"
        ),
        pytest.param(
            SINGLE,
            retext(SETTLED, "14.16", "14.17", page=2),
            MISMATCH,
            id="platform-settled-amount-without-rupee-sign",
        ),
        pytest.param(
            SINGLE,
            retext(SETTLED, "8000000001", "8000000002", page=2),
            MISSING,
            id="order-ids-disagree",
        ),
        pytest.param(
            SINGLE,
            retext(SETTLED, "2026-10-01.", "2026-10-02.", page=2),
            MISSING,
            id="order-dates-disagree",
        ),
        pytest.param(
            SINGLE,
            retext(SETTLED, "2026-10-01.", "2026-13-01.", page=1),
            MISSING,
            id="order-date-unreadable",
        ),
        pytest.param(SINGLE, drop(SETTLED, page=1), MISSING, id="no-merchant-settled-line"),
        pytest.param(SINGLE, drop("Restaurant Name"), MISSING, id="no-restaurant-name"),
        pytest.param(SINGLE, drop("Item(s) Total"), MISSING, id="no-items-total"),
        pytest.param(SINGLE, drop("Total Value"), MISSING, id="no-total-value"),
        pytest.param(SINGLE, drop("Total ", page=2), MISSING, id="no-platform-total"),
        pytest.param(SINGLE, drop("Particulars"), MISSING, id="no-merchant-table-header"),
        pytest.param(
            SINGLE, retext("1 x", "144.00", "144.01"), MISMATCH, id="net-not-gross-minus-discount"
        ),
        pytest.param(SINGLE, retext("1 x", "3.60", "3.61"), MISMATCH, id="tax-off-rate"),
        pytest.param(
            SINGLE, retext("Item(s) Total", "3.60", "3.61"), MISMATCH, id="items-total-tax"
        ),
        pytest.param(
            SINGLE, retext("Total Value", "151.20", "151.21"), MISMATCH, id="total-value-total"
        ),
        pytest.param(
            SINGLE, retext("1 Platform", "14.16", "14.18"), MISMATCH, id="platform-row-total"
        ),
        pytest.param(
            SINGLE, retext("Total ", "1.08", "1.09", page=2), MISMATCH, id="platform-total-tax"
        ),
        pytest.param(SINGLE, retext("1 x", "1", "7"), MISMATCH, id="gross-not-divisible-by-qty"),
        pytest.param(
            SINGLE, retext("1 x", "2.50%", "2.505%"), [*MISSING, *MISMATCH], id="rate-not-whole-bp"
        ),
        pytest.param(
            SINGLE, retext("1 x", "144.00", "144.0x"), [*MISSING, *MISMATCH], id="unreadable-number"
        ),
        pytest.param(
            SINGLE,
            retext("1 Platform", "1", "2", page=2),
            [*MISSING, *MISMATCH],
            id="platform-serial",
        ),
        pytest.param(
            SINGLE, retext("Total Value", "151.20", "x"), MISSING, id="unreadable-total-value"
        ),
        pytest.param(
            SINGLE, retext(SETTLED, "151.20", "15x.20", page=1), MISSING, id="unreadable-settled"
        ),
        pytest.param(
            SINGLE, retext("Total ", "14.16", "x", page=2), MISSING, id="unreadable-platform-total"
        ),
        pytest.param(
            SINGLE, retext("1 x", "2.50%", "2.50"), [*MISSING, *MISMATCH], id="rate-without-percent"
        ),
        pytest.param(SINGLE, drop_word("Item(s) Total", "96.00"), MISSING, id="items-total-short"),
        pytest.param(
            SINGLE,
            retext("Sr.No", "Particulars", "PARTICULARS", page=2),
            MISSING,
            id="platform-header-variant",
        ),
    ],
)
def test_damaged_document_needs_review(
    name: str, edit: LineEdit, reasons: list[ReviewReason]
) -> None:
    assert invoice_after(name, edit).review_reasons == reasons


def test_missing_values_are_none_not_stand_ins() -> None:
    no_total = invoice_after(SINGLE, drop("Total Value"))
    assert no_total.grand_total is None
    no_dates = invoice_after(SINGLE, chain(drop(SETTLED), drop("Invoice Date")))
    assert (no_dates.ordered_at, no_dates.ordered_at_precision, no_dates.external_order_id) == (
        None,
        None,
        "",
    )
    assert invoice_after(SINGLE, drop("Restaurant Name")).merchant is None


@pytest.mark.parametrize("label", ["Restaurant GSTIN", "Restaurant FSSAI"])
def test_missing_gstin_or_fssai_line_is_flagged(label: str) -> None:
    """Every real sample prints both lines; a missing one is never guessed, and a missing
    GSTIN is not read as "UNREGISTERED" (no state is derived either)."""
    invoice = invoice_after(SINGLE, drop(label))
    assert invoice.review_reasons == [ReviewReason.MISSING_FIELD]
    assert invoice.merchant is not None
    if label == "Restaurant GSTIN":
        assert (invoice.merchant.gstin, invoice.merchant.state) == (None, None)
    else:
        assert invoice.merchant.fssai is None


def test_stray_line_above_the_first_item_is_flagged_not_glued() -> None:
    invoice = invoice_after(SINGLE, insert_after("Particulars", "Chef special", dy=5))
    assert item_names(invoice) == [("Masala Dosa", "Large")]
    assert invoice.review_reasons == MISSING


def test_misaligned_continuation_is_flagged_not_glued() -> None:
    invoice = invoice_after(SINGLE, insert_after("1 x", "Footer note", dy=4, x0=TABLE_X0 + 10))
    assert invoice.items == []
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons


def test_item_with_two_number_lines_is_not_read() -> None:
    def duplicate_numbers(page: int, lines: list[Line]) -> list[Line]:
        if page != 1:
            return lines
        row = next(line for line in lines if line.text.startswith("1 x"))
        numbers = tuple(w for w in row.words if w.x0 > 150)
        extra = replace(row, words=numbers, text=" ".join(w.text for w in numbers))
        return sorted([*lines, shifted(extra, dy=4)], key=lambda line: line.top)

    invoice = invoice_after(SINGLE, duplicate_numbers)
    assert invoice.items == []
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons


def test_charge_label_wrapped_around_its_numbers_is_joined() -> None:
    packaging = next(c for c in invoice_of(PACKAGING).charges if c.kind is ChargeKind.PACKAGING)
    assert packaging.label_raw == (
        "Restaurant Packaging Charge (This is decided & charged by the restaurant)"
    )


def test_charge_text_exactly_between_two_rows_is_flagged() -> None:
    """A second charge row below the packaging one; a text line half-way is not guessed."""

    def second_charge(page: int, lines: list[Line]) -> list[Line]:
        if page != 1:
            return lines
        row = next(line for line in lines if line.text.startswith("(This is"))
        numbers = tuple(w for w in row.words if w.x0 > 150)
        copy = shifted(replace(row, words=numbers, text=" ".join(w.text for w in numbers)), dy=30)
        total_at = next(i for i, line in enumerate(lines) if line.text.startswith("Total Value"))
        moved = [shifted(line, dy=40) for line in lines[total_at:]]
        between = make_line("Ambiguous", row.top + 15)
        return [*lines[:total_at], copy, between, *moved]

    invoice = invoice_after(PACKAGING, second_charge)
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons


def test_charge_text_without_numbers_is_flagged() -> None:
    edit = chain(
        drop("(This is"),
        drop("the restaurant)"),
    )
    invoice = invoice_after(PACKAGING, edit)
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons
    assert not [c for c in invoice.charges if c.kind is ChargeKind.PACKAGING]


NOTE = "make it extra spicy ring bell at gate 4B"


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(insert_after("1 x", NOTE, dy=8.3), id="note-under-an-item"),
        pytest.param(insert_after("1 x", NOTE, dy=4, x0=TABLE_X0 + 10), id="misaligned-note"),
        pytest.param(insert_after("Particulars", NOTE, dy=5), id="note-above-the-first-item"),
        pytest.param(insert_after("the restaurant)", NOTE, dy=5), id="note-under-a-charge"),
    ],
)
def test_unplaced_table_line_means_flagged_and_no_snapshot(edit: LineEdit) -> None:
    """Redaction leaves table lines to the parser, so a table line the parser could not place
    (free text such as a cooking instruction) would survive into the snapshot. The invoice is
    flagged and no snapshot is stored at all (spec 7.4: instructions never reach a snapshot)."""
    doc = edit_lines(PACKAGING, edit)
    assert NOTE in doc.text  # the edit really put the line inside the table
    assert not PARSER.parse(doc).all_table_lines_placed
    outcome = parse_document(doc, default_registry())
    assert outcome.invoice is not None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is None
    assert "spicy" not in outcome.model_dump_json()


def test_unreadable_table_number_means_no_snapshot() -> None:
    """A table line whose numbers cannot be read is not placed either."""
    outcome = outcome_after(SINGLE, retext("1 x", "144.00", "144.0x"))
    assert outcome.status == "needs_review"
    assert outcome.snapshot is None


def test_a_repeated_table_page_means_flagged_and_no_snapshot() -> None:
    """Only the first merchant and platform tables are read. A PDF with another table (a page
    repeated, two invoices merged) would keep that table's unread lines in the snapshot, so the
    invoice is flagged and no snapshot is stored (backlog I2, ruling R26)."""
    doc = extracted(SINGLE)
    repeated = replace(doc.pages[0], number=len(doc.pages) + 1)
    doc = replace(doc, pages=(*doc.pages, repeated))
    assert not PARSER.parse(doc).all_table_lines_placed
    outcome = parse_document(doc, default_registry())
    assert outcome.invoice is not None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is None


@pytest.mark.parametrize("name", FIXTURES)
def test_every_fixture_table_line_is_placed(name: str) -> None:
    assert PARSER.parse(extracted(name)).all_table_lines_placed


def test_merchant_table_continuing_on_the_next_page_fails_closed() -> None:
    """No sample has a multi-page merchant table, so one is never stitched together."""
    doc = extracted(SINGLE)
    first, second = doc.pages
    split_at = next(i for i, line in enumerate(first.lines) if line.text.startswith("Item(s)"))
    moved = replace(second, lines=(*first.lines[split_at:], *second.lines))
    damaged = replace(doc, pages=(replace(first, lines=first.lines[:split_at]), moved))
    outcome = parse_document(damaged, default_registry())
    assert outcome.invoice is not None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons


def test_customer_block_placed_first_never_reaches_the_invoice() -> None:
    """A customer block above the restaurant lines swallows them up to its end label: the
    invoice loses its merchant (flagged), but no customer data reaches it."""
    edit = chain(
        insert_after("Tax Invoice on behalf of", f"Customer Name: {CUSTOMER_NAME}", dy=3, x0=43),
        insert_after("Tax Invoice on behalf of", "Delivery Address: 1 Test Lane", dy=6, x0=43),
    )
    outcome = outcome_after(SINGLE, edit)
    assert outcome.invoice is not None
    assert outcome.invoice.merchant is None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert CUSTOMER_NAME not in outcome.model_dump_json()
    assert outcome.snapshot is not None
    reparsed = parse_document(outcome.snapshot, default_registry())
    assert reparsed.invoice == outcome.invoice


def test_document_without_customer_block_label_is_flagged() -> None:
    edit = chain(*(drop(start) for start in labels.CUSTOMER_BLOCK_START))
    outcome = outcome_after(SINGLE, edit)
    assert outcome.invoice is not None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is None
    for marker in FAKE_PII_MARKERS:
        assert marker not in outcome.model_dump_json()


def test_platform_text_line_needs_alignment_with_the_table() -> None:
    edit = insert_after("1 Platform", "wrapped words", dy=6, x0=116, page=2)
    invoice = invoice_after(SINGLE, edit)
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons


def test_platform_text_line_below_a_row_is_flagged_not_glued() -> None:
    """An aligned stray line under a platform row puts the row's numbers off its middle."""
    total = next(ln for ln in extracted(SINGLE).pages[1].lines if ln.text.startswith("Total"))
    edit = insert_after("1 Platform", "extra", dy=6, x0=total.words[0].x0, page=2)
    invoice = invoice_after(SINGLE, edit)
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons


def test_platform_label_wrapped_around_its_numbers_is_flagged() -> None:
    """Wrapped platform labels are not in any sample. One printed around its numbers no longer
    starts with its serial number, so the row is unreadable (flagged, never guessed)."""
    total = next(ln for ln in extracted(SINGLE).pages[1].lines if ln.text.startswith("Total"))
    x0 = total.words[0].x0
    edit = chain(
        insert_after("1 Platform", "wrapped", dy=-6, x0=x0, page=2),
        insert_after("1 Platform", "label", dy=6, x0=x0, page=2),
    )
    invoice = invoice_after(SINGLE, edit)
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons


# --- Fix round 1: header allow-list and per-part redaction checks (reviewer probes) ----------

FIELD_X0 = 43.0  # left edge of the merchant header fields in every fixture


def relabel(prefix: str, new_prefix: str, page: int) -> LineEdit:
    """Rewrite the start of the line starting with ``prefix`` (same place, same value)."""

    def edit(number: int, lines: list[Line]) -> list[Line]:
        if number != page:
            return lines
        return [
            make_line(new_prefix + line.text[len(prefix) :], line.top, line.words[0].x0)
            if line.text.startswith(prefix)
            else line
            for line in lines
        ]

    return edit


BLANK_GSTIN = drop_word("Restaurant GSTIN", "08ABCDE1234F1Z5")


def assert_no_fake_pii(outcome: ParseOutcome) -> None:
    dumped = outcome.model_dump_json()
    for marker in FAKE_PII_MARKERS:
        assert marker not in dumped


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(relabel("Customer Name:", "Customer:", page=1), id="P1-customer"),
        pytest.param(relabel("Customer Name:", "Name of Customer:", page=1), id="P1b"),
        pytest.param(relabel("Name:", "Recipient:", page=2), id="P2-recipient"),
        pytest.param(
            chain(drop("Customer Details", page=2), relabel("Name:", "Recipient:", page=2)),
            id="P3-no-customer-details",
        ),
        pytest.param(relabel("Legal Entity Name:", "Legal Name:", page=1), id="P7-legal-name"),
        pytest.param(
            relabel("Delivery Address:", "Deliver To:", page=1), id="P8-deliver-to-page-1"
        ),
        pytest.param(
            chain(
                drop("Customer Name:", page=1),
                relabel("Invoice Date:", f"Customer Name: {CUSTOMER_NAME} Invoice Date:", page=1),
            ),
            id="P9-customer-left-of-invoice-date",
        ),
        pytest.param(
            relabel(
                "Invoice Date: 01/10/2026",
                f"Invoice Date: 01/10/2026 Customer Name: {CUSTOMER_NAME}",
                page=1,
            ),
            id="P9-two-columns",
        ),
        pytest.param(
            insert_after("Legal Entity Name", "Proprietor Wrapped Surname", dy=4, x0=FIELD_X0),
            id="m9-wrapped-legal-entity",
        ),
    ],
)
def test_drifted_header_lines_never_leak(edit: LineEdit) -> None:
    """Whatever the drift, no customer or owner text reaches the outcome or the snapshot, and
    a stored snapshot re-parses to the same invoice."""
    outcome = outcome_after(SINGLE, edit)
    assert_no_fake_pii(outcome)
    assert "Wrapped Surname" not in outcome.model_dump_json()
    if outcome.snapshot is not None:
        reparsed = parse_document(outcome.snapshot, default_registry())
        assert reparsed.invoice == outcome.invoice


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(
            chain(
                relabel("Customer Name:", "Customer:", page=1),
                relabel("Delivery Address:", "Deliver To:", page=1),
            ),
            id="page-1-without-block-start",
        ),
        pytest.param(
            chain(
                drop("Customer Details", page=2),
                relabel("Name:", "Recipient:", page=2),
                relabel("Delivery Address:", "Ship To:", page=2),
            ),
            id="page-2-without-block-start",
        ),
    ],
)
def test_part_without_its_own_block_start_is_flagged_and_not_stored(edit: LineEdit) -> None:
    """The other page's customer block must not vouch for this one (reviewer finding C1)."""
    outcome = outcome_after(SINGLE, edit)
    assert outcome.invoice is not None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is None
    assert_no_fake_pii(outcome)


def test_customer_state_line_is_reduced_to_its_label() -> None:
    """The merchant page's place of supply is the customer's state (m2)."""
    snapshot = outcome_of(SINGLE).snapshot
    assert snapshot is not None
    assert "State name and Place of Supply" in snapshot.text
    assert "State name and Place of Supply:" not in snapshot.text


@pytest.mark.parametrize("name", FIXTURES)
def test_snapshot_holds_only_allow_listed_lines_outside_the_tables(name: str) -> None:
    snapshot = redacted(name)
    for page in snapshot.pages:
        for line, region in zip(page.lines, regions(page), strict=True):
            if region is not Region.TABLE:
                assert allow_listed(line.text, region), line.text


# --- Fix round 1: table reading -------------------------------------------------------------


@pytest.mark.parametrize("dy", [4.0, 10.5], ids=["4pt-below", "10.5pt-below"])
def test_aligned_stray_line_under_a_one_line_item_is_flagged_not_glued(dy: float) -> None:
    """Reviewer finding I1: an offer note under the item would otherwise join its name."""
    invoice = invoice_after(SINGLE, insert_after("1 x", "Offer applied FLAT50", dy=dy))
    assert all("FLAT50" not in item.raw_name for item in invoice.items)
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons


@pytest.mark.parametrize("quantity", ["0.5", "0", "1.5"])
def test_quantity_must_be_a_whole_number_of_at_least_one(quantity: str) -> None:
    """Fractional or zero quantities were never seen; they fail closed (I2/E3, m1)."""
    invoice = invoice_after(SINGLE, retext("1 x", "1", quantity))
    assert invoice.items == []
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons


@pytest.mark.parametrize(
    "label", ["Delivery fee", "Delivery charge", "Delivery partner tip", "Restaurant Packaging"]
)
def test_unseen_charge_labels_fail_closed(label: str) -> None:
    """Reviewer finding I2: only labels seen on real invoices are mapped."""

    def rename(number: int, lines: list[Line]) -> list[Line]:
        if number != 2:
            return lines
        renamed: list[Line] = []
        for line in lines:
            if line.text.startswith("1 Platform fee"):
                numbers = tuple(w for w in line.words if w.x0 > 250)  # the number columns
                text_line = make_line(f"1 {label}", line.top, line.words[0].x0)
                words = (*text_line.words, *numbers)
                line = replace(line, words=words, text=" ".join(w.text for w in words))
            renamed.append(line)
        return renamed

    invoice = invoice_after(SINGLE, rename)
    platform_row = next(c for c in invoice.charges if c.label_raw == label)
    assert platform_row.kind is ChargeKind.OTHER
    assert invoice.review_reasons == [ReviewReason.UNKNOWN_CHARGE_LABEL]


def test_platform_row_with_unequal_cgst_and_sgst_is_a_mismatch() -> None:
    """Reviewer finding m8: the platform table prints no rate; its halves must be equal.
    CGST 1.07 + SGST 1.09 keeps every sum intact, so only the halves check can fail."""
    edit = chain(
        retext("1 Platform", "1.08", "1.07", page=2),
        retext("Total ", "1.08", "1.07", page=2),
    )

    def second_cell(number: int, lines: list[Line]) -> list[Line]:
        if number != 2:
            return lines
        fixed: list[Line] = []
        for line in lines:
            if line.text.startswith(("1 Platform", "Total ")):
                words = list(line.words)
                last_cgst = max(i for i, w in enumerate(words) if w.text == "1.07")
                words[last_cgst] = replace(words[last_cgst], text="1.09")
                line = replace(line, words=tuple(words), text=" ".join(w.text for w in words))
            fixed.append(line)
        return fixed

    invoice = invoice_after(SINGLE, chain(edit, second_cell))
    assert invoice.review_reasons == MISMATCH


# --- Fix round 1: round-off row and merchant state ------------------------------------------


def test_rounding_residual_becomes_one_derived_round_off_row() -> None:
    """Reviewer finding I3: items + charges equal the grand total exactly."""
    invoice = invoice_of("zomato_rounding_one_paisa")
    round_off = [c for c in invoice.charges if c.kind is ChargeKind.ROUND_OFF]
    assert [c.label_raw for c in round_off] == ["rounding (derived)"]
    taxed_rows = len(invoice.items) + len(SPECS["zomato_rounding_one_paisa"].fees)
    assert 0 < abs(round_off[0].amount) <= round_off_limit(taxed_rows)
    total = sum(i.line_total for i in invoice.items) + sum(c.amount for c in invoice.charges)
    assert total == invoice.grand_total


def test_no_round_off_row_when_the_tables_do_not_add_up() -> None:
    invoice = invoice_of("zomato_rounding_two_paisa")
    assert not [c for c in invoice.charges if c.kind is ChargeKind.ROUND_OFF]
    assert invoice.review_reasons == MISMATCH


def test_no_round_off_row_when_the_rows_add_up_exactly() -> None:
    assert not [c for c in invoice_of(SINGLE).charges if c.kind is ChargeKind.ROUND_OFF]


def test_merchant_state_comes_from_the_gstin_state_code() -> None:
    merchant = invoice_of(PACKAGING).merchant
    assert merchant is not None
    assert (merchant.gstin, merchant.state) == ("08ABCDE1234F1Z5", "Rajasthan")


PRINTED_ADDRESS = "Restaurant Address: 10 Sample Road, Test Nagar, Jaipur"


@pytest.mark.parametrize(
    ("address", "city"),
    [
        ("10 Sample Road, Test Nagar, Jaipur", "Jaipur"),
        ("10 Sample Road, HANUMANGARH", "Hanumangarh"),
        ("10 Sample Road,Sri Ganganagar", "Sri Ganganagar"),
        # What does not read as a city is none, and is no reason for a review.
        ("10 Sample Road, Test Nagar, Jaipur 302022", None),
        ("10 Sample Road, near the old bus stand gate", None),
        ("10 Sample Road", None),
        ("10 Sample Road, ", None),
        ("", None),
    ],
)
def test_the_city_is_what_the_restaurant_address_ends_with(address: str, city: str | None) -> None:
    outcome = outcome_after(
        SINGLE, relabel(PRINTED_ADDRESS, f"Restaurant Address: {address}", page=1)
    )
    assert outcome.invoice is not None
    assert outcome.invoice.merchant is not None
    assert outcome.invoice.merchant.city == city
    assert outcome.status == "parsed"
    assert outcome.snapshot is not None
    assert "Sample Road" not in outcome.snapshot.text


def test_the_city_survives_a_replay_of_the_snapshot() -> None:
    """The snapshot keeps the city and nothing else of the address."""
    snapshot = outcome_of(SINGLE).snapshot
    assert snapshot is not None
    [line] = [text for text in snapshot.text.splitlines() if "Restaurant Address" in text]
    assert line == "Restaurant Address: Jaipur"


# --- Fix round 2: same-line columns, rejected fields, drifted headers, footers ----------------

KITCHEN = "Restaurant Name: Test Kitchen"


def with_second_column(prefix: str, column: str, gap: float, page: int = 1) -> LineEdit:
    """Append ``column`` to the line starting with ``prefix`` as real words ``gap`` points to
    the right of its last word (a two-column line, as a PDF would extract it)."""

    def edit(number: int, lines: list[Line]) -> list[Line]:
        if number != page:
            return lines
        out: list[Line] = []
        for line in lines:
            if line.text.startswith(prefix):
                extra = make_line(column, line.top, line.words[-1].x1 + gap).words
                words = (*line.words, *extra)
                line = replace(line, words=words, text=" ".join(w.text for w in words))
            out.append(line)
        return out

    return edit


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(with_second_column(KITCHEN, CUSTOMER_NAME, gap=40), id="wide-gap-name"),
        pytest.param(relabel(KITCHEN, f"{KITCHEN}      {CUSTOMER_NAME}", page=1), id="spaces"),
        pytest.param(relabel(KITCHEN, f"{KITCHEN}  Ship To {CUSTOMER_NAME}", page=1), id="ship"),
        pytest.param(relabel(KITCHEN, f"{KITCHEN}  Contact Person: {CUSTOMER_NAME}", page=1)),
        pytest.param(relabel(KITCHEN, f"{KITCHEN}  Ordered by {CUSTOMER_NAME}", page=1)),
        pytest.param(relabel(KITCHEN, f"{KITCHEN}  User: {CUSTOMER_NAME}", page=1), id="user"),
        pytest.param(relabel(KITCHEN, f"{KITCHEN} User: {CUSTOMER_NAME}", page=1), id="colon"),
    ],
)
def test_customer_data_beside_the_restaurant_name_is_never_kept(edit: LineEdit) -> None:
    """Reviewer finding N1: merchant rows are shared across users, so a second column on the
    name line must fail closed (no merchant, flagged), never become part of the name."""
    outcome = outcome_after(SINGLE, edit)
    assert outcome.invoice is not None
    assert outcome.invoice.merchant is None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert_no_fake_pii(outcome)


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(
            relabel(
                "Restaurant Address:",
                f"Restaurant Address: 10 Road  Delivery Location: {CUSTOMER_ADDRESS}",
                page=1,
            ),
            id="delivery-location",
        ),
        pytest.param(
            with_second_column("Restaurant Address:", CUSTOMER_ADDRESS, gap=40), id="wide-gap"
        ),
    ],
)
def test_restaurant_address_is_never_kept(edit: LineEdit) -> None:
    outcome = outcome_after(SINGLE, edit)
    assert outcome.status == "parsed"
    assert outcome.snapshot is not None
    assert "Restaurant Address" not in outcome.snapshot.text
    assert_no_fake_pii(outcome)


@pytest.mark.parametrize(
    ("edit", "field"),
    [
        pytest.param(
            retext("Restaurant GSTIN", "08ABCDE1234F1Z5", "08ABCDE1234F1Z5 (Regular)"),
            "gstin",
            id="gstin-trailing-text",
        ),
        pytest.param(
            retext("Restaurant GSTIN", "08ABCDE1234F1Z5", "08abcde1234f1z5"),
            "gstin",
            id="gstin-lower-case",
        ),
        pytest.param(
            retext("Restaurant FSSAI", "12345678901234", "1234567890123"), "fssai", id="fssai-13"
        ),
        pytest.param(retext("Restaurant FSSAI", "12345678901234", "NA"), "fssai", id="fssai-na"),
    ],
)
def test_printed_but_unreadable_gstin_or_fssai_is_flagged(edit: LineEdit, field: str) -> None:
    """Reviewer finding N2: a value that is printed but does not fit is never dropped quietly."""
    invoice = invoice_after(PACKAGING, edit)
    assert invoice.merchant is not None
    assert getattr(invoice.merchant, field) is None
    assert ReviewReason.MISSING_FIELD in invoice.review_reasons


def test_blank_gstin_line_means_the_restaurant_has_none() -> None:
    """9 of 73 real invoices print "Restaurant GSTIN:" with nothing after it."""
    outcome = outcome_after(PACKAGING, BLANK_GSTIN)
    assert outcome.invoice is not None
    assert outcome.invoice.merchant is not None
    assert outcome.invoice.merchant.gstin is None
    assert outcome.invoice.review_reasons == []
    assert outcome.snapshot is not None
    assert PARSER.parse(outcome.snapshot).invoice == outcome.invoice


def test_blank_gstin_with_its_value_on_the_next_line_is_flagged() -> None:
    edit = chain(BLANK_GSTIN, insert_after("Restaurant GSTIN", "08ABCDE1234F1Z5", dy=4))
    assert invoice_after(PACKAGING, edit).review_reasons == MISSING


def test_blank_fssai_line_is_flagged() -> None:
    edit = drop_word("Restaurant FSSAI", "12345678901234")
    assert invoice_after(PACKAGING, edit).review_reasons == MISSING


def test_lower_case_gstin_is_handled_alike_by_redaction_and_state_lookup() -> None:
    invoice = invoice_after(
        PACKAGING, retext("Restaurant GSTIN", "08ABCDE1234F1Z5", "08abcde1234f1z5")
    )
    assert invoice.merchant is not None
    assert (invoice.merchant.gstin, invoice.merchant.state) == (None, None)


def test_reworded_platform_header_is_flagged_and_not_stored() -> None:
    """Reviewer finding N3: page 2 must not vanish quietly into a merchant-only reading."""
    edit = retext("Sr.No", "SGST", "IGST", page=2)
    outcome = outcome_after(SINGLE, edit)
    assert outcome.invoice is not None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is None


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(
            insert_after("Total Value", f"Deliver to: {CUSTOMER_NAME}", dy=12, x0=FIELD_X0),
            id="below-merchant-table",
        ),
        pytest.param(
            insert_after(SETTLED, f"Billed to {CUSTOMER_NAME}", dy=30, x0=FIELD_X0, page=2),
            id="below-platform-table",
        ),
        pytest.param(
            with_second_column("Supply attracts reverse charge", CUSTOMER_NAME, gap=40),
            id="second-column-in-footer",
        ),
    ],
)
def test_unknown_footer_lines_are_dropped(edit: LineEdit) -> None:
    """Reviewer finding N4: below the tables only the known footer lines survive."""
    outcome = outcome_after(SINGLE, edit)
    assert outcome.status == "parsed"
    assert outcome.snapshot is not None
    assert_no_fake_pii(outcome)
    assert outcome.snapshot.text.count(SETTLED) == 2  # the parser still reads both sentences


# --- Fix round 3: customer words on the name line, totals rows, footers ------------------------


@pytest.mark.parametrize("gap", [2.1, 7.0, 9.9])
@pytest.mark.parametrize("column", [CUSTOMER_NAME, "Person", "DEMO"])
def test_customer_name_words_joined_to_the_restaurant_name_are_caught(
    column: str, gap: float
) -> None:
    """Ruling R21(2): at normal word spacing a customer name looks like a longer restaurant
    name; one that shares a word with the printed customer name is stubbed and flagged."""
    outcome = outcome_after(SINGLE, with_second_column(KITCHEN, column, gap=gap))
    assert outcome.invoice is not None
    assert outcome.invoice.merchant is None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is not None
    assert "Restaurant Name" in outcome.snapshot.text.splitlines()
    assert column.casefold() not in outcome.model_dump_json().casefold()


@pytest.mark.parametrize(
    ("customer", "column"),
    [
        ("राजेश कुमार", "राजेश"),
        ("राजेश कुमार", "कुमार"),
        ("श्वेता Demo", "श्वेता"),
    ],
)
def test_devanagari_customer_name_joined_to_the_restaurant_name_is_caught(
    customer: str, column: str
) -> None:
    """Finding N-2: the R21(2) check sees Devanagari words whole (vowel signs and virama
    included), so a Hindi customer name joined to the restaurant name is stubbed and flagged."""
    edit = chain(
        relabel("Customer Name:", f"Customer Name: {customer}", page=1),
        with_second_column(KITCHEN, column, gap=2.1),
    )
    outcome = outcome_after(SINGLE, edit)
    assert outcome.invoice is not None
    assert outcome.invoice.merchant is None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is not None
    assert "Restaurant Name" in outcome.snapshot.text.splitlines()
    assert column not in outcome.model_dump_json()


def test_unrelated_word_joined_to_the_restaurant_name_is_read_as_part_of_it() -> None:
    """The residual of N1 that no text rule can close (ruling R21): such a name is read as
    printed, which is why the schema publishes a shared name only once several users report it
    (spec, ``merchants``)."""
    invoice = invoice_after(SINGLE, with_second_column(KITCHEN, "Express", gap=2.1))
    assert invoice.merchant is not None
    assert invoice.merchant.name_raw == "Test Kitchen Express"


@pytest.mark.parametrize(
    "below",
    [
        "And Sons",
        "Unit 2: Annexe",
        "Bar & Grill: Since 1999",
        "(A Unit of: Foo Pvt Ltd)",
        "Kitchen:",
    ],
)
def test_wrapped_restaurant_name_is_flagged_not_cut_short(below: str) -> None:
    """Findings O2 and N-1: any line under the name that does not start with a known label
    reads as its continuation, colon or not (on every real file the next line is
    "Restaurant Address:")."""
    outcome = outcome_after(SINGLE, insert_after(KITCHEN, below, dy=4, x0=FIELD_X0))
    assert outcome.invoice is not None
    assert outcome.invoice.merchant is None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is not None
    assert "Restaurant Name" in outcome.snapshot.text.splitlines()
    assert "Test Kitchen" not in outcome.snapshot.text
    assert below not in outcome.snapshot.text


def test_fixture_prints_the_restaurant_address_label_under_the_name() -> None:
    """The real layout the continuation rule relies on, mirrored by every fixture."""
    lines = [line.text for line in extracted(SINGLE).pages[0].lines]
    below = lines[lines.index(KITCHEN) + 1]
    assert below.startswith("Restaurant Address:")


BILLED_BELOW_PLATFORM = insert_after(
    SETTLED, f"Billed to {CUSTOMER_NAME}", dy=30, x0=FIELD_X0, page=2
)


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(
            chain(
                relabel("Total Value", "Net Total Value", page=1),
                insert_after("Supply attracts", f"Deliver to {CUSTOMER_NAME}", dy=12, x0=43),
            ),
            id="merchant-totals-label",
        ),
        pytest.param(
            chain(relabel("Total ", "Grand Total ", page=2), BILLED_BELOW_PLATFORM),
            id="platform-totals-label",
        ),
        pytest.param(chain(drop("Total ", page=2), BILLED_BELOW_PLATFORM), id="no-totals-row"),
    ],
)
def test_drifted_totals_row_is_flagged_and_not_stored(edit: LineEdit) -> None:
    """Reviewer finding B1: without its totals row a page has no footer, so its footer lines
    would pass as table lines; such a page is flagged and no snapshot is kept."""
    outcome = outcome_after(SINGLE, edit)
    assert outcome.invoice is not None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is None
    assert_no_fake_pii(outcome)


@pytest.mark.parametrize(
    ("prefix", "column", "page"),
    [
        pytest.param("Total Value", "302000", 1, id="merchant-integer-tail"),
        pytest.param("Total Value", "1.00", 1, id="merchant-fifth-amount"),
        pytest.param("Total ", "302000", 2, id="platform-integer-tail"),
        pytest.param("Total ", "1.00", 2, id="platform-fifth-amount"),
    ],
)
def test_totals_row_with_an_extra_number_is_flagged_and_not_stored(
    prefix: str, column: str, page: int
) -> None:
    """Finding R-1: a totals row is its label then exactly 4 two-decimal amounts (all 10 real
    totals rows), so a customer's number on that line (a PIN code) fails closed: the page is
    not verified, the invoice is flagged and no snapshot keeps the number."""
    outcome = outcome_after(SINGLE, with_second_column(prefix, column, gap=2.0, page=page))
    assert outcome.invoice is not None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is None
    assert "302000" not in outcome.model_dump_json()


def test_wrapped_item_line_starting_with_total_does_not_end_the_table() -> None:
    """Reviewer finding B2: only a totals-shaped row ends the table. The line sits under a
    one-line item, off its numbers' middle, so the parser does not place it: the invoice is
    flagged and (final review I2) no snapshot is stored."""
    edit = insert_after("1 x", "Total Feast", dy=6)
    redacted = redact_document(edit_lines(SINGLE, edit), labels.REDACTION_LABELS)
    page = redacted.pages[0]
    found = dict(zip((line.text for line in page.lines), regions(page), strict=True))
    assert found["Total Feast"] is Region.TABLE
    assert redacted.text.count(SETTLED) == 2
    outcome = outcome_after(SINGLE, edit)
    assert outcome.invoice is not None
    assert ReviewReason.NEW_FINGERPRINT not in outcome.invoice.review_reasons
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.invoice.grand_total == invoice_of(SINGLE).grand_total
    assert outcome.snapshot is None


def settled_amount_as(text: str) -> LineEdit:
    """Rewrite the merchant settled sentence's amount (the word after "INR") as ``text``."""

    def edit(number: int, lines: list[Line]) -> list[Line]:
        out: list[Line] = []
        for line in lines:
            if number == 1 and line.text.startswith(SETTLED):
                words = list(line.words)
                at = [w.text for w in words].index("INR") + 1
                words[at] = replace(words[at], text=text)
                line = replace(line, words=tuple(words), text=" ".join(w.text for w in words))
            out.append(line)
        return out

    return edit


@pytest.mark.parametrize("amount", ["Demo", "1.2.3", "12,34x"])
def test_settled_sentence_needs_an_amount_shaped_amount(amount: str) -> None:
    """Reviewer finding O4: the amount slot cannot carry free text into the snapshot."""
    outcome = outcome_after(SINGLE, settled_amount_as(amount))
    assert outcome.invoice is not None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is not None
    assert amount not in outcome.snapshot.text
    assert outcome.snapshot.text.count(SETTLED) == 1


def widen_platform_settled(dx: float) -> LineEdit:
    """Move the platform settled sentence's words after "Amount of" ``dx`` points right."""

    def edit(number: int, lines: list[Line]) -> list[Line]:
        if number != 2:
            return lines
        out: list[Line] = []
        for line in lines:
            if line.text.startswith(SETTLED):
                moved = [replace(w, x0=w.x0 + dx, x1=w.x1 + dx) for w in line.words[2:]]
                line = replace(line, words=(*line.words[:2], *moved))
            out.append(line)
        return out

    return edit


def test_fixed_footer_line_is_kept_whatever_the_gap_left_by_the_rupee_sign() -> None:
    """Reviewer finding B3: a fully fixed sentence cannot hold a second column (it must match
    whole), so a wider gap where the rupee sign was is not a reason to drop it."""
    outcome = outcome_after(SINGLE, widen_platform_settled(6.0))
    assert outcome.status == "parsed"
    assert outcome.snapshot is not None
    assert outcome.snapshot.text.count(SETTLED) == 2


# The widest word gap on any allow-listed line of the 5 real samples, per region. Footer: the
# platform settled sentence, where the rupee sign is extracted onto a line of its own. Header:
# 3.3 pt. Fixtures may exceed neither by more than 0.5 pt.
REAL_MAX_WORD_GAP_PT = 7.0
REAL_MAX_GAP_PT_BY_REGION = {Region.HEADER: 3.3, Region.FOOTER: REAL_MAX_WORD_GAP_PT}
GAP_SLACK_PT = 0.5


def widest_gap(line: Line) -> float:
    pairs = zip(line.words, line.words[1:], strict=False)
    return max((right.x0 - left.x1 for left, right in pairs), default=0.0)


@pytest.mark.parametrize("name", FIXTURES)
def test_fixture_word_gaps_stay_within_the_real_maximum(name: str) -> None:
    """Fixtures must not hide behaviour the real layout would trigger (finding B3), so each
    region is held to its own real maximum."""
    for page in extracted(name).pages:
        for line, region in zip(page.lines, regions(page), strict=True):
            if region is not Region.TABLE and allow_listed(line.text, region):
                bound = REAL_MAX_GAP_PT_BY_REGION[region] + GAP_SLACK_PT
                assert widest_gap(line) <= bound, (region, line.text)


def test_fixture_platform_settled_line_has_the_real_rupee_gap() -> None:
    page = extracted(SINGLE).pages[1]
    settled = next(line for line in page.lines if line.text.startswith(SETTLED))
    assert widest_gap(settled) == pytest.approx(REAL_MAX_WORD_GAP_PT, abs=0.05)


def test_fixtures_print_and_keep_every_footer_line_of_the_real_layout() -> None:
    """Reviewer finding O3: CI covers every footer pattern on a rendered PDF, not only on
    hand-typed strings."""
    patterns = (*labels.FOOTER_LINE_PATTERNS, *labels.FIXED_FOOTER_LINE_PATTERNS)
    kept: set[str] = set()
    for name in FIXTURES:
        for page in redacted(name).pages:
            for line, region in zip(page.lines, regions(page), strict=True):
                if region is Region.FOOTER:
                    kept |= {p.pattern for p in patterns if p.fullmatch(line.text)}
    assert kept == {p.pattern for p in patterns}
