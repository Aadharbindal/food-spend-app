"""Tests for removing customer blocks and instruction lines."""

import re

from app.parsers.document import ExtractedDocument, Line, Page
from app.parsers.redaction import RedactionLabels, has_block_start, redact_document


def make_document(*pages: list[str]) -> ExtractedDocument:
    return ExtractedDocument(
        pages=tuple(
            Page(
                number=number,
                width=595.0,
                height=842.0,
                lines=tuple(
                    Line(text, (), 10.0 * row, 10.0 * row + 8) for row, text in enumerate(p)
                ),
            )
            for number, p in enumerate(pages, start=1)
        ),
        producer="synthetic",
    )


NO_LABELS = RedactionLabels((), (), ())
CUSTOMER_LABELS = RedactionLabels(("Customer Details",), ("Item Qty Price",), ())


def test_redact_removes_customer_block() -> None:
    doc = make_document(
        [
            "Order ID: 1",
            "Customer Details",
            "Ravi K",
            "Flat 4, MG Road",
            "9876543210",
            "Item Qty Price",
            "Paneer Tikka 1 250.00",
        ]
    )
    redacted = redact_document(doc, CUSTOMER_LABELS)
    assert redacted.text == "Order ID: 1\nItem Qty Price\nPaneer Tikka 1 250.00"
    for secret in ("Ravi", "MG Road", "9876543210"):
        assert secret not in redacted.text


def test_redact_drops_instruction_lines() -> None:
    labels = RedactionLabels((), (), (re.compile(r"^Special Instructions?:", re.IGNORECASE),))
    doc = make_document(["Order ID: 1", "Special instructions: call 98xxxxxx", "Total 10.00"])
    assert redact_document(doc, labels).text == "Order ID: 1\nTotal 10.00"


def test_redact_block_without_end_label_runs_to_the_end() -> None:
    doc = make_document(["Order ID: 1", "Customer Details", "Ravi K"])
    assert redact_document(doc, CUSTOMER_LABELS).text == "Order ID: 1"


def test_redact_block_continues_across_pages() -> None:
    doc = make_document(["Customer Details", "Ravi K"], ["Flat 4", "Item Qty Price", "Paneer"])
    redacted = redact_document(doc, CUSTOMER_LABELS)
    assert redacted.text == "Item Qty Price\nPaneer"
    assert [len(page.lines) for page in redacted.pages] == [0, 2]


def test_redact_ignores_end_label_outside_a_block() -> None:
    doc = make_document(["Item Qty Price", "Paneer"])
    assert redact_document(doc, CUSTOMER_LABELS).text == "Item Qty Price\nPaneer"


def test_redact_without_labels_changes_nothing() -> None:
    doc = make_document(["Order ID: 1", "Ravi K"])
    assert redact_document(doc, NO_LABELS) == doc


def test_redact_keeps_page_geometry_and_producer() -> None:
    doc = make_document(["Customer Details", "x"])
    redacted = redact_document(doc, CUSTOMER_LABELS)
    assert redacted.producer == "synthetic"
    assert (redacted.pages[0].width, redacted.pages[0].height) == (595.0, 842.0)


def test_has_block_start_finds_label_on_any_page() -> None:
    doc = make_document(["Order ID: 1"], ["  Customer Details", "Ravi K"])
    assert has_block_start(doc, CUSTOMER_LABELS)


def test_has_block_start_is_false_when_layout_drifted() -> None:
    doc = make_document(["Order ID: 1", "Deliver To", "Ravi K"])
    assert not has_block_start(doc, CUSTOMER_LABELS)
