"""Tests for removing customer blocks and instruction lines."""

import re
from dataclasses import replace

import pytest

from app.parsers.document import ExtractedDocument, Line, Page, Word
from app.parsers.redaction import (
    AllowList,
    HeaderField,
    RedactionLabels,
    TableEnd,
    redact_document,
    redaction_verified,
)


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
CUSTOMER_LABELS = RedactionLabels(
    ("Customer Details",), ("Item Qty Price",), (), known_producers=frozenset({"synthetic"})
)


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
    assert redacted.text == "Order ID: 1\nCustomer Details\nItem Qty Price\nPaneer Tikka 1 250.00"
    for secret in ("Ravi", "MG Road", "9876543210"):
        assert secret not in redacted.text


def test_redact_drops_instruction_lines() -> None:
    labels = RedactionLabels((), (), (re.compile(r"^Special Instructions?:", re.IGNORECASE),))
    doc = make_document(["Order ID: 1", "Special instructions: call 98xxxxxx", "Total 10.00"])
    assert redact_document(doc, labels).text == "Order ID: 1\nTotal 10.00"


def test_redact_block_without_end_label_runs_to_the_end() -> None:
    doc = make_document(["Order ID: 1", "Customer Details", "Ravi K"])
    assert redact_document(doc, CUSTOMER_LABELS).text == "Order ID: 1\nCustomer Details"


def test_redact_block_continues_across_pages() -> None:
    doc = make_document(["Customer Details", "Ravi K"], ["Flat 4", "Item Qty Price", "Paneer"])
    redacted = redact_document(doc, CUSTOMER_LABELS)
    assert redacted.text == "Customer Details\nItem Qty Price\nPaneer"
    assert [len(page.lines) for page in redacted.pages] == [1, 2]


def test_redact_ignores_end_label_outside_a_block() -> None:
    doc = make_document(["Item Qty Price", "Paneer"])
    assert redact_document(doc, CUSTOMER_LABELS).text == "Item Qty Price\nPaneer"


def test_redact_without_labels_changes_nothing() -> None:
    doc = make_document(["Order ID: 1", "Ravi K"])
    assert redact_document(doc, NO_LABELS) == replace(doc, producer=None)  # unknown producer


def test_redact_keeps_page_geometry_and_producer() -> None:
    doc = make_document(["Customer Details", "x"])
    redacted = redact_document(doc, CUSTOMER_LABELS)
    assert redacted.producer == "synthetic"
    assert (redacted.pages[0].width, redacted.pages[0].height) == (595.0, 842.0)


def test_redaction_verified_finds_label_on_any_page() -> None:
    doc = make_document(["Order ID: 1"], ["  Customer Details", "Ravi K"])
    assert redaction_verified(doc, CUSTOMER_LABELS)


def test_redaction_verified_is_false_when_layout_drifted() -> None:
    doc = make_document(["Order ID: 1", "Deliver To", "Ravi K"])
    assert not redaction_verified(doc, CUSTOMER_LABELS)


def test_block_leaves_a_label_only_stub() -> None:
    """The stub carries the configured label, never the printed line (which may hold PII)."""
    doc = make_document(["CUSTOMER DETAILS: Ravi K", "Flat 4", "Item Qty Price"])
    redacted = redact_document(doc, CUSTOMER_LABELS)
    assert redacted.text == "Customer Details\nItem Qty Price"
    assert "Ravi" not in redacted.to_json()


def test_stub_sits_where_the_block_started() -> None:
    word = Word("Customer", 42.0, 100.0, 90.0, 110.0)
    line = Line("Customer Details", (word,), 100.0, 110.0)
    doc = ExtractedDocument(pages=(Page(1, 595.0, 842.0, (line,)),), producer=None)
    stub = redact_document(doc, CUSTOMER_LABELS).pages[0].lines[0]
    assert stub.words == (Word("Customer Details", 42.0, 100.0, 42.0, 110.0),)
    assert (stub.top, stub.bottom) == (100.0, 110.0)


def test_redaction_is_idempotent_and_keeps_the_block_start() -> None:
    """So a stored snapshot still proves redaction ran, and re-redacting it is a no-op."""
    doc = make_document(["Order ID: 1", "Customer Details", "Ravi K", "Item Qty Price", "x"])
    once = redact_document(doc, CUSTOMER_LABELS)
    assert redaction_verified(once, CUSTOMER_LABELS)
    assert redact_document(once, CUSTOMER_LABELS) == once


EMAIL_DROP = RedactionLabels(
    ("Customer Details",), ("Item Qty Price",), (re.compile(r"[\w.]+@[\w.]+"),)
)


def test_block_closing_line_is_kept_as_a_stub_of_its_end_label() -> None:
    doc = make_document(["Customer Details", "Ravi K", "Item Qty Price help@example.com", "x"])
    redacted = redact_document(doc, EMAIL_DROP)
    assert redacted.text == "Customer Details\nItem Qty Price\nx"
    assert "example.com" not in redacted.to_json()


def test_redaction_is_idempotent_when_the_closing_line_matches_a_drop_pattern() -> None:
    """Dropping the closing line would leave the block open on a second pass."""
    doc = make_document(["Customer Details", "Ravi K", "Item Qty Price help@example.com", "x"])
    once = redact_document(doc, EMAIL_DROP)
    assert redact_document(once, EMAIL_DROP) == once


def test_unblocked_line_matching_a_drop_pattern_is_still_dropped() -> None:
    doc = make_document(["Item Qty Price help@example.com", "x"])
    assert redact_document(doc, EMAIL_DROP).text == "x"


def test_block_closing_line_value_is_never_kept() -> None:
    """The closing line may carry the customer's own data (e.g. the place of supply)."""
    labels = RedactionLabels(("Customer Name",), ("Place of Supply",), ())
    doc = make_document(["Customer Name: Ravi K", "Place of Supply: Sampleland (99)", "x"])
    assert redact_document(doc, labels).text == "Customer Name\nPlace of Supply\nx"


# --- Allow-lists and per-part verification ---------------------------------------------------

TABLE = "Item Qty Price"
ALLOW_LIST = RedactionLabels(
    ("Customer Name",),
    ("Place of Supply",),
    (),
    allow_list=AllowList(
        table_headers=(TABLE,),
        table_ends=(TableEnd("Total", amounts=1),),
        header_lines=(re.compile(r"Tax Invoice"),),
        header_fields=(
            HeaderField("Shop GSTIN", re.compile(r"[0-9A-Z]{15}")),
            HeaderField("Shop Name", re.compile(r"[^:]+"), free_text=True),
        ),
        footer_lines=(re.compile(r"Thank you"), re.compile(r"Paid in full")),
        fixed_footer_lines=(re.compile(r"Paid 1\.00 for order 8000000001\."),),
        customer_name_labels=("Customer Name",),
        known_header_labels=("Shop Address", "Owner"),
    ),
)


def placed_document(*lines: tuple[str, float]) -> ExtractedDocument:
    """One page of single-line text runs, each ``(text, word_gap_pt)``: words 20 pt wide,
    separated by the given gap."""
    built: list[Line] = []
    for row, (text, gap) in enumerate(lines):
        words: list[Word] = []
        x = 40.0
        for piece in text.split():
            words.append(Word(piece, x, 10.0 * row, x + 20.0, 10.0 * row + 8))
            x += 20.0 + gap
        built.append(Line(" ".join(text.split()), tuple(words), 10.0 * row, 10.0 * row + 8))
    return ExtractedDocument(pages=(Page(1, 595.0, 842.0, tuple(built)),), producer=None)


def test_allow_list_keeps_only_known_lines_outside_the_table() -> None:
    doc = make_document(
        [
            "Tax Invoice",
            "Shop GSTIN: 08ABCDE1234F1Z5",
            "Owner: Test Proprietor",  # unknown label: dropped unread
            "Customer Name: Ravi K",
            "Place of Supply: Sampleland",
            TABLE,
            "Paneer 1 250.00",
            "Owner: inside the table is left to the parser",
            "Total 250.00",
            "Thank you",
            "Billed to Ravi K",  # unknown footer line: dropped unread
            "Paid in full",
        ]
    )
    redacted = redact_document(doc, ALLOW_LIST)
    assert redacted.text == (
        "Tax Invoice\nShop GSTIN: 08ABCDE1234F1Z5\nCustomer Name\nPlace of Supply\n"
        f"{TABLE}\nPaneer 1 250.00\nOwner: inside the table is left to the parser\n"
        "Total 250.00\nThank you\nPaid in full"
    )
    assert redact_document(redacted, ALLOW_LIST) == redacted


@pytest.mark.parametrize(
    "line",
    ["Shop GSTIN: 08abcde1234f1z5", "Shop GSTIN: 08ABCDE1234F1Z5 (Regular)", "Shop GSTIN: NA"],
)
def test_known_field_with_an_unfit_value_becomes_a_label_stub(line: str) -> None:
    doc = make_document(["Customer Name: A", "Place of Supply", line, TABLE])
    redacted = redact_document(doc, ALLOW_LIST)
    assert "Shop GSTIN" in redacted.text.splitlines()
    assert line not in redacted.text
    assert redact_document(redacted, ALLOW_LIST) == redacted


def test_two_column_lines_never_survive_outside_the_table() -> None:
    doc = placed_document(
        ("Customer Name: A", 2.0),
        ("Place of Supply", 2.0),
        ("Tax Invoice", 2.0),
        ("Tax Invoice", 2.0),
        ("Shop GSTIN: 08ABCDE1234F1Z5 Ravi", 12.0),  # a second column on a field line
        (TABLE, 2.0),
        ("Total 1.00", 30.0),  # wide gaps inside the table are normal
        ("Thank you", 12.0),
        ("Paid in full", 2.0),
    )
    # The second "Tax Invoice" is written with a run of spaces, as a second column would be.
    lines = list(doc.pages[0].lines)
    lines[3] = replace(lines[3], text="Tax  Invoice")
    doc = replace(doc, pages=(replace(doc.pages[0], lines=tuple(lines)),))
    kept = redact_document(doc, ALLOW_LIST).text.splitlines()
    assert kept == [
        "Customer Name",
        "Place of Supply",
        "Tax Invoice",
        "Shop GSTIN",
        TABLE,
        "Total 1.00",
        "Paid in full",
    ]


def test_allow_list_drops_a_drifted_customer_label() -> None:
    doc = make_document(["Tax Invoice", "Customer: Ravi K", TABLE, "x"])
    redacted = redact_document(doc, ALLOW_LIST)
    assert "Ravi" not in redacted.to_json()
    assert not redaction_verified(doc, ALLOW_LIST)


def test_allow_list_filters_a_page_without_a_table_throughout() -> None:
    doc = make_document(["Tax Invoice", "Ravi K"])
    assert redact_document(doc, ALLOW_LIST).text == "Tax Invoice"


def test_allow_list_lines_match_whole_lines_only() -> None:
    doc = make_document(["Tax Invoice Customer Name: Ravi K", TABLE])
    assert redact_document(doc, ALLOW_LIST).text == TABLE


def test_page_without_its_totals_row_is_not_verified() -> None:
    """Without a totals row the table runs to the page end, so the footer would bypass the
    footer allow-list: the page must fail verification (no snapshot is kept)."""
    doc = make_document(["Customer Name: A", "Place of Supply", TABLE, "row", "Billed to B"])
    assert not redaction_verified(doc, ALLOW_LIST)
    drifted = make_document(
        ["Customer Name: A", "Place of Supply", TABLE, "row", "Grand Total 1.00", "Billed to B"]
    )
    assert not redaction_verified(drifted, ALLOW_LIST)


def test_page_with_two_totals_rows_is_not_verified() -> None:
    doc = make_document(
        ["Customer Name: A", "Place of Supply", TABLE, "Total 1.00", "x", "Total 2.00"]
    )
    assert not redaction_verified(doc, ALLOW_LIST)


@pytest.mark.parametrize(
    "line",
    [
        "Total Feast",
        "Total Feast 120.00",
        "Total 1.00 extra",
        "Total",
        "Total 250",  # an amount without paise
        "Total 302000",  # a number that is not an amount (a PIN code)
        "Total 1.0",
        "Total 1.00 2.00",  # more amounts than the row prints
    ],
)
def test_only_a_totals_shaped_row_ends_the_table(line: str) -> None:
    """A totals row is its label then exactly its number of two-decimal amounts; anything
    else (a wrapped item name starting with "Total", a stray number) is still a table line."""
    doc = make_document(
        ["Customer Name: A", "Place of Supply", TABLE, line, "Total 1,250.00", "Thank you"]
    )
    redacted = redact_document(doc, ALLOW_LIST)
    assert redacted.text.splitlines()[3:] == [line, "Total 1,250.00", "Thank you"]
    assert redaction_verified(doc, ALLOW_LIST)


@pytest.mark.parametrize("totals", ["Total 1.00 302000", "Total 302000", "Total 1.00 2.00"])
def test_page_whose_totals_row_is_not_totals_shaped_is_not_verified(totals: str) -> None:
    """Finding R-1: a number on the totals line that is not one of its amounts (a customer's
    PIN code) means the row is not a totals row, so the page fails closed and no snapshot is
    kept, instead of the number being stored with the row."""
    doc = make_document(["Customer Name: A", "Place of Supply", TABLE, totals, "Thank you"])
    assert not redaction_verified(doc, ALLOW_LIST)


def test_every_part_needs_its_own_block_start() -> None:
    """A block on page 2 says nothing about page 1."""
    both = make_document(
        ["Customer Name: A", "Place of Supply", TABLE, "Total 1.00"],
        ["Customer Name: B", TABLE, "Total 1.00"],
    )
    page_one_drifted = make_document(
        ["Customer: A", TABLE, "Total 1.00"],
        ["Customer Name: B", "Place of Supply", TABLE, "Total 1.00"],
    )
    assert redaction_verified(both, ALLOW_LIST)
    assert not redaction_verified(page_one_drifted, ALLOW_LIST)


def test_page_without_a_table_header_is_not_verified() -> None:
    """A page whose table header drifted would otherwise be filtered away unnoticed."""
    doc = make_document(
        ["Customer Name: A", "Place of Supply", TABLE, "Total 1.00"], ["Customer Name: B"]
    )
    assert not redaction_verified(doc, ALLOW_LIST)


def test_block_start_below_the_table_does_not_verify_a_part() -> None:
    doc = make_document([TABLE, "Customer Name: A", "Total 1.00"])
    assert not redaction_verified(doc, ALLOW_LIST)


def test_document_without_pages_or_tables_is_not_verified() -> None:
    assert not redaction_verified(make_document(["Customer Name: A"]), ALLOW_LIST)
    assert not redaction_verified(ExtractedDocument(pages=(), producer=None), ALLOW_LIST)


def test_page_with_two_table_headers_is_not_verified() -> None:
    doc = make_document(["Customer Name: A", "Place of Supply", TABLE, "Total 1.00", TABLE])
    assert not redaction_verified(doc, ALLOW_LIST)


# --- Free-text fields and fixed footer lines -------------------------------------------------

VALID_PART = ["Customer Name: Ravi Kumar", "Place of Supply"]


@pytest.mark.parametrize(
    "line", ["Shop Name: Spice Hub Ravi", "Shop Name: KUMAR Foods", "Shop Name: Spice ravi Hub"]
)
def test_free_text_field_sharing_a_customer_name_word_becomes_a_stub(line: str) -> None:
    """A customer name joined at normal word spacing looks like a longer shop name; one that
    shares a 3+ character word with the printed customer name is caught."""
    doc = make_document([line, *VALID_PART, TABLE, "Total 1.00"])
    redacted = redact_document(doc, ALLOW_LIST)
    assert redacted.text.splitlines()[0] == "Shop Name"
    assert "Ravi" not in redacted.to_json() and "Kumar" not in redacted.to_json().title()
    assert redact_document(redacted, ALLOW_LIST) == redacted


@pytest.mark.parametrize(
    ("customer", "line"),
    [
        ("Customer Name: राजेश कुमार", "Shop Name: Spice Hub राजेश"),
        ("Customer Name: राजेश कुमार", "Shop Name: कुमार भोजनालय"),
        ("Customer Name: श्वेता Rao", "Shop Name: Spice श्वेता"),
        ("Customer Name: राम Rao", "Shop Name: राम Dhaba"),  # a 3-code-point name
    ],
)
def test_free_text_field_sharing_a_devanagari_name_word_becomes_a_stub(
    customer: str, line: str
) -> None:
    """Finding N-2: vowel signs and the virama are part of a Devanagari word, so a Hindi
    customer name joined to the shop name is caught like a Latin one."""
    doc = make_document([line, customer, "Place of Supply", TABLE, "Total 1.00"])
    redacted = redact_document(doc, ALLOW_LIST)
    assert redacted.text.splitlines()[0] == "Shop Name"
    assert line not in redacted.text


def test_free_text_field_sharing_only_short_words_is_kept() -> None:
    doc = make_document(["Customer Name: Al Ng", "Place of Supply", "Shop Name: Al Ng Cafe", TABLE])
    assert "Shop Name: Al Ng Cafe" in redact_document(doc, ALLOW_LIST).text


@pytest.mark.parametrize(
    "below",
    [
        "Shop GSTIN: 08ABCDE1234F1Z5",  # a header field
        "Shop GSTIN",  # its stub from an earlier redaction
        "Shop Address: 1 Test Lane",  # a known header label (the line itself is dropped)
        "SHOP ADDRESS: 1 Test Lane",  # labels match in any case
        "Owner",  # a known label, printed without a value
        "Tax Invoice",  # a known header line
        "Customer Name: Ravi K",  # a block start
    ],
)
def test_free_text_field_followed_by_a_known_line_is_kept(below: str) -> None:
    doc = make_document(["Shop Name: Spice Hub", below, *VALID_PART, TABLE, "Total 1.00"])
    assert redact_document(doc, ALLOW_LIST).text.splitlines()[0] == "Shop Name: Spice Hub"


@pytest.mark.parametrize(
    "below",
    [
        "Unit 2: Annexe",
        "Bar & Grill: Since 1999",
        "(A Unit of: Foo Pvt Ltd)",
        "Kitchen:",
        "And Sons",
        "Annexe 2",
        "Owner Kitchen: Est. 1990",  # a known label must be followed by ":" or end the line
        "Ownership: Test Trust",
        "Tax Invoice Kitchen",  # not the whole known header line
    ],
)
def test_free_text_field_followed_by_any_other_line_becomes_a_stub(below: str) -> None:
    """Finding N-1: continuation is decided by what the next line starts with, not by whether
    it holds a colon; a wrapped name can hold one ("Unit 2: Annexe")."""
    doc = make_document(["Shop Name: Spice", below, *VALID_PART, TABLE, "Total 1.00"])
    redacted = redact_document(doc, ALLOW_LIST)
    assert redacted.text.splitlines()[0] == "Shop Name"
    assert "Spice" not in redacted.text
    assert redact_document(redacted, ALLOW_LIST) == redacted


def test_free_text_field_on_the_last_header_line_is_kept() -> None:
    doc = make_document([*VALID_PART, "Shop Name: Spice Hub", TABLE, "Total 1.00"])
    assert "Shop Name: Spice Hub" in redact_document(doc, ALLOW_LIST).text


def test_fixed_footer_line_is_kept_whatever_its_word_spacing() -> None:
    """A fully fixed line cannot carry a second column (fullmatch), so a wide gap where a glyph
    was extracted onto its own line does not drop it; any extra word still does."""
    doc = placed_document(
        ("Customer Name: A", 2.0),
        ("Place of Supply", 2.0),
        (TABLE, 2.0),
        ("Total 1.00", 30.0),
        ("Paid 1.00 for order 8000000001.", 12.0),
        ("Paid 1.00 for order 8000000001. Ravi", 2.0),
    )
    kept = redact_document(doc, ALLOW_LIST).text.splitlines()
    assert kept[-1] == "Paid 1.00 for order 8000000001."
    assert "Ravi" not in redact_document(doc, ALLOW_LIST).text


def test_redact_keeps_only_a_known_producer() -> None:
    """The /Producer string is free text and goes into the snapshot, so only a known value
    survives redaction; anything else (it could hold a name) is dropped."""
    known = RedactionLabels((), (), (), known_producers=frozenset({"synthetic"}))
    doc = make_document(["Order ID: 1"])
    assert redact_document(doc, known).producer == "synthetic"
    assert redact_document(doc, NO_LABELS).producer is None
    assert redact_document(replace(doc, producer=None), known).producer is None


@pytest.mark.parametrize(
    ("line", "opens"),
    [
        ("Delivery Addressing Pvt", False),
        ("Delivery Address: x", True),
        ("DELIVERY ADDRESS", True),
        ("Name: Someone", True),
        # "Name:" configured with its colon still matches the bare label (fails closed).
        ("Name", True),
        # Whole-label semantics: without a colon, trailing text means it is not a block start.
        ("Delivery Address Flat 4", False),
    ],
)
def test_block_start_needs_the_whole_label(line: str, opens: bool) -> None:
    labels = RedactionLabels(("Delivery Address", "Name:"), ("Item Qty Price",), ())
    doc = make_document([line, "Private", "Item Qty Price"])
    kept = [row.text for row in redact_document(doc, labels).pages[0].lines]
    assert (len(kept) == 2) is opens
    assert ("Private" in kept) is not opens
    assert redaction_verified(doc, labels) is opens
