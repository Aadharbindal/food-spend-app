"""``fsa-parse``: parse a folder of invoice PDFs into one JSON or CSV report.

    uv run fsa-parse FOLDER                               # prints a summary table
    uv run fsa-parse FOLDER --out ../samples/report.csv   # one row per item and per charge
    uv run fsa-parse FOLDER --out ../samples/report.json  # one entry per file, full invoice

A report holds real order data, so write it under ``samples/`` (gitignored); the names
``report.csv``/``report.json`` and ``*.report.csv``/``*.report.json`` are gitignored anywhere.

For concierge reports. Every PDF under FOLDER (subfolders included) goes through the same
sandbox as the app, so a bad file is reported with its error code and the run goes on. A second
copy of the same bytes is reported as a duplicate of the first. Nothing leaves the machine
(no network, no database), and the output holds no customer data because the parser keeps none.
Rupee amounts in the CSV are display strings made from integer paise.
"""

from __future__ import annotations

import csv
import hashlib
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Literal, NoReturn

import typer
from pydantic import BaseModel, ConfigDict, TypeAdapter

from app.parsers.models import ParsedInvoice
from app.parsers.money import format_paise
from app.parsers.pipeline import ErrorCode, ParseOutcome, SnapshotStatus
from app.parsers.sandbox import parse_pdf_sandboxed
from app.tools.console import console_name
from app.tools.pdf_files import find_pdfs, read_pdf, relative_name

__all__ = ["app", "main", "rupees", "safe_cell"]

ReportStatus = Literal["parsed", "needs_review", "failed", "duplicate"]
NOT_FOUND_EXIT_CODE = 2

app = typer.Typer(add_completion=False, help="Parse a folder of invoice PDFs into a report.")


class FileReport(BaseModel):
    """What happened to one PDF. ``file`` is its path in the folder, without the ``.pdf``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    file: str
    sha256: str | None  # None when the file was not read (too large, or unreadable)
    status: ReportStatus
    snapshot_status: SnapshotStatus | None  # None for a failed or duplicate file
    error_code: ErrorCode | None
    duplicate_of: str | None
    invoice: ParsedInvoice | None


# --- parsing ----------------------------------------------------------------------------------


def build_reports(pdfs: list[Path], folder: Path) -> list[FileReport]:
    """Parse each PDF once. A file whose bytes were already seen is reported as a duplicate of
    the first without being parsed again (a slow PDF would otherwise cost its timeout twice)."""
    first_with_hash: dict[str, str] = {}
    reports: list[FileReport] = []
    for pdf in pdfs:
        name = relative_name(pdf, folder)
        data = read_pdf(pdf)
        if isinstance(data, ErrorCode):  # too large or unreadable: not hashed, not parsed
            reports.append(_report(name, None, ParseOutcome.failed(data)))
            continue
        digest = hashlib.sha256(data).hexdigest()
        if digest in first_with_hash:
            reports.append(_duplicate_report(name, digest, first_with_hash[digest]))
            continue
        first_with_hash[digest] = name
        reports.append(_report(name, digest, parse_pdf_sandboxed(data)))
    return reports


def _report(file: str, digest: str | None, outcome: ParseOutcome) -> FileReport:
    return FileReport(
        file=file,
        sha256=digest,
        status=outcome.status,
        snapshot_status=outcome.snapshot_status,
        error_code=outcome.error_code,
        duplicate_of=None,
        invoice=outcome.invoice,
    )


def _duplicate_report(file: str, digest: str, original: str) -> FileReport:
    return FileReport(
        file=file,
        sha256=digest,
        status="duplicate",
        snapshot_status=None,
        error_code=None,
        duplicate_of=original,
        invoice=None,
    )


# --- formatting -------------------------------------------------------------------------------


def rupees(paise: int | None) -> str:
    """Paise as a rupee display string ("25050" -> "250.50"); empty when there is no amount."""
    return "" if paise is None else format_paise(paise)


def safe_cell(text: str | None) -> str:
    """Text for a CSV cell. A leading ``= + - @`` would make Excel run it as a formula, so such
    text gets a quote in front (invoice text is untrusted: a restaurant names its own items)."""
    if text is None:
        return ""
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


CSV_COLUMNS: tuple[str, ...] = (
    "file",
    "row_type",  # item | charge | file (a failed or duplicate file, or an invoice without rows)
    "status",
    "snapshot_status",  # stored | skipped_*; empty for a failed or duplicate file
    "error_code",
    "duplicate_of",
    "review_reasons",
    "order_id",
    "ordered_at",
    "merchant",
    "doc_kind",
    "grand_total_rupees",
    "line_no",
    "line_kind",
    "raw_name",
    "variant",
    "quantity",
    "unit_price_rupees",
    "line_total_rupees",
    "charge_kind",
    "charge_label",
    "amount_rupees",
)


def csv_rows(report: FileReport) -> Iterator[dict[str, str]]:
    """One row per item and per charge; a file with neither gets a single ``file`` row."""
    invoice = report.invoice
    common = {
        "file": safe_cell(report.file),
        "status": report.status,
        "snapshot_status": report.snapshot_status or "",
        "error_code": report.error_code or "",
        "duplicate_of": safe_cell(report.duplicate_of),
    }
    if invoice is None:
        yield {**common, "row_type": "file"}
        return
    common |= {
        "review_reasons": ";".join(invoice.review_reasons),
        "order_id": invoice.external_order_id,
        "ordered_at": invoice.ordered_at.isoformat() if invoice.ordered_at else "",
        "merchant": safe_cell(invoice.merchant.name_raw if invoice.merchant else None),
        "doc_kind": invoice.doc_kind,
        "grand_total_rupees": rupees(invoice.grand_total),
    }
    for item in invoice.items:
        yield {
            **common,
            "row_type": "item",
            "line_no": str(item.line_no),
            "line_kind": item.line_kind,
            "raw_name": safe_cell(item.raw_name),
            "variant": safe_cell(item.variant_raw),
            "quantity": f"{item.quantity:f}",
            "unit_price_rupees": rupees(item.unit_price),
            "line_total_rupees": rupees(item.line_total),
        }
    for charge in invoice.charges:
        yield {
            **common,
            "row_type": "charge",
            "charge_kind": charge.kind,
            "charge_label": safe_cell(charge.label_raw),
            "amount_rupees": rupees(charge.amount),
        }
    if not invoice.items and not invoice.charges:
        yield {**common, "row_type": "file"}


def check_out_writable(out: Path) -> None:
    """Exit 2 now if the report cannot be written, instead of crashing after the whole run.

    The file is really opened for appending (``os.access`` is unreliable on Windows), which
    leaves an existing report untouched; a file created only for the probe is removed again.
    """
    if not out.parent.is_dir():
        _cannot_write(f"{out.parent} is not a folder")
    if out.is_dir():
        _cannot_write(f"{out} is a folder")
    existed = out.exists()
    try:
        with out.open("ab"):
            pass
    except OSError:
        _cannot_write(f"{out} is not writable")
    if not existed:
        out.unlink()


def _cannot_write(reason: str) -> NoReturn:
    typer.echo(f"cannot write the report: {reason}", err=True)
    raise typer.Exit(NOT_FOUND_EXIT_CODE)


def write_report(reports: list[FileReport], out: Path) -> None:
    if out.suffix.lower() == ".json":
        payload = TypeAdapter(list[FileReport]).dump_json(reports, indent=2)
        out.write_bytes(payload + b"\n")
        return
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS, restval="")
        writer.writeheader()
        for report in reports:
            writer.writerows(csv_rows(report))


def summary_lines(reports: list[FileReport]) -> list[str]:
    """A short table (file, status, detail) and the totals; no customer data in it."""
    width = max(len(console_name(report.file)) for report in reports)
    lines = [f"{console_name(r.file):<{width}}  {r.status:<12}  {_detail(r)}" for r in reports]
    counts = {
        status: sum(report.status == status for report in reports)
        for status in ("parsed", "needs_review", "failed", "duplicate")
    }
    totals = ", ".join(f"{count} {status}" for status, count in counts.items())
    return [*lines, f"{len(reports)} files: {totals}"]


def _detail(report: FileReport) -> str:
    if report.duplicate_of is not None:
        return f"duplicate_of={console_name(report.duplicate_of)}"
    if report.error_code is not None:
        return report.error_code
    invoice = report.invoice
    if invoice is None:  # a parsed or needs_review outcome always has its invoice
        raise RuntimeError(f"report for {console_name(report.file)} has no invoice")
    reasons = f" [{', '.join(invoice.review_reasons)}]" if invoice.review_reasons else ""
    return (
        f"order {invoice.external_order_id or '?'}, {len(invoice.items)} items, "
        f"total {rupees(invoice.grand_total) or '?'}{reasons}"
    )


# --- command ----------------------------------------------------------------------------------


@app.command()
def parse_folder(
    folder: Annotated[Path, typer.Argument(help="Folder of invoice PDFs (subfolders included).")],
    out: Annotated[
        Path | None,
        typer.Option("--out", help="Write a report: .json (full invoices) or .csv (rows)."),
    ] = None,
) -> None:
    """Parse every PDF in FOLDER. Exit 0 even if some files fail.

    Exit 2 if FOLDER is missing or the --out folder cannot be written.
    """
    if out is not None and out.suffix.lower() not in (".json", ".csv"):
        raise typer.BadParameter("must end in .json or .csv", param_hint="--out")
    if not folder.is_dir():
        typer.echo(f"not a folder: {folder}", err=True)
        raise typer.Exit(NOT_FOUND_EXIT_CODE)
    if out is not None:
        check_out_writable(out)
    pdfs = find_pdfs(folder)
    if not pdfs:
        typer.echo("no PDF files found")
        return
    reports = build_reports(pdfs, folder)
    for line in summary_lines(reports):
        typer.echo(line)
    if out is not None:
        write_report(reports, out)
        typer.echo(f"report written to {out}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
