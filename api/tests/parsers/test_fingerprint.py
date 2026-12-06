"""Tests for the layout fingerprint."""

from dataclasses import replace

from app.parsers.document import ExtractedDocument, Line, Page
from app.parsers.fingerprint import layout_fingerprint, present_anchors

ANCHORS = ("Tax Invoice", "Order ID", "Grand Total")


def make_document(
    lines: list[str], producer: str | None = "gen", size: tuple[float, float] = (595.0, 842.0)
) -> ExtractedDocument:
    page_lines = tuple(Line(text, (), 10.0 * row, 10.0 * row + 8) for row, text in enumerate(lines))
    return ExtractedDocument(pages=(Page(1, size[0], size[1], page_lines),), producer=producer)


DOC = make_document(["Tax Invoice", "Order ID: 1", "Grand Total 10.00"])


def test_fingerprint_is_stable_for_the_same_document() -> None:
    assert layout_fingerprint(DOC, ANCHORS) == layout_fingerprint(DOC, ANCHORS)
    assert len(layout_fingerprint(DOC, ANCHORS)) == 64


def test_fingerprint_changes_when_an_anchor_disappears() -> None:
    missing = make_document(["Tax Invoice", "Order ID: 1", "Total 10.00"])
    assert layout_fingerprint(missing, ANCHORS) != layout_fingerprint(DOC, ANCHORS)


def test_fingerprint_ignores_line_order_and_anchor_order() -> None:
    reordered = make_document(["Grand Total 10.00", "Tax Invoice", "Order ID: 1"])
    assert layout_fingerprint(reordered, ANCHORS) == layout_fingerprint(DOC, ANCHORS)
    assert layout_fingerprint(DOC, tuple(reversed(ANCHORS))) == layout_fingerprint(DOC, ANCHORS)


def test_fingerprint_ignores_values_that_are_not_anchors() -> None:
    other_values = make_document(["Tax Invoice", "Order ID: 999", "Grand Total 77.00"])
    assert layout_fingerprint(other_values, ANCHORS) == layout_fingerprint(DOC, ANCHORS)


def test_fingerprint_changes_with_producer() -> None:
    assert layout_fingerprint(replace(DOC, producer="other"), ANCHORS) != layout_fingerprint(
        DOC, ANCHORS
    )


def test_fingerprint_rounds_page_size_to_whole_points() -> None:
    jittered = make_document(
        ["Tax Invoice", "Order ID: 1", "Grand Total 10.00"], size=(595.2, 841.9)
    )
    assert layout_fingerprint(jittered, ANCHORS) == layout_fingerprint(DOC, ANCHORS)


def test_fingerprint_changes_with_page_size() -> None:
    letter = make_document(["Tax Invoice", "Order ID: 1", "Grand Total 10.00"], size=(612, 792))
    assert layout_fingerprint(letter, ANCHORS) != layout_fingerprint(DOC, ANCHORS)


def test_anchors_match_case_insensitively() -> None:
    upper = make_document(["TAX INVOICE", "ORDER ID: 1", "GRAND TOTAL 10.00"])
    assert present_anchors(upper, ANCHORS) == set(ANCHORS)
    assert layout_fingerprint(upper, ANCHORS) == layout_fingerprint(DOC, ANCHORS)
