"""A Zomato invoice file holds whichever of an order's bills Zomato issued: the restaurant's, its
own platform fee, the delivery partner's. Every one of them counts, with or without the food."""

from __future__ import annotations

from dataclasses import replace

import pytest
from tests.fixtures.synth.build_all import FIXTURE_DIR
from tests.fixtures.synth.generate import (
    CUSTOMER_ADDRESS,
    CUSTOMER_INSTRUCTION,
    CUSTOMER_NAME,
    CUSTOMER_PHONE,
    DELIVERY_PARTNER_NAME,
    build_zomato_invoice,
)
from tests.fixtures.synth.specs import FEE_SPECS
from tests.golden import comparable, load_expected

from app.parsers.document import ExtractedDocument, Line, load_document
from app.parsers.models import ChargeKind, DocKind, ReviewReason
from app.parsers.pipeline import ParseOutcome, parse_document
from app.parsers.registry import default_registry

NAMES = sorted(FEE_SPECS)
FEES = "zomato_fees_only"
ALL_THREE = "zomato_all_three_bills"
PII = (
    CUSTOMER_NAME,
    CUSTOMER_ADDRESS,
    CUSTOMER_INSTRUCTION,
    CUSTOMER_PHONE,
    DELIVERY_PARTNER_NAME,
)


def document(name: str) -> ExtractedDocument:
    return load_document((FIXTURE_DIR / f"{name}.pdf").read_bytes())


def parsed(doc: ExtractedDocument) -> ParseOutcome:
    return parse_document(doc, default_registry())


def edited(doc: ExtractedDocument, page: int, start: str, to: str | None) -> ExtractedDocument:
    """The document with the lines of a page that start with ``start`` replaced, or dropped."""

    def edit(line: Line) -> Line | None:
        if not line.text.startswith(start):
            return line
        if to is None:
            return None
        first = line.words[0]
        words = tuple(replace(first, text=word) for word in to.split())
        return replace(line, text=to, words=words)

    lines = tuple(new for line in doc.pages[page].lines if (new := edit(line)) is not None)
    pages = list(doc.pages)
    pages[page] = replace(pages[page], lines=lines)
    return replace(doc, pages=tuple(pages))


@pytest.mark.parametrize("name", NAMES)
def test_the_files_are_read_exactly(name: str) -> None:
    path = FIXTURE_DIR / f"{name}.pdf"
    assert path.read_bytes() == build_zomato_invoice(FEE_SPECS[name])
    outcome = parsed(document(name))
    assert outcome.status == "parsed"
    assert outcome.invoice is not None
    assert comparable(outcome.invoice) == load_expected(path)


@pytest.mark.parametrize("name", NAMES)
def test_nobodys_name_or_address_is_kept(name: str) -> None:
    outcome = parsed(document(name))
    assert outcome.snapshot is not None
    text, kept = document(name).text, outcome.model_dump_json()
    for marker in PII[:-1]:
        assert marker in text
        assert marker not in kept
    assert DELIVERY_PARTNER_NAME not in kept
    assert parsed(outcome.snapshot) == outcome


def test_a_file_without_food_is_a_fee_invoice_with_every_fee() -> None:
    invoice = parsed(document(FEES)).invoice
    assert invoice is not None
    assert (invoice.doc_kind, invoice.merchant, invoice.items) == (DocKind.FEE_INVOICE, None, [])
    fees = {c.kind: c.amount for c in invoice.charges}
    assert (fees[ChargeKind.PLATFORM], fees[ChargeKind.DELIVERY]) == (1490, 3570)
    assert invoice.grand_total == 1758 + 4213


def test_the_delivery_fee_adds_to_the_food_and_the_platform_fee() -> None:
    invoice = parsed(document(ALL_THREE)).invoice
    assert invoice is not None
    assert invoice.doc_kind is DocKind.COMBINED
    assert invoice.merchant is not None
    assert invoice.grand_total == 15120 + 1758 + 4213


@pytest.mark.parametrize("name", [FEES, ALL_THREE])
def test_the_order_of_the_pages_does_not_matter(name: str) -> None:
    doc = document(name)
    turned = replace(
        doc,
        pages=tuple(
            replace(page, number=number) for number, page in enumerate(reversed(doc.pages), start=1)
        ),
    )
    expected, invoice = parsed(doc).invoice, parsed(turned).invoice
    assert invoice == expected


@pytest.mark.parametrize(
    ("start", "to", "reason"),
    [
        ("Total Value", None, ReviewReason.MISSING_FIELD),
        ("(Rate)", None, ReviewReason.MISSING_FIELD),
        ("Amount of INR", None, ReviewReason.MISSING_FIELD),
        (
            "Amount of INR",
            "Amount of INR 42.14 settled through digital mode/payment received "
            "against Order Id: 8000000020 dated 01/10/2026.",
            ReviewReason.ARITHMETIC_MISMATCH,
        ),
        (
            "Amount of INR",
            "Amount of INR 42.13 settled through digital mode/payment received "
            "against Order Id: 8000000029 dated 01/10/2026.",
            ReviewReason.MISSING_FIELD,
        ),
    ],
    ids=["no total", "no lower header", "no sentence", "another amount", "another order"],
)
def test_a_damaged_delivery_page_is_sent_to_review(
    start: str, to: str | None, reason: ReviewReason
) -> None:
    invoice = parsed(edited(document(FEES), 1, start, to)).invoice
    assert invoice is not None
    assert reason in invoice.review_reasons


def test_a_second_delivery_page_is_never_dropped_quietly() -> None:
    doc = document(FEES)
    twice = replace(doc, pages=(*doc.pages, replace(doc.pages[1], number=3)))
    outcome = parsed(twice)
    assert outcome.invoice is not None
    assert ReviewReason.MISSING_FIELD in outcome.invoice.review_reasons
    assert outcome.snapshot is None
