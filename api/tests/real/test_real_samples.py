"""Accuracy against real invoices in ``samples/invoices`` (gitignored, real user data).

Each PDF (searched recursively, e.g. ``samples/invoices/zomato/``) needs a hand-checked golden
``<name>.expected.json`` next to it, written from the printed numbers and never from parser
output. Every sample must parse with status ``parsed`` (its layout fingerprint is known, so no
review reason at all) and match its golden field by field.

The PDFs are never copied into ``tests/``, and neither their content nor their file names are
printed: test ids are sample numbers, and a mismatch names only the differing fields. With no
PDFs present (as on CI) the test skips loudly (``-rs`` in pyproject shows the reason every run).
"""

from pathlib import Path

import pytest
from tests.golden import load_expected

from app.parsers.sandbox import parse_pdf_sandboxed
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
