"""Regenerate the committed synthetic fixtures: ``uv run python -m tests.fixtures.synth.build_all``.

Writes ``<name>.pdf`` and ``<name>.expected.json`` next to this file. The golden JSON is
derived from each ``SynthInvoice``, never from parser output.
"""

from pathlib import Path

from tests.fixtures.synth.generate import (
    SynthInvoice,
    build_zomato_merchant_invoice,
    expected_invoice,
)
from tests.fixtures.synth.specs import SPECS

from app.tools.expected import expected_path

__all__ = ["FIXTURE_DIR", "SPECS", "build_all", "build_expected_json", "build_pdf"]

FIXTURE_DIR = Path(__file__).parent


def build_pdf(spec: SynthInvoice) -> bytes:
    return build_zomato_merchant_invoice(spec)


def build_expected_json(spec: SynthInvoice) -> str:
    return expected_invoice(spec).model_dump_json(indent=2) + "\n"


def build_all() -> None:
    for name, spec in SPECS.items():
        pdf_path = FIXTURE_DIR / f"{name}.pdf"
        pdf_path.write_bytes(build_pdf(spec))
        # Encode explicitly so the file has LF endings on Windows too.
        expected_path(pdf_path).write_bytes(build_expected_json(spec).encode("utf-8"))


if __name__ == "__main__":
    build_all()
