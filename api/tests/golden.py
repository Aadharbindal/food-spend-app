"""Comparing a parse result with a hand-checked golden ``*.expected.json`` file.

Shared by the synthetic-fixture tests and the real-sample tests, so both apply one rule.
The comparison form itself (``comparable``) lives in ``app.tools.expected``, where the
scorecard uses the same one.
"""

from pathlib import Path

from app.tools.expected import ExpectedInvoice, comparable, expected_path

__all__ = ["comparable", "load_expected"]


def load_expected(pdf_path: Path) -> ExpectedInvoice:
    return ExpectedInvoice.model_validate_json(expected_path(pdf_path).read_text(encoding="utf-8"))
