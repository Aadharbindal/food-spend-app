"""Tests for turning an extracted document into a parse outcome."""

import pytest
from pydantic import ValidationError
from tests.parsers.test_models import make_invoice
from tests.parsers.test_redaction import CUSTOMER_LABELS, make_document

from app.parsers.base import Detection, ParserResult, UnsupportedDocKind
from app.parsers.document import ExtractedDocument
from app.parsers.models import DocKind, ParsedInvoice, ReviewReason
from app.parsers.pipeline import ErrorCode, ParseOutcome, SnapshotStatus, parse_document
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
        suspect_wrapped_names: bool = False,
    ):
        self._invoice = invoice
        self._error = error
        self._all_table_lines_placed = all_table_lines_placed
        self._suspect_wrapped_names = suspect_wrapped_names

    def detect(self, doc: ExtractedDocument) -> Detection:
        return Detection(score=1.0, doc_kind=DocKind.MERCHANT_TAX_INVOICE)

    def parse(self, doc: ExtractedDocument) -> ParserResult:
        if self._error is not None:
            raise self._error
        assert self._invoice is not None
        return ParserResult(
            self._invoice,
            all_table_lines_placed=self._all_table_lines_placed,
            suspect_wrapped_names=self._suspect_wrapped_names,
        )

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
    assert outcome.snapshot_status is None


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


def outcome_fields(**overrides: object) -> dict[str, object]:
    """Fields of a consistent, clean ``parsed`` outcome without snapshot, with ``overrides``."""
    base: dict[str, object] = {
        "status": "parsed",
        "invoice": clean_invoice(),
        "snapshot": None,
        "snapshot_status": SnapshotStatus.SKIPPED_UNVERIFIED_REDACTION,
        "error_code": None,
    }
    return base | overrides


@pytest.mark.parametrize(
    "fields",
    [
        outcome_fields(status="failed", invoice=None, snapshot_status=None),
        outcome_fields(
            status="failed",
            invoice=make_invoice(),
            snapshot_status=None,
            error_code="pdf_unprocessable",
        ),
        outcome_fields(invoice=None),
        outcome_fields(invoice=make_invoice()),
        outcome_fields(status="needs_review"),
        outcome_fields(
            status="failed",
            invoice=None,
            snapshot=INVOICE_DOCUMENT,
            snapshot_status=None,
            error_code=ErrorCode.PDF_UNPROCESSABLE,
        ),
        outcome_fields(
            status="failed",
            invoice=None,
            snapshot_status=SnapshotStatus.STORED,
            error_code=ErrorCode.PDF_UNPROCESSABLE,
        ),
        outcome_fields(snapshot_status=None),
        outcome_fields(snapshot=INVOICE_DOCUMENT),
        outcome_fields(snapshot_status=SnapshotStatus.STORED),
    ],
    ids=[
        "failed-without-code",
        "failed-with-invoice",
        "parsed-without-invoice",
        "parsed-with-reasons",
        "needs-review-without-reasons",
        "failed-with-snapshot",
        "failed-with-snapshot-status",
        "parsed-without-snapshot-status",
        "snapshot-with-skipped-status",
        "stored-status-without-snapshot",
    ],
)
def test_inconsistent_outcomes_are_rejected(fields: dict[str, object]) -> None:
    """The parent validates the child's JSON, so contradictory outcomes must not load."""
    with pytest.raises(ValidationError):
        ParseOutcome.model_validate(fields)


def test_snapshot_status_is_stored_when_snapshot_kept() -> None:
    outcome = run(FakeParser(clean_invoice()))
    assert outcome.snapshot is not None
    assert outcome.snapshot_status == "stored"


def test_unplaced_line_gives_skipped_unplaced_line() -> None:
    outcome = run(FakeParser(flagged_invoice(), all_table_lines_placed=False))
    assert outcome.snapshot is None
    assert outcome.snapshot_status == "skipped_unplaced_line"


def test_suspect_wrapped_names_give_skipped_wrapped_name_and_no_review_reason() -> None:
    """A name joined from several printed lines could hide an instruction, but it is no reason
    to doubt the parsed invoice itself (design 7.5)."""
    outcome = run(FakeParser(clean_invoice(), suspect_wrapped_names=True))
    assert outcome.status == "parsed"
    assert outcome.snapshot is None
    assert outcome.snapshot_status == "skipped_wrapped_name"


def test_unverified_redaction_gives_skipped_unverified_redaction() -> None:
    outcome = run(FakeParser(clean_invoice()), DRIFTED_DOCUMENT)
    assert outcome.snapshot is None
    assert outcome.snapshot_status == "skipped_unverified_redaction"


def test_skip_reasons_follow_the_precedence_unplaced_wrapped_unverified() -> None:
    both = FakeParser(flagged_invoice(), all_table_lines_placed=False, suspect_wrapped_names=True)
    assert run(both, DRIFTED_DOCUMENT).snapshot_status == "skipped_unplaced_line"
    wrapped = FakeParser(clean_invoice(), suspect_wrapped_names=True)
    assert run(wrapped, DRIFTED_DOCUMENT).snapshot_status == "skipped_wrapped_name"


def test_failed_outcome_has_no_snapshot_status() -> None:
    assert ParseOutcome.failed(ErrorCode.PDF_UNPROCESSABLE).snapshot_status is None


def test_outcome_with_snapshot_but_skipped_status_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ParseOutcome.from_invoice(
            clean_invoice(), INVOICE_DOCUMENT, SnapshotStatus.SKIPPED_WRAPPED_NAME
        )
