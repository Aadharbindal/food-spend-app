"""Tests for PDF extraction and the document JSON round trip."""

import json
from typing import Any

import pytest
from tests.fixtures.synth.generate import build_simple_pdf

from app.parsers.document import (
    ExtractedDocument,
    Line,
    Page,
    SnapshotFormatError,
    Word,
    load_document,
)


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
    words = (Word("Order", 50.5, 40.25, 80.12, 52.0), Word("1", 85.0, 40.25, 90.5, 52.0))
    line = Line("Order 1", words, 40.25, 52.0)
    doc = ExtractedDocument(pages=(Page(1, 595.28, 841.89, (line,)),), producer="₹ Producer ü")
    assert ExtractedDocument.from_json(doc.to_json()) == doc


def test_loaded_document_survives_json_round_trip() -> None:
    doc = load_document(build_simple_pdf(["Order ID: 123", "Total Rs. 450.00"]))
    stored = ExtractedDocument.from_json(doc.to_json())
    # Coordinates are rounded once on the way out; after that the round trip is exact.
    assert stored.text == doc.text
    assert ExtractedDocument.from_json(stored.to_json()) == stored


def _sample_doc() -> ExtractedDocument:
    word = Word("Order", 10.123456, 40.25, 80.125, 52.0)
    line = Line("Order", (word,), 40.25, 52.0)
    return ExtractedDocument(pages=(Page(1, 595.28, 841.89, (line,)),), producer="acme")


def _sample_data() -> dict[str, Any]:
    return json.loads(_sample_doc().to_json())


def test_snapshot_json_carries_schema_version_1() -> None:
    assert _sample_data()["schema_version"] == 1


def test_snapshot_coordinates_are_rounded_to_two_decimals() -> None:
    restored = ExtractedDocument.from_json(_sample_doc().to_json())
    assert restored.pages[0].lines[0].words[0].x0 == 10.12


def test_snapshot_words_are_objects_not_arrays() -> None:
    assert _sample_data()["pages"][0]["lines"][0]["words"][0] == {
        "text": "Order",
        "x0": 10.12,
        "top": 40.25,
        "x1": 80.12,
        "bottom": 52.0,
    }


@pytest.mark.parametrize("version", [2, 0, "1", None, True])
def test_unknown_schema_version_is_refused(version: object) -> None:
    data = _sample_data()
    data["schema_version"] = version
    with pytest.raises(SnapshotFormatError):
        ExtractedDocument.from_json(json.dumps(data))


def test_missing_schema_version_is_refused() -> None:
    data = _sample_data()
    del data["schema_version"]
    with pytest.raises(SnapshotFormatError):
        ExtractedDocument.from_json(json.dumps(data))


LEVELS = ["document", "page", "line", "word"]
# One key that must exist at each level, used to build "missing key" cases.
REQUIRED_KEY = {"document": "producer", "page": "width", "line": "top", "word": "x1"}


def _node(data: dict[str, Any], level: str) -> dict[str, Any]:
    page = data["pages"][0]
    line = page["lines"][0]
    return {"document": data, "page": page, "line": line, "word": line["words"][0]}[level]


@pytest.mark.parametrize("level", LEVELS)
def test_unknown_key_is_refused(level: str) -> None:
    data = _sample_data()
    _node(data, level)["extra"] = 1
    with pytest.raises(SnapshotFormatError):
        ExtractedDocument.from_json(json.dumps(data))


@pytest.mark.parametrize("level", LEVELS)
def test_missing_key_is_refused(level: str) -> None:
    data = _sample_data()
    del _node(data, level)[REQUIRED_KEY[level]]
    with pytest.raises(SnapshotFormatError):
        ExtractedDocument.from_json(json.dumps(data))


@pytest.mark.parametrize("raw", ["[]", "null", "not json"])
def test_non_object_snapshot_is_refused(raw: str) -> None:
    with pytest.raises(SnapshotFormatError):
        ExtractedDocument.from_json(raw)


def test_future_version_is_refused_by_version_before_keys() -> None:
    raw = json.dumps({"schema_version": 2, "something_new": []})
    with pytest.raises(SnapshotFormatError, match="schema_version.*2"):
        ExtractedDocument.from_json(raw)


@pytest.mark.parametrize(
    ("level", "key", "value"),
    [
        ("word", "x0", "abc"),
        ("word", "text", 5),
        ("word", "top", True),
        ("line", "text", 5),
        ("line", "bottom", None),
        ("line", "top", True),
        ("page", "number", None),
        ("page", "number", True),
        ("page", "number", 1.5),
        ("page", "width", "612"),
        ("document", "producer", 5),
    ],
)
def test_wrong_leaf_type_is_refused(level: str, key: str, value: object) -> None:
    data = _sample_data()
    _node(data, level)[key] = value
    with pytest.raises(SnapshotFormatError):
        ExtractedDocument.from_json(json.dumps(data))


def test_null_producer_is_accepted() -> None:
    data = _sample_data()
    data["producer"] = None
    assert ExtractedDocument.from_json(json.dumps(data)).producer is None
