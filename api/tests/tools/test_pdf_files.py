"""Tests for the shared PDF reader: bounded, and it never raises."""

from pathlib import Path

from app.parsers.pipeline import ErrorCode
from app.tools.pdf_files import read_pdf


def test_reads_a_file_of_exactly_the_limit(tmp_path: Path) -> None:
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-" + b"x" * 5)
    assert read_pdf(pdf, max_bytes=10) == b"%PDF-xxxxx"


def test_a_file_over_the_limit_is_too_large(tmp_path: Path) -> None:
    pdf = tmp_path / "big.pdf"
    pdf.write_bytes(b"x" * 11)
    assert read_pdf(pdf, max_bytes=10) is ErrorCode.FILE_TOO_LARGE


def test_an_unreadable_path_is_unprocessable(tmp_path: Path) -> None:
    assert read_pdf(tmp_path / "missing.pdf") is ErrorCode.PDF_UNPROCESSABLE
    assert read_pdf(tmp_path) is ErrorCode.PDF_UNPROCESSABLE  # a folder, not a file
