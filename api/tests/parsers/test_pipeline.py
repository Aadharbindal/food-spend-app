"""Tests for turning an extracted document into a parse outcome."""

import pytest
from pydantic import ValidationError
from tests.parsers.test_models import make_invoice
from tests.parsers.test_redaction import CUSTOMER_LABELS, make_document

from app.parsers.base import Detection, ParserResult, UnsupportedDocKind
from app.parsers.document import ExtractedDocument
from app.parsers.models import DocKind, ParsedInvoice, ReviewReason
from app.parsers.pipeline import ErrorCode, ParseOutcome, parse_document
from app.parsers.redaction import RedactionLabels
from app.parsers.registry import ParserRegistry
from app.parsers.validation import compute_confidence

KNOWN_FINGERPRINT = "known-layout"

INVOICE_DOCUMENT = make_document(
    ["Order ID: 1", "Customer Details", "Ravi K", "Item Qty Price", "Paneer Roll 2 300.00"]
)
DRIFTED_DOCUMENT = make_document(["Order ID: 1", "Deliver To", "Ravi K", "Paneer Roll 2 300.00"])


class FakeParser:
    platform = make_invoice().platform
    parser_version = "fake-1"
    known_fingerprints = frozenset({KNOWN_FINGERPRINT})

    def __init__(
        self,
        invoice: ParsedInvoice | None = None,
        error: Exception | None = None,
        *,
        all_table_lines_placed: bool = True,
    ):
        self._invoice = invoice
        self._error = error
        self._all_table_lines_placed = all_table_lines_placed

    def detect(self, doc: ExtractedDocument) -> Detection:
        return Detection(score=1.0, doc_kind=DocKind.MERCHANT_TAX_INVOICE)

    def parse(self, doc: ExtractedDocument) -> ParserResult:
        if self._error is not None:
            raise self._error
        assert self._invoice is not None
        return ParserResult(self._invoice, all_table_lines_placed=self._all_table_lines_placed)

    def redaction_labels(self) -> RedactionLabels:
        return CUSTOMER_LABELS


def clean_invoice(**overrides: object) -> ParsedInvoice:
    fields: dict[str, object] = {
        "layout_fingerprint": KNOWN_FINGERPRINT,
        "review_reasons": [],
        "confidence": 1.0,
    }
    return make_invoice(**(fields | overrides))


def run(parser: FakeParser, doc: ExtractedDocument = INVOICE_DOCUMENT) -> ParseOutcome:
    registry = ParserRegistry()
    registry.register(parser)
    return parse_document(doc, registry)


def test_no_matching_parser_is_not_supported() -> None:
    outcome = parse_document(INVOICE_DOCUMENT, ParserRegistry())
    assert outcome == ParseOutcome.failed(ErrorCode.NOT_SUPPORTED_INVOICE)
    assert (outcome.status, outcome.invoice, outcome.snapshot) == ("failed", None, None)


def test_clean_invoice_with_known_layout_is_parsed() -> None:
    invoice = clean_invoice()
    outcome = run(FakeParser(invoice))
    assert outcome.status == "parsed"
    assert outcome.invoice == invoice
    assert outcome.error_code is None


def test_review_reasons_mean_needs_review() -> None:
    invoice = clean_invoice(review_reasons=[ReviewReason.ARITHMETIC_MISMATCH], confidence=0.6)
    outcome = run(FakeParser(invoice))
    assert outcome.status == "needs_review"
    assert outcome.invoice == invoice


def test_unknown_fingerprint_adds_new_fingerprint_and_recomputes_confidence() -> None:
    invoice = clean_invoice(
        layout_fingerprint="never-seen",
        review_reasons=[ReviewReason.MISSING_FIELD],
        confidence=0.8,
    )
    outcome = run(FakeParser(invoice))
    assert outcome.status == "needs_review"
    assert outcome.invoice is not None
    expected_reasons = [ReviewReason.MISSING_FIELD, ReviewReason.NEW_FINGERPRINT]
    assert outcome.invoice.review_reasons == expected_reasons
    assert outcome.invoice.confidence == compute_confidence(expected_reasons)


def test_new_fingerprint_is_not_added_twice() -> None:
    invoice = clean_invoice(
        layout_fingerprint="never-seen", review_reasons=[ReviewReason.NEW_FINGERPRINT]
    )
    outcome = run(FakeParser(invoice))
    assert outcome.invoice is not None
    assert outcome.invoice.review_reasons == [ReviewReason.NEW_FINGERPRINT]


def test_unsupported_doc_kind_is_unsupported_invoice_type() -> None:
    outcome = run(FakeParser(error=UnsupportedDocKind("platform fee invoice")))
    assert outcome == ParseOutcome.failed(ErrorCode.UNSUPPORTED_INVOICE_TYPE)


def test_snapshot_is_the_redacted_document() -> None:
    outcome = run(FakeParser(clean_invoice()))
    assert outcome.snapshot is not None
    assert outcome.snapshot.text == (
        "Order ID: 1\nCustomer Details\nItem Qty Price\nPaneer Roll 2 300.00"
    )
    assert "Ravi" not in outcome.snapshot.text


def test_no_snapshot_when_customer_block_label_is_missing() -> None:
    """A drifted layout would slip past redaction, so no snapshot is stored at all."""
    outcome = run(FakeParser(clean_invoice()), DRIFTED_DOCUMENT)
    assert outcome.status == "parsed"
    assert outcome.snapshot is None


def flagged_invoice() -> ParsedInvoice:
    reasons = [ReviewReason.MISSING_FIELD]
    return clean_invoice(review_reasons=reasons, confidence=compute_confidence(reasons))


def test_no_snapshot_when_a_table_line_was_not_placed() -> None:
    """A table line the parser could not place (a free-text note under an item) would be kept
    verbatim by redaction, which leaves table lines to the parser; so nothing is stored."""
    outcome = run(FakeParser(flagged_invoice(), all_table_lines_placed=False))
    assert outcome.status == "needs_review"
    assert outcome.invoice == flagged_invoice()
    assert outcome.snapshot is None


def test_snapshot_kept_for_a_flagged_invoice_whose_table_lines_were_all_placed() -> None:
    outcome = run(FakeParser(flagged_invoice()))
    assert outcome.status == "needs_review"
    assert outcome.snapshot is not None


def test_parser_result_with_an_unplaced_line_must_carry_a_review_reason() -> None:
    """An unplaced line means the invoice may be incomplete: it can never pass as parsed."""
    with pytest.raises(ValueError, match="review reason"):
        ParserResult(clean_invoice(), all_table_lines_placed=False)


def test_outcome_json_round_trip_keeps_snapshot() -> None:
    outcome = run(FakeParser(clean_invoice()))
    assert ParseOutcome.model_validate_json(outcome.model_dump_json()) == outcome


@pytest.mark.parametrize(
    "fields",
    [
        {"status": "failed", "invoice": None, "snapshot": None, "error_code": None},
        {
            "status": "failed",
            "invoice": make_invoice(),
            "snapshot": None,
            "error_code": "pdf_unprocessable",
        },
        {"status": "parsed", "invoice": None, "snapshot": None, "error_code": None},
        {"status": "parsed", "invoice": make_invoice(), "snapshot": None, "error_code": None},
        {
            "status": "needs_review",
            "invoice": clean_invoice(),
            "snapshot": None,
            "error_code": None,
        },
        {
            "status": "failed",
            "invoice": None,
            "snapshot": INVOICE_DOCUMENT,
            "error_code": ErrorCode.PDF_UNPROCESSABLE,
        },
    ],
    ids=[
        "failed-without-code",
        "failed-with-invoice",
        "parsed-without-invoice",
        "parsed-with-reasons",
        "needs-review-without-reasons",
        "failed-with-snapshot",
    ],
)
def test_inconsistent_outcomes_are_rejected(fields: dict[str, object]) -> None:
    """The parent validates the child's JSON, so contradictory outcomes must not load."""
    with pytest.raises(ValidationError):
        ParseOutcome.model_validate(fields)
