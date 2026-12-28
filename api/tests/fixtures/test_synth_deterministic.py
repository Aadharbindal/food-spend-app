"""The synthetic Zomato fixtures must be byte-identical on every run and every OS."""

from pathlib import Path

import pytest
from tests.fixtures.synth import generate
from tests.fixtures.synth.build_all import FIXTURE_DIR, SPECS, build_expected_json
from tests.fixtures.synth.generate import build_zomato_invoice as build_pdf

from app.parsers.document import ExtractedDocument, load_document
from app.parsers.models import ChargeKind, ReviewReason
from app.parsers.money import parse_money
from app.parsers.redaction import redact_document
from app.parsers.validation import validate_arithmetic
from app.parsers.zomato import labels
from app.parsers.zomato.checks import round_off_limit
from app.tools.expected import ExpectedInvoice

# Uncompressed, with embedded font subsets; the realistic footer text (round 3) adds glyphs.
MAX_FIXTURE_BYTES = 64_000


def _pdf_path(name: str) -> Path:
    return FIXTURE_DIR / f"{name}.pdf"


def _extract(name: str) -> ExtractedDocument:
    return load_document(_pdf_path(name).read_bytes())


def test_synth_build_is_deterministic() -> None:
    spec = SPECS["zomato_single_item"]
    first = build_pdf(spec)
    assert first == build_pdf(spec)
    assert first == _pdf_path("zomato_single_item").read_bytes()


@pytest.mark.parametrize("name", sorted(SPECS))
def test_committed_files_match_the_specs(name: str) -> None:
    spec = SPECS[name]
    assert _pdf_path(name).read_bytes() == build_pdf(spec)
    expected_file = _pdf_path(name).with_suffix(".expected.json")
    assert expected_file.read_text(encoding="utf-8") == build_expected_json(spec)


@pytest.mark.parametrize("name", sorted(SPECS))
def test_fixture_is_small(name: str) -> None:
    assert len(_pdf_path(name).read_bytes()) < MAX_FIXTURE_BYTES


@pytest.mark.parametrize("name", sorted(SPECS))
def test_extracted_text_carries_every_fake_pii_marker(name: str) -> None:
    text = _extract(name).text
    for marker in generate.FAKE_PII_MARKERS:
        assert marker in text


@pytest.mark.parametrize("name", sorted(SPECS))
def test_extracted_text_contains_the_template_anchors(name: str) -> None:
    text = _extract(name).text
    anchors = labels.LAYOUT_ANCHORS if SPECS[name].with_platform_page else labels.MERCHANT_ANCHORS
    header = labels.MERCHANT_TABLE_HEADERS[SPECS[name].wrapped_merchant_header]
    for anchor in {*anchors, header} - {labels.MERCHANT_TABLE_HEADER}:
        assert anchor in text


@pytest.mark.parametrize("name", sorted(SPECS))
def test_expected_json_is_valid_and_adds_up(name: str) -> None:
    expected = ExpectedInvoice.model_validate_json(
        _pdf_path(name).with_suffix(".expected.json").read_text(encoding="utf-8")
    )
    assert expected.grand_total is not None
    spec = SPECS[name]
    if ReviewReason.ARITHMETIC_MISMATCH in spec.review_reasons:
        return  # built not to add up
    assert validate_arithmetic(expected.items, expected.charges, expected.grand_total) == []
    # The derived round-off row stays within the rounding the layout explains.
    taxed_rows = (
        len(expected.items) + len(spec.charges) + (len(spec.fees) if spec.with_platform_page else 0)
    )
    round_off = [c for c in expected.charges if c.kind is ChargeKind.ROUND_OFF]
    assert len(round_off) <= 1
    assert all(abs(c.amount) <= round_off_limit(taxed_rows) for c in round_off)


def test_every_planned_fixture_exists() -> None:
    assert sorted(SPECS) == sorted(
        [
            "zomato_single_item",
            "zomato_wrapped_names",
            "zomato_packaging_charge",
            "zomato_pay_on_delivery",
            "zomato_rounding_one_paisa",
            "zomato_rounding_two_paisa",
            "zomato_missing_order_id",
            "zomato_unknown_charge_label",
            "zomato_unicode_names",
            "zomato_merchant_only",
            "zomato_unrounded_platform_total",
            "zomato_wrapped_table_header",
        ]
    )


def _page_texts(name: str, page: int = 0) -> list[str]:
    return [line.text for line in _extract(name).pages[page].lines]


def test_wrapped_names_really_wrap_around_their_numbers() -> None:
    """Two-line name: numbers on a line of their own between the two text lines. Three-line
    name: numbers on the middle line. Variant alone on the continuation line."""
    texts = _page_texts("zomato_wrapped_names")
    first = texts.index("1 x Hyderabadi Chicken Dum")
    assert texts[first + 1].startswith("450")  # the number line, between the name lines
    assert texts[first + 2] == "Biryani Family Pack"
    second = texts.index("2 x Paneer Butter Masala")
    assert texts[second + 1].startswith("With Naan And Raita 598")
    assert texts[second + 2] == "Combo"
    assert "(Half)" in texts


def test_packaging_label_wraps_around_its_numbers() -> None:
    texts = _page_texts("zomato_packaging_charge")
    at = texts.index("Restaurant Packaging Charge")
    assert texts[at + 1].startswith("(This is decided & charged by 30.00")
    assert texts[at + 2] == "the restaurant)"


def test_rounding_fixtures_print_one_and_two_paisa_differences() -> None:
    """The first item row: Total minus (net + both printed taxes)."""
    for name, difference in (("zomato_rounding_one_paisa", 1), ("zomato_rounding_two_paisa", 2)):
        row = next(t for t in _page_texts(name) if t.startswith("1 x Veg Thali")).split()
        net, cgst, sgst, total = (parse_money(row[i]) for i in (-6, -4, -2, -1))
        assert total - (net + cgst + sgst) == difference


def test_combined_fixtures_have_the_platform_page() -> None:
    for name, spec in SPECS.items():
        pages = _extract(name).pages
        assert len(pages) == (2 if spec.with_platform_page else 1)
        assert all((page.width, page.height) == (612, 792) for page in pages)


def test_unicode_names_survive_extraction() -> None:
    # Pinned from what pdfplumber really returns for the Noto-rendered Hindi (no shaping).
    text = _extract("zomato_unicode_names").text
    for printed in ("पनीर टिक्का", "दाल मखनी", "Vanilla Shake ★"):
        assert printed in text


@pytest.mark.parametrize("name", sorted(SPECS))
def test_printed_item_lines_spell_the_expected_names(name: str) -> None:
    for item in SPECS[name].items:
        variant = f" ({item.variant})" if item.variant else ""
        assert " ".join(item.lines()) == item.raw_name + variant


@pytest.mark.parametrize("name", sorted(SPECS))
def test_redaction_removes_every_fake_pii_marker(name: str) -> None:
    redacted = redact_document(_extract(name), labels.REDACTION_LABELS).text
    for marker in generate.FAKE_PII_MARKERS:
        assert marker not in redacted


@pytest.mark.parametrize("name", sorted(SPECS))
def test_redaction_keeps_the_business_lines(name: str) -> None:
    spec = SPECS[name]
    redacted = redact_document(_extract(name), labels.REDACTION_LABELS).text
    if spec.order_id:
        assert f"Order ID {spec.order_id}" in redacted
    assert f"Restaurant Name: {spec.merchant.name}" in redacted
    for item in spec.items:
        assert item.lines()[0] in redacted
    assert labels.MERCHANT_TOTAL_LABEL in redacted


def test_platform_settled_line_uses_the_dominant_real_form() -> None:
    """4 of 5 real platform pages: no ₹ in the sentence, the glyph extracted on its own line."""
    page = _extract("zomato_single_item").pages[1]
    settled = next(line for line in page.lines if line.text.startswith("Amount of"))
    assert settled.text.startswith("Amount of 14.16 settled")
    assert any(line.text == "₹" and line.top > settled.top for line in page.lines)


def test_one_fixture_keeps_the_inline_rupee_form() -> None:
    page = _extract("zomato_pay_on_delivery").pages[1]
    assert any(line.text.startswith("Amount of ₹") for line in page.lines)


def test_new_platform_page_prints_its_total_unrounded_and_its_ids_in_brackets() -> None:
    texts = _page_texts("zomato_unrounded_platform_total", page=1)
    assert "Total 14.90 1.34 1.34 17.582" in texts
    assert (
        "Amount of 17.582 settled through digital mode/payment received against Order id "
        "(8000000011) dated (2026-10-01)" in texts
    )


def test_wrapped_table_header_is_three_lines() -> None:
    texts = _page_texts("zomato_wrapped_table_header")
    at = texts.index("Particulars Gross value Discount Net value Total")
    assert texts[at - 1] == "CGST CGST SGST SGST"
    assert texts[at + 1] == "(Rate) (INR) (Rate) (INR)"
