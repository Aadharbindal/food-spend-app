"""Accuracy against real invoices in ``samples/invoices`` (gitignored, real user data).

The PDFs are never copied into ``tests/``, and neither their content nor their file names are
printed: test ids are sample numbers, and a mismatch names only the differing fields. With no
PDFs present the test skips loudly (``-rs`` in pyproject shows the reason in every run).
"""

from pathlib import Path

import pytest
from tests.golden import comparable, load_expected

from app.parsers.sandbox import parse_pdf_sandboxed
from app.tools.expected import expected_path

SAMPLES_DIR = Path(__file__).resolve().parents[3] / "samples" / "invoices"
SAMPLES = sorted(SAMPLES_DIR.glob("*.pdf")) if SAMPLES_DIR.is_dir() else []


def differing_fields(actual: dict[str, object], expected: dict[str, object]) -> list[str]:
    return sorted(key for key in expected if actual.get(key) != expected[key])


def test_real_samples_match_golden() -> None:
    if not SAMPLES:
        pytest.skip("SKIPPED: no real samples (samples/invoices holds no PDFs)")
    failures: dict[str, list[str]] = {}
    for index, pdf in enumerate(SAMPLES):
        if not expected_path(pdf).is_file():
            failures[f"sample-{index}"] = ["no expected.json (run the label helper)"]
            continue
        outcome = parse_pdf_sandboxed(pdf.read_bytes())
        if outcome.invoice is None:
            failures[f"sample-{index}"] = [f"error_code={outcome.error_code}"]
            continue
        diff = differing_fields(
            comparable(outcome.invoice).model_dump(), load_expected(pdf).model_dump()
        )
        if diff:
            failures[f"sample-{index}"] = diff
    assert not failures, failures
