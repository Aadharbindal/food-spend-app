"""Comparing a parse result with a hand-checked golden ``*.expected.json`` file.

Shared by the synthetic-fixture tests and the real-sample tests, so both apply one rule.
"""

from pathlib import Path

from app.parsers.models import ParsedInvoice, ReviewReason
from app.tools.expected import ExpectedInvoice, expected_path


def load_expected(pdf_path: Path) -> ExpectedInvoice:
    return ExpectedInvoice.model_validate_json(expected_path(pdf_path).read_text(encoding="utf-8"))


def comparable(invoice: ParsedInvoice) -> ExpectedInvoice:
    """The invoice in golden form, without ``new_fingerprint``.

    Goldens list only what is intrinsic to the document (ruling R9). Whether a layout is new
    depends on the parser's ``known_fingerprints``, not on the document, so that one reason is
    always ignored here; the synthetic tests separately assert their fingerprints are known.
    """
    golden = ExpectedInvoice.from_parsed(invoice)
    reasons = [r for r in golden.review_reasons if r is not ReviewReason.NEW_FINGERPRINT]
    return golden.model_copy(update={"review_reasons": reasons})
