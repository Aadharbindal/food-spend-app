"""The synthetic Zomato fixtures must be byte-identical on every run and every OS."""

import pytest
from tests.fixtures.synth import generate
from tests.fixtures.synth.build_all import FIXTURE_DIR, SPECS, build_expected_json, build_pdf

from app.parsers.document import ExtractedDocument, load_document
from app.parsers.money import parse_money
from app.parsers.redaction import redact_document
from app.parsers.validation import validate_arithmetic
from app.parsers.zomato import labels
from app.tools.expected import ExpectedInvoice

MAX_FIXTURE_BYTES = 60_000


def _pdf_path(name: str):
    return FIXTURE_DIR / f"{name}.pdf"


def _extract(name: str) -> ExtractedDocument:
    return load_document(_pdf_path(name).read_bytes())


def test_synth_build_is_deterministic() -> None:
    spec = SPECS["zomato_basic"]
    first = build_pdf(spec)
    assert first == build_pdf(spec)
    assert first == _pdf_path("zomato_basic").read_bytes()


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
    for anchor in labels.MERCHANT_INVOICE_ANCHORS:
        assert anchor in text


@pytest.mark.parametrize("name", sorted(SPECS))
def test_expected_json_is_valid_and_adds_up(name: str) -> None:
    expected = ExpectedInvoice.model_validate_json(
        _pdf_path(name).with_suffix(".expected.json").read_text(encoding="utf-8")
    )
    assert validate_arithmetic(expected.items, expected.charges, expected.grand_total) == []


@pytest.mark.parametrize("name", sorted(SPECS))
def test_printed_date_parses_to_the_expected_datetime(name: str) -> None:
    spec = SPECS[name]
    parsed, precision = generate.parse_printed_date(spec)
    assert (parsed, precision) == (spec.ordered_at, spec.ordered_at_precision)


def test_every_planned_fixture_exists() -> None:
    assert sorted(SPECS) == sorted(
        [
            "zomato_basic",
            "zomato_qty_variants",
            "zomato_addons_combo",
            "zomato_coupon_discount",
            "zomato_gold_zero_delivery",
            "zomato_tip_donation",
            "zomato_round_off",
            "zomato_multipage",
            "zomato_wrapped_names",
            "zomato_missing_order_id",
            "zomato_unknown_charge_label",
            "zomato_unicode_names",
        ]
    )


def test_multipage_fixture_has_two_pages() -> None:
    assert len(_extract("zomato_multipage").pages) == 2


def test_wrapped_names_really_wrap() -> None:
    spec = SPECS["zomato_wrapped_names"]
    lines = [line.text for line in _extract("zomato_wrapped_names").pages[0].lines]
    for item in spec.items:
        assert not any(item.name in line for line in lines)
        first_word, last_word = item.name.split()[0], item.name.split()[-1]
        assert any(first_word in line for line in lines)
        assert any(last_word in line for line in lines)


def test_amounts_carry_the_rupee_sign_and_parse_to_paise() -> None:
    text = _extract("zomato_basic").text
    assert "₹357.00" in text
    assert parse_money("₹357.00") == 35700


def test_legacy_rs_prefix_still_parses() -> None:
    assert parse_money("Rs. 357.00") == 35700


def test_unicode_names_survive_extraction() -> None:
    # Pinned from what pdfplumber really returns for the Noto-rendered Hindi (no shaping).
    text = _extract("zomato_unicode_names").text
    for printed in ("पनीर टिक्का", "दाल मखनी", "Chocolate Shake ★"):
        assert printed in text


@pytest.mark.parametrize("name", sorted(SPECS))
def test_redaction_removes_every_fake_pii_marker(name: str) -> None:
    redacted = redact_document(_extract(name), labels.REDACTION_LABELS).text
    for marker in generate.FAKE_PII_MARKERS:
        assert marker not in redacted
