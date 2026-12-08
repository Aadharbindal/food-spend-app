"""Tests for the golden-set helper: it must write schema_version 1 and never overwrite."""

import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from tests.fixtures.synth.generate import build_simple_pdf

from app.parsers.models import (
    DocKind,
    LineKind,
    ParsedInvoice,
    ParsedItem,
    Platform,
    ReviewReason,
)
from app.parsers.pipeline import ErrorCode, ParseOutcome, SnapshotStatus
from app.parsers.timeutil import IST, Precision
from app.tools import label_helper
from app.tools.expected import ExpectedInvoice, expected_path


def make_invoice() -> ParsedInvoice:
    item = ParsedItem(
        line_no=1,
        line_kind=LineKind.ITEM,
        parent_line_no=None,
        raw_name="Dum Biryani",
        variant_raw=None,
        is_veg=None,
        quantity=Decimal(1),
        quantity_unit=None,
        unit_price=25000,
        line_total=25000,
    )
    return ParsedInvoice(
        platform=Platform.ZOMATO,
        doc_kind=DocKind.MERCHANT_TAX_INVOICE,
        external_order_id="1234567890",
        ordered_at=datetime(2026, 12, 5, 21, 41, tzinfo=IST),
        ordered_at_precision=Precision.MINUTE,
        merchant=None,
        items=[item],
        charges=[],
        grand_total=25000,
        layout_fingerprint="f" * 64,
        confidence=1.0,
        review_reasons=[],
        parser_version="test",
    )


@pytest.fixture
def pdf_path(tmp_path: Path) -> Path:
    path = tmp_path / "order.pdf"
    path.write_bytes(build_simple_pdf(["Synthetic invoice"]))
    return path


def stub_parse(monkeypatch: pytest.MonkeyPatch, outcome: ParseOutcome) -> None:
    monkeypatch.setattr(label_helper, "parse_pdf_sandboxed", lambda _pdf_bytes: outcome)


def test_prefill_writes_schema_version(pdf_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stub_parse(
        monkeypatch,
        ParseOutcome.from_invoice(make_invoice(), None, SnapshotStatus.SKIPPED_UNPLACED_LINE),
    )
    written = label_helper.prefill(pdf_path)
    assert written == expected_path(pdf_path)
    data = json.loads(written.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    assert data["external_order_id"] == "1234567890"
    for dropped in ("confidence", "layout_fingerprint", "parser_version"):
        assert dropped not in data
    assert ExpectedInvoice.model_validate(data).grand_total == 25000


def test_prefill_never_overwrites(pdf_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    existing = expected_path(pdf_path)
    existing.write_bytes(b'{"hand": "checked"}\n')
    stub_parse(
        monkeypatch,
        ParseOutcome.from_invoice(make_invoice(), None, SnapshotStatus.SKIPPED_UNPLACED_LINE),
    )
    with pytest.raises(FileExistsError):
        label_helper.prefill(pdf_path)
    assert existing.read_bytes() == b'{"hand": "checked"}\n'


def test_prefill_refuses_unparsed_pdf(pdf_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stub_parse(monkeypatch, ParseOutcome.failed(ErrorCode.NOT_SUPPORTED_INVOICE))
    with pytest.raises(label_helper.PrefillError, match="not_supported_invoice"):
        label_helper.prefill(pdf_path)
    assert not expected_path(pdf_path).exists()


def test_main_prefills_folder_and_skips_existing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("a", "b"):
        (tmp_path / f"{name}.pdf").write_bytes(build_simple_pdf([name]))
    (tmp_path / "a.expected.json").write_text("{}", encoding="utf-8")
    stub_parse(
        monkeypatch,
        ParseOutcome.from_invoice(make_invoice(), None, SnapshotStatus.SKIPPED_UNPLACED_LINE),
    )
    assert label_helper.main([str(tmp_path)]) == 0
    assert (tmp_path / "b.expected.json").exists()
    assert (tmp_path / "a.expected.json").read_text(encoding="utf-8") == "{}"
    assert "written 1, skipped 1, failed 0" in capsys.readouterr().out


def test_main_reports_failures_with_nonzero_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "a.pdf").write_bytes(build_simple_pdf(["a"]))
    stub_parse(monkeypatch, ParseOutcome.failed(ErrorCode.PDF_UNPROCESSABLE))
    assert label_helper.main([str(tmp_path)]) == 1
    assert "written 0, skipped 0, failed 1" in capsys.readouterr().out


def test_main_rejects_missing_folder(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert label_helper.main([str(tmp_path / "nope")]) == 2
    assert "not a folder" in capsys.readouterr().err


def test_main_finds_pdfs_in_platform_subfolders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Samples live in ``samples/invoices/<platform>/``, so the search is recursive."""
    subfolder = tmp_path / "zomato"
    subfolder.mkdir()
    (subfolder / "a.pdf").write_bytes(build_simple_pdf(["a"]))
    stub_parse(
        monkeypatch,
        ParseOutcome.from_invoice(make_invoice(), None, SnapshotStatus.SKIPPED_UNPLACED_LINE),
    )
    assert label_helper.main([str(tmp_path)]) == 0
    assert (subfolder / "a.expected.json").exists()
    assert "written 1, skipped 0, failed 0" in capsys.readouterr().out


def test_prefill_leaves_new_fingerprint_out_of_the_golden(
    pdf_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whether a layout is new depends on the parser, not the document, and the comparison
    ignores it, so a pre-filled golden must not hold it either."""
    flagged = make_invoice().model_copy(update={"review_reasons": [ReviewReason.NEW_FINGERPRINT]})
    stub_parse(
        monkeypatch, ParseOutcome.from_invoice(flagged, None, SnapshotStatus.SKIPPED_UNPLACED_LINE)
    )
    data = json.loads(label_helper.prefill(pdf_path).read_text(encoding="utf-8"))
    assert data["review_reasons"] == []


def test_prefill_refuses_a_file_it_cannot_read(
    pdf_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(label_helper, "read_pdf", lambda _path: ErrorCode.FILE_TOO_LARGE)
    with pytest.raises(label_helper.PrefillError, match="file_too_large"):
        label_helper.prefill(pdf_path)
    assert not expected_path(pdf_path).exists()
