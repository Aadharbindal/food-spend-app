"""Tests for PDF extraction and the document JSON round trip."""

from tests.fixtures.synth.generate import build_simple_pdf

from app.parsers.document import ExtractedDocument, Line, Page, Word, load_document


def test_load_document_groups_words_into_lines() -> None:
    doc = load_document(build_simple_pdf(["Order ID: 123", "Total Rs. 450.00"]))
    assert doc.text == "Order ID: 123\nTotal Rs. 450.00"


def test_load_document_keeps_geometry_and_producer() -> None:
    doc = load_document(build_simple_pdf(["Order ID: 123"], producer="acme-pdf"))
    page = doc.pages[0]
    assert doc.producer == "acme-pdf"
    assert page.number == 1
    assert (round(page.width), round(page.height)) == (595, 842)
    line = page.lines[0]
    assert [word.text for word in line.words] == ["Order", "ID:", "123"]
    assert line.words[0].x0 < line.words[1].x0 < line.words[2].x0
    assert line.top < line.bottom


def test_load_document_orders_lines_top_to_bottom() -> None:
    doc = load_document(build_simple_pdf(["first", "second", "third"]))
    assert [line.text for line in doc.pages[0].lines] == ["first", "second", "third"]


def test_load_document_without_producer_gives_none() -> None:
    doc = load_document(build_simple_pdf(["x"], producer=""))
    assert doc.producer is None


def test_document_json_round_trip() -> None:
    words = (Word("Order", 50.5, 40.25, 80.125, 52.0), Word("1", 85.0, 40.25, 90.5, 52.0))
    line = Line("Order 1", words, 40.25, 52.0)
    doc = ExtractedDocument(pages=(Page(1, 595.28, 841.89, (line,)),), producer="₹ Producer ü")
    assert ExtractedDocument.from_json(doc.to_json()) == doc


def test_loaded_document_survives_json_round_trip() -> None:
    doc = load_document(build_simple_pdf(["Order ID: 123", "Total Rs. 450.00"]))
    assert ExtractedDocument.from_json(doc.to_json()) == doc
