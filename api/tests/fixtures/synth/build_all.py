"""Regenerate the committed synthetic fixtures: ``uv run python -m tests.fixtures.synth.build_all``.

Writes ``<name>.pdf`` and ``<name>.expected.json`` next to this file. The golden JSON is
derived from each description (``SynthInvoice``, ``SynthBill``, ``SynthEmail``,
``SynthSummary``), never from
parser output.
"""

from pathlib import Path

from tests.fixtures.synth.generate import (
    SynthInvoice,
    build_zomato_invoice,
    expected_invoice,
)
from tests.fixtures.synth.specs import FEE_SPECS, SPECS
from tests.fixtures.synth.swiggy import (
    SWIGGY_SPECS,
    build_swiggy_bill,
    expected_swiggy_invoice,
)
from tests.fixtures.synth.swiggy_email import (
    SWIGGY_EMAIL_SPECS,
    build_swiggy_email,
    expected_swiggy_email,
)
from tests.fixtures.synth.zomato_summary import (
    SUMMARY_SPECS,
    build_zomato_summary,
    expected_summary,
)

from app.tools.expected import ExpectedInvoice, expected_path

__all__ = ["FIXTURE_DIR", "SPECS", "build_all", "build_expected_json"]

FIXTURE_DIR = Path(__file__).parent


def build_expected_json(spec: SynthInvoice) -> str:
    return _as_json(expected_invoice(spec))


def _as_json(expected: ExpectedInvoice) -> str:
    return expected.model_dump_json(indent=2) + "\n"


def build_all() -> None:
    for name, spec in (SPECS | FEE_SPECS).items():
        _write(name, build_zomato_invoice(spec), expected_invoice(spec))
    for name, bill in SWIGGY_SPECS.items():
        _write(name, build_swiggy_bill(bill), expected_swiggy_invoice(bill))
    for name, email in SWIGGY_EMAIL_SPECS.items():
        _write(name, build_swiggy_email(email), expected_swiggy_email(email))
    for name, summary in SUMMARY_SPECS.items():
        _write(name, build_zomato_summary(summary), expected_summary(summary))


def _write(name: str, pdf: bytes, expected: ExpectedInvoice) -> None:
    pdf_path = FIXTURE_DIR / f"{name}.pdf"
    pdf_path.write_bytes(pdf)
    # Encode explicitly so the file has LF endings on Windows too.
    expected_path(pdf_path).write_bytes(_as_json(expected).encode("utf-8"))


if __name__ == "__main__":
    build_all()
