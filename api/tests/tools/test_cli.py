"""Tests for the ``fsa-parse`` batch report CLI, on synthetic invoices copied into tmp_path."""

import csv
import hashlib
import json
import shutil
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from tests.fixtures.synth.generate import FAKE_PII_MARKERS
from tests.golden import comparable, load_expected
from tests.parsers.test_models import make_invoice
from typer.testing import CliRunner

from app.parsers.models import ParsedInvoice
from app.parsers.pipeline import ErrorCode, ParseOutcome, SnapshotStatus
from app.tools import cli

SYNTH = Path(__file__).resolve().parents[1] / "fixtures" / "synth"
runner = CliRunner()


def copy_fixture(destination: Path, name: str, as_name: str | None = None) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / f"{as_name or name}.pdf"
    shutil.copy(SYNTH / f"{name}.pdf", target)
    return target


@pytest.fixture
def mixed_folder(tmp_path: Path) -> Path:
    """A valid invoice, its duplicate, a text file named .pdf and a truncated PDF."""
    folder = tmp_path / "invoices"
    original = copy_fixture(folder, "zomato_single_item", "a_invoice")
    copy_fixture(folder, "zomato_single_item", "b_copy_of_invoice")
    (folder / "c_notes.pdf").write_text("just some notes, not a PDF", encoding="utf-8")
    (folder / "d_truncated.pdf").write_bytes(original.read_bytes()[:300])
    (folder / "e_readme.txt").write_text("not a pdf extension: ignored", encoding="utf-8")
    return folder


def run_json(folder: Path, tmp_path: Path) -> list[dict[str, object]]:
    out = tmp_path / "report.json"
    result = runner.invoke(cli.app, [str(folder), "--out", str(out)])
    assert result.exit_code == 0, result.output
    return json.loads(out.read_text(encoding="utf-8"))


def test_mixed_folder_continues_and_reports_every_pdf(mixed_folder: Path, tmp_path: Path) -> None:
    rows = run_json(mixed_folder, tmp_path)
    assert [(r["file"], r["status"], r["error_code"]) for r in rows] == [
        ("a_invoice", "parsed", None),
        ("b_copy_of_invoice", "duplicate", None),
        ("c_notes", "failed", "not_supported_invoice"),
        ("d_truncated", "failed", "pdf_unprocessable"),
    ]
    assert rows[1]["duplicate_of"] == "a_invoice"
    assert rows[1]["invoice"] is None


def test_json_output_schema_and_invoice_matches_the_golden(
    mixed_folder: Path, tmp_path: Path
) -> None:
    first = run_json(mixed_folder, tmp_path)[0]
    assert set(first) == {
        "file",
        "sha256",
        "status",
        "snapshot_status",
        "error_code",
        "invoice",
        "duplicate_of",
    }
    digest = hashlib.sha256((mixed_folder / "a_invoice.pdf").read_bytes()).hexdigest()
    assert first["sha256"] == digest
    invoice = ParsedInvoice.model_validate(first["invoice"])
    assert comparable(invoice) == load_expected(SYNTH / "zomato_single_item.pdf")


def test_json_report_keeps_non_ascii_text_readable(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    copy_fixture(folder, "zomato_unicode_names")
    out = tmp_path / "report.json"
    assert runner.invoke(cli.app, [str(folder), "--out", str(out)]).exit_code == 0
    text = out.read_text(encoding="utf-8")
    assert any("\u0900" <= ch <= "\u097f" for ch in text)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_csv_has_item_and_charge_rows_with_rupees_from_paise(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    copy_fixture(folder, "zomato_single_item")
    out = tmp_path / "report.csv"
    assert runner.invoke(cli.app, [str(folder), "--out", str(out)]).exit_code == 0
    rows = read_csv(out)
    golden = load_expected(SYNTH / "zomato_single_item.pdf")
    items = [r for r in rows if r["row_type"] == "item"]
    charges = [r for r in rows if r["row_type"] == "charge"]
    assert len(items) == len(golden.items)
    assert len(charges) == len(golden.charges)
    assert items[0]["raw_name"] == "Masala Dosa"
    assert items[0]["unit_price_rupees"] == "240.00"  # 24000 paise
    assert items[0]["line_total_rupees"] == "240.00"
    assert {r["amount_rupees"] for r in charges} >= {"-96.00", "3.60", "12.00"}
    assert all(r["file"] == "zomato_single_item" and r["order_id"] == "8000000001" for r in rows)
    assert items[0]["doc_kind"] == "combined"
    assert items[0]["grand_total_rupees"] == cli.rupees(golden.grand_total)


def test_reports_say_why_a_snapshot_was_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The column and key come from the pipeline; a failed or duplicate file has no status.
    The wrapped-names fixture keeps its snapshot, so its outcome is stubbed as skipped."""
    real_parse = cli.parse_pdf_sandboxed
    skipped = ParseOutcome.from_invoice(make_invoice(), None, SnapshotStatus.SKIPPED_WRAPPED_NAME)
    wrapped_bytes = (SYNTH / "zomato_wrapped_names.pdf").read_bytes()
    monkeypatch.setattr(
        cli,
        "parse_pdf_sandboxed",
        lambda data: skipped if data == wrapped_bytes else real_parse(data),
    )
    folder = tmp_path / "in"
    copy_fixture(folder, "zomato_single_item", "a_ok")
    copy_fixture(folder, "zomato_wrapped_names", "b_wrapped")
    copy_fixture(folder, "zomato_single_item", "c_copy")
    json_rows = run_json(folder, tmp_path)
    assert [(r["file"], r["snapshot_status"]) for r in json_rows] == [
        ("a_ok", "stored"),
        ("b_wrapped", "skipped_wrapped_name"),
        ("c_copy", None),
    ]
    out = tmp_path / "report.csv"
    assert runner.invoke(cli.app, [str(folder), "--out", str(out)]).exit_code == 0
    csv_rows = read_csv(out)
    assert {r["file"]: r["snapshot_status"] for r in csv_rows} == {
        "a_ok": "stored",
        "b_wrapped": "skipped_wrapped_name",
        "c_copy": "",
    }
    assert cli.CSV_COLUMNS.index("snapshot_status") == cli.CSV_COLUMNS.index("status") + 1


def test_rupees_exact() -> None:
    assert cli.rupees(5) == "0.05"
    assert cli.rupees(25050) == "250.50"
    assert cli.rupees(-12345) == "-123.45"
    assert cli.rupees(None) == ""


def test_csv_marks_failed_and_duplicate_files_with_one_row_each(
    mixed_folder: Path, tmp_path: Path
) -> None:
    out = tmp_path / "report.csv"
    assert runner.invoke(cli.app, [str(mixed_folder), "--out", str(out)]).exit_code == 0
    file_rows = [r for r in read_csv(out) if r["row_type"] == "file"]
    assert [(r["file"], r["status"], r["error_code"]) for r in file_rows] == [
        ("b_copy_of_invoice", "duplicate", ""),
        ("c_notes", "failed", "not_supported_invoice"),
        ("d_truncated", "failed", "pdf_unprocessable"),
    ]
    assert file_rows[0]["duplicate_of"] == "a_invoice"


def test_csv_text_cannot_start_a_spreadsheet_formula() -> None:
    assert cli.safe_cell("=1+1") == "'=1+1"
    assert cli.safe_cell("@SUM(A1)") == "'@SUM(A1)"
    assert cli.safe_cell("+91") == "'+91"
    assert cli.safe_cell("-x") == "'-x"
    assert cli.safe_cell("Masala Dosa") == "Masala Dosa"
    assert cli.safe_cell(None) == ""


def test_summary_table_without_out(mixed_folder: Path) -> None:
    result = runner.invoke(cli.app, [str(mixed_folder)])
    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert lines[1] == f"{'b_copy_of_invoice':<17}  {'duplicate':<12}  duplicate_of=a_invoice"
    assert lines[2] == f"{'c_notes':<17}  {'failed':<12}  not_supported_invoice"
    assert lines[3] == f"{'d_truncated':<17}  {'failed':<12}  pdf_unprocessable"
    assert lines[0].startswith(f"{'a_invoice':<17}  {'parsed':<12}  order 8000000001, ")
    assert lines[4] == "4 files: 1 parsed, 0 needs_review, 2 failed, 1 duplicate"
    assert len(lines) == 5


def test_subfolders_are_searched_and_uppercase_extension_is_a_pdf(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    copy_fixture(folder / "zomato", "zomato_single_item", "INVOICE").rename(
        folder / "zomato" / "INVOICE.PDF"
    )
    result = runner.invoke(cli.app, [str(folder)])
    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert lines[0].startswith(f"{'zomato/INVOICE':<14}  {'parsed':<12}  order ")
    assert lines[1] == "1 files: 1 parsed, 0 needs_review, 0 failed, 0 duplicate"


def test_empty_folder_exits_0_with_a_note(tmp_path: Path) -> None:
    result = runner.invoke(cli.app, [str(tmp_path)])
    assert result.exit_code == 0
    assert "no PDF files" in result.output


def test_missing_folder_exit_2(tmp_path: Path) -> None:
    result = runner.invoke(cli.app, [str(tmp_path / "nope")])
    assert result.exit_code == 2


def test_a_file_instead_of_a_folder_exit_2(mixed_folder: Path) -> None:
    assert runner.invoke(cli.app, [str(mixed_folder / "c_notes.pdf")]).exit_code == 2


def test_unknown_out_extension_exit_2(mixed_folder: Path, tmp_path: Path) -> None:
    result = runner.invoke(cli.app, [str(mixed_folder), "--out", str(tmp_path / "r.xlsx")])
    assert result.exit_code == 2
    assert not (tmp_path / "r.xlsx").exists()


def test_oversized_file_is_rejected_without_being_read(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    folder.mkdir()
    with (folder / "huge.pdf").open("wb") as handle:
        handle.truncate(5 * 1024 * 1024 + 1)
    rows = run_json(folder, tmp_path)
    assert [(r["status"], r["error_code"]) for r in rows] == [("failed", "file_too_large")]


@pytest.mark.parametrize("suffix", ["json", "csv"])
def test_output_has_no_customer_pii(tmp_path: Path, suffix: str) -> None:
    folder = tmp_path / "in"
    for pdf in sorted(SYNTH.glob("*.pdf")):
        copy_fixture(folder, pdf.stem)
    out = tmp_path / f"report.{suffix}"
    result = runner.invoke(cli.app, [str(folder), "--out", str(out)])
    assert result.exit_code == 0
    text = out.read_text(encoding="utf-8") + result.output
    assert FAKE_PII_MARKERS  # the markers come from the fixture generator
    for marker in FAKE_PII_MARKERS:
        assert marker not in text


def test_an_unreadable_file_is_reported_and_the_run_continues(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "in"
    copy_fixture(folder, "zomato_single_item", "a_ok")
    copy_fixture(folder, "zomato_single_item", "locked")
    real_open = Path.open

    # Any: a stand-in for Path.open, whose overloads take and return many types.
    def open_file(path: Path, *args: Any, **kwargs: Any) -> Any:
        if path.stem == "locked":
            raise PermissionError("no access")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_file)
    rows = run_json(folder, tmp_path)
    assert [(r["file"], r["status"], r["error_code"], r["sha256"]) for r in rows][1] == (
        "locked",
        "failed",
        "pdf_unprocessable",
        None,
    )
    assert rows[0]["status"] == "parsed"


def test_console_summary_escapes_odd_file_names(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    copy_fixture(folder, "zomato_single_item", "bill \u0915\u0916")
    result = runner.invoke(cli.app, [str(folder)])
    assert result.output.splitlines()[0].startswith("bill \\u0915\\u0916  parsed")


def test_same_stem_in_two_subfolders_is_reported_by_relative_path(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    copy_fixture(folder / "zomato", "zomato_single_item", "a")
    copy_fixture(folder / "other", "zomato_single_item", "a")
    rows = run_json(folder, tmp_path)
    assert [(r["file"], r["status"], r["duplicate_of"]) for r in rows] == [
        ("other/a", "parsed", None),
        ("zomato/a", "duplicate", "other/a"),
    ]
    result = runner.invoke(cli.app, [str(folder)])
    assert "zomato/a" in result.output.splitlines()[1]
    assert "duplicate_of=other/a" in result.output


def test_unwritable_out_parent_fails_before_parsing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "in"
    copy_fixture(folder, "zomato_single_item")
    parsed: list[bytes] = []

    def spy(data: bytes) -> ParseOutcome:
        parsed.append(data)
        return ParseOutcome.failed(ErrorCode.PDF_UNPROCESSABLE)

    monkeypatch.setattr(cli, "parse_pdf_sandboxed", spy)
    missing_parent = tmp_path / "no_such_folder"
    result = runner.invoke(cli.app, [str(folder), "--out", str(missing_parent / "r.json")])
    assert result.exit_code == 2
    assert str(missing_parent) in result.output
    assert parsed == []
    assert not missing_parent.exists()


def _out_is_a_folder(tmp_path: Path) -> Path:
    out = tmp_path / "r.json"
    out.mkdir()
    return out


def _out_is_read_only(tmp_path: Path) -> Path:
    out = tmp_path / "r.json"
    out.write_text("old report", encoding="utf-8")
    out.chmod(stat.S_IREAD)
    return out


@pytest.mark.parametrize("make_out", [_out_is_a_folder, _out_is_read_only])
def test_unwritable_out_file_fails_before_parsing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, make_out: Callable[[Path], Path]
) -> None:
    folder = tmp_path / "in"
    copy_fixture(folder, "zomato_single_item")
    out = make_out(tmp_path)

    def must_not_parse(data: bytes) -> ParseOutcome:
        raise AssertionError("the parser ran before the --out check")

    monkeypatch.setattr(cli, "parse_pdf_sandboxed", must_not_parse)
    try:
        result = runner.invoke(cli.app, [str(folder), "--out", str(out)])
    finally:
        out.chmod(stat.S_IREAD | stat.S_IWRITE)
    assert result.exit_code == 2
    assert str(out) in result.output


def test_out_check_leaves_no_file_behind(tmp_path: Path) -> None:
    out = tmp_path / "r.json"
    cli.check_out_writable(out)
    assert not out.exists()


def test_a_duplicate_is_not_parsed_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The digest is checked before the parser starts, so a copy costs no second parse."""
    folder = tmp_path / "in"
    copy_fixture(folder, "zomato_single_item", "a_first")
    copy_fixture(folder, "zomato_single_item", "b_copy")
    parsed: list[bytes] = []
    real_parse = cli.parse_pdf_sandboxed

    def counting_parse(data: bytes) -> ParseOutcome:
        parsed.append(data)
        return real_parse(data)

    monkeypatch.setattr(cli, "parse_pdf_sandboxed", counting_parse)
    rows = run_json(folder, tmp_path)
    assert [row["status"] for row in rows] == ["parsed", "duplicate"]
    assert len(parsed) == 1
