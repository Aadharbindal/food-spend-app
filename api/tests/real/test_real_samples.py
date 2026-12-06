"""Accuracy against real invoices in ``samples/invoices`` (gitignored, real user data).

Each PDF (searched recursively, e.g. ``samples/invoices/zomato/``) needs a hand-checked golden
``<name>.expected.json`` next to it, written from the printed numbers and never from parser
output. Every sample must parse with status ``parsed`` (its layout fingerprint is known, so no
review reason at all) and match its golden field by field.

The PDFs are never copied into ``tests/``, and neither their content nor their file names are
printed: test ids are sample numbers, and a mismatch names only the differing fields. With no
PDFs present (as on CI) the test skips loudly (``-rs`` in pyproject shows the reason every run).
"""

import re
from pathlib import Path

import pytest
from tests.golden import load_expected

from app.parsers.document import ExtractedDocument, load_document
from app.parsers.pipeline import ParseOutcome
from app.parsers.sandbox import parse_pdf_sandboxed
from app.parsers.zomato import labels
from app.tools.expected import ExpectedInvoice, expected_path

SAMPLES_DIR = Path(__file__).resolve().parents[3] / "samples" / "invoices"
SAMPLES = sorted(SAMPLES_DIR.rglob("*.pdf")) if SAMPLES_DIR.is_dir() else []


def differing_fields(actual: dict[str, object], expected: dict[str, object]) -> list[str]:
    return sorted(key for key in expected if actual.get(key) != expected[key])


def sample_failures(pdf: Path) -> list[str]:
    """What is wrong with one sample: field names and statuses only, never content."""
    if not expected_path(pdf).is_file():
        return ["no expected.json (write the golden from the printed PDF)"]
    outcome = parse_pdf_sandboxed(pdf.read_bytes())
    if outcome.invoice is None:
        return [f"error_code={outcome.error_code}"]
    failures = [] if outcome.status == "parsed" else [f"status={outcome.status}"]
    actual = ExpectedInvoice.from_parsed(outcome.invoice).model_dump()
    return failures + differing_fields(actual, load_expected(pdf).model_dump())


def test_real_samples_match_golden() -> None:
    if not SAMPLES:
        pytest.skip("SKIPPED: no real samples (samples/invoices holds no PDFs)")
    failures = {
        f"sample-{index}": problems
        for index, pdf in enumerate(SAMPLES, start=1)
        if (problems := sample_failures(pdf))
    }
    assert not failures, failures


# --- Personal data on real files (local only) -------------------------------------------------

# Words of the labels themselves; everything else on a customer line is the customer's.
_LABEL_WORDS = {"customer", "name", "details", "delivery", "address", "gstin", "unregistered"}
_LABEL_WORDS |= {"state", "and", "place", "of", "supply", "legal", "entity"}
_OWNER_LABEL = "legal entity name"


def personal_tokens(doc: ExtractedDocument) -> set[str]:
    """Words printed only on customer-block or owner lines of the UNREDACTED document.

    Derived at run time, never written down. Found independently of ``redact_document``: a
    block runs from a line starting with a start label through the line starting with an end
    label (its value is the customer's state). Words that are also printed on any other line
    (a city in the restaurant address, say) cannot prove a leak and are left out, and so are
    short numbers (a house number would match amounts and quantities); 6+ digits stay (PIN
    codes, phone numbers).
    """
    starts = tuple(s.casefold() for s in labels.CUSTOMER_BLOCK_START)
    ends = tuple(e.casefold() for e in labels.CUSTOMER_BLOCK_END)
    personal: set[str] = set()
    elsewhere: set[str] = set()
    inside = False
    for page in doc.pages:
        for line in page.lines:
            text = line.text.strip().casefold()
            words = set(re.findall(r"\w{3,}", text))
            if not inside and text.startswith(starts):
                inside = True
            if inside or text.startswith(_OWNER_LABEL):
                personal |= words
                if text.startswith(ends):
                    inside = False
            else:
                elsewhere |= words
    candidates = personal - elsewhere - _LABEL_WORDS
    return {token for token in candidates if not token.isdigit() or len(token) >= 6}


def outcome_texts(outcome: ParseOutcome) -> str:
    """Every text the outcome stores: the invoice's string fields and the snapshot's lines
    (word coordinates are left out: a house number would match them)."""
    texts: list[str] = [outcome.snapshot.text] if outcome.snapshot else []
    pending: list[object] = [outcome.invoice.model_dump(mode="json")] if outcome.invoice else []
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, str):
            texts.append(value)
    return "\n".join(texts).casefold()


def test_real_samples_leak_no_customer_data() -> None:
    """No customer-block or owner word in the outcome (invoice and snapshot); the order ID is
    kept. Failures report counts only, never the words."""
    if not SAMPLES:
        pytest.skip("SKIPPED: no real samples (samples/invoices holds no PDFs)")
    failures: dict[str, str] = {}
    for index, pdf in enumerate(SAMPLES, start=1):
        tokens = personal_tokens(load_document(pdf.read_bytes()))
        outcome = parse_pdf_sandboxed(pdf.read_bytes())
        stored = outcome_texts(outcome)
        leaked = [token for token in tokens if re.search(rf"(?<!\w){token}(?!\w)", stored)]
        order_id = outcome.invoice.external_order_id if outcome.invoice else ""
        snapshot_text = outcome.snapshot.text if outcome.snapshot else ""
        kept_order = bool(order_id) and order_id in snapshot_text
        if not tokens or leaked or not kept_order:
            failures[f"sample-{index}"] = (
                f"tokens={len(tokens)} leaked={len(leaked)} order_id_kept={kept_order}"
            )
    assert not failures, failures
