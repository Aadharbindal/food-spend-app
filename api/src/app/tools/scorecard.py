"""Accuracy scorecard: how well the parser reproduces the hand-checked goldens.

    uv run python -m app.tools.scorecard --gate            # scores samples/invoices
    uv run python -m app.tools.scorecard --folder some/dir

Every PDF under the folder (subfolders included) is parsed in the sandbox and compared with
the ``<name>.expected.json`` next to it, using the same comparison form as the golden tests.
With ``--gate`` the exit code is 1 unless order IDs and grand totals are 100% exact and at
least 98% of item-line fields are exact (the release gate of the parser spec).

The real samples are user data, so the report shows field paths, values and relative file
names only: no PDF text, and no customer data (the parser output has none). Without any PDF
or golden (as on CI) it prints a loud ``SKIPPED`` line and exits 0: a visible skip, never a
silent pass.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ValidationError
from pydantic_core import to_jsonable_python

from app.parsers.models import ChargeKind, ParsedCharge, ParsedItem
from app.parsers.pipeline import ErrorCode, ParseOutcome
from app.parsers.sandbox import parse_pdf_sandboxed
from app.tools.console import console_name
from app.tools.expected import GOLDEN_SUFFIX, ExpectedInvoice, comparable, expected_path
from app.tools.pdf_files import find_pdfs, read_pdf, relative_name

__all__ = [
    "DEFAULT_FOLDER",
    "FieldScore",
    "FileScore",
    "gate",
    "main",
    "score_file",
    "score_folder",
]

DEFAULT_FOLDER = Path(__file__).resolve().parents[4] / "samples" / "invoices"
SKIP_MESSAGE = "SKIPPED: no real samples in samples/invoices"

# The release gate: item fields must be at least this share exact (98%, as integers).
ITEM_EXACT_PERCENT = 98

_ITEM_FIELDS = tuple(ParsedItem.model_fields)
# Header fields reported as diffs only. The gate itself is order ID, grand total and items.
_REPORTED_HEADER_FIELDS = (
    "doc_kind",
    "ordered_at",
    "ordered_at_precision",
    "merchant",
    "currency",
    "review_reasons",
)


@dataclass(frozen=True)
class FieldScore:
    total: int
    exact: int


@dataclass(frozen=True)
class FileScore:
    """How one file scored. ``diffs`` hold field paths and values only, never PDF text."""

    name: str
    order_id_ok: bool
    grand_total_ok: bool
    item_fields: FieldScore
    charge_precision: dict[ChargeKind, float]  # of the charges parsed as kind K, share correct
    charge_recall: dict[ChargeKind, float]  # of the expected charges of kind K, share found
    diffs: list[str]


def score_file(name: str, expected: ExpectedInvoice, actual: ParseOutcome) -> FileScore:
    """Compare one parse outcome with its golden. ``name`` is the path relative to the folder."""
    if actual.invoice is None:
        return _failed_parse_score(name, expected, f"parse failed: error_code={actual.error_code}")
    parsed = comparable(actual.invoice)
    item_score, item_diffs = _score_items(expected.items, parsed.items)
    precision, recall, charge_diffs = _score_charges(expected.charges, parsed.charges)
    diffs = [
        *_value_diffs(expected, parsed, ("external_order_id", "grand_total")),
        *item_diffs,
        *charge_diffs,
        *_value_diffs(expected, parsed, _REPORTED_HEADER_FIELDS),
    ]
    return FileScore(
        name=name,
        order_id_ok=parsed.external_order_id == expected.external_order_id,
        grand_total_ok=parsed.grand_total == expected.grand_total,
        item_fields=item_score,
        charge_precision=precision,
        charge_recall=recall,
        diffs=diffs,
    )


def score_folder(folder: Path) -> list[FileScore]:
    """Score every PDF under ``folder``. A PDF that cannot be scored, and a golden with no PDF
    beside it, fail the gate loudly."""
    pdfs = find_pdfs(folder)
    scores = [_score_pdf(pdf, folder) for pdf in pdfs]
    scores += [_orphan_golden(golden, folder) for golden in _orphan_goldens(pdfs, folder)]
    return scores


def gate(scores: Sequence[FileScore]) -> bool:
    """True iff order IDs and grand totals are all exact and item fields are >= 98% exact."""
    item_total = sum(score.item_fields.total for score in scores)
    item_exact = sum(score.item_fields.exact for score in scores)
    return (
        all(score.order_id_ok and score.grand_total_ok for score in scores)
        and item_exact * 100 >= item_total * ITEM_EXACT_PERCENT
    )


# --- scoring ----------------------------------------------------------------------------------


def _orphan_goldens(pdfs: Sequence[Path], folder: Path) -> list[Path]:
    """The ``*.expected.json`` files under ``folder`` that no PDF claims, sorted."""
    claimed = {expected_path(pdf) for pdf in pdfs}
    return sorted(
        golden
        for golden in folder.rglob(f"*{GOLDEN_SUFFIX}")
        if golden.is_file() and golden not in claimed
    )


def _orphan_golden(golden: Path, folder: Path) -> FileScore:
    # Named after the PDF it is missing, exactly as that PDF would be named in the report.
    missing_pdf = golden.with_name(golden.name.removesuffix(GOLDEN_SUFFIX) + ".pdf")
    name = relative_name(missing_pdf, folder)
    return _unscorable(name, "no PDF next to the expected.json")


def _score_pdf(pdf: Path, folder: Path) -> FileScore:
    name = relative_name(pdf, folder)
    golden_file = expected_path(pdf)
    if not golden_file.is_file():
        return _unscorable(name, "no expected.json next to the PDF")
    try:
        expected = ExpectedInvoice.model_validate_json(golden_file.read_text(encoding="utf-8"))
    except OSError:
        return _unscorable(name, "expected.json could not be read")
    except (ValidationError, UnicodeDecodeError):
        return _unscorable(name, "expected.json is not a valid golden file")
    data = read_pdf(pdf)
    outcome = (
        ParseOutcome.failed(data) if isinstance(data, ErrorCode) else parse_pdf_sandboxed(data)
    )
    return score_file(name, expected, outcome)


def _unscorable(name: str, reason: str) -> FileScore:
    return FileScore(name, False, False, FieldScore(0, 0), {}, {}, [reason])


def _failed_parse_score(name: str, expected: ExpectedInvoice, reason: str) -> FileScore:
    """Nothing was parsed: every expected item field and charge counts as missed."""
    missed_kinds = {charge.kind: 0.0 for charge in expected.charges}
    return FileScore(
        name=name,
        order_id_ok=False,
        grand_total_ok=False,
        item_fields=FieldScore(total=len(expected.items) * len(_ITEM_FIELDS), exact=0),
        charge_precision={},
        charge_recall=missed_kinds,
        diffs=[reason],
    )


def _show(value: object) -> str:
    """A value as JSON text. Escaping non-ASCII keeps terminal control characters out too."""
    return json.dumps(to_jsonable_python(value), ensure_ascii=True)


def _value_diffs(
    expected: BaseModel, actual: BaseModel, fields: Sequence[str], path: str = ""
) -> list[str]:
    return [
        f"{path}{field}: expected {_show(getattr(expected, field))}"
        f" actual {_show(getattr(actual, field))}"
        for field in fields
        if getattr(expected, field) != getattr(actual, field)
    ]


def _score_items(
    expected: list[ParsedItem], actual: list[ParsedItem]
) -> tuple[FieldScore, list[str]]:
    """Items are paired by position. A missing or extra item misses all of its fields."""
    diffs: list[str] = []
    exact = 0
    for index in range(max(len(expected), len(actual))):
        if index >= len(actual):
            diffs.append(f"items[{index}]: missing")
        elif index >= len(expected):
            diffs.append(f"items[{index}]: unexpected")
        else:
            item_diffs = _value_diffs(
                expected[index], actual[index], _ITEM_FIELDS, f"items[{index}]."
            )
            diffs.extend(item_diffs)
            exact += len(_ITEM_FIELDS) - len(item_diffs)
    return FieldScore(total=max(len(expected), len(actual)) * len(_ITEM_FIELDS), exact=exact), diffs


def _score_charges(
    expected: list[ParsedCharge], actual: list[ParsedCharge]
) -> tuple[dict[ChargeKind, float], dict[ChargeKind, float], list[str]]:
    """Charges match as a multiset: one correct parsed charge pays off one expected charge.

    Precision is reported for each kind that was parsed, recall for each kind that was expected.
    """
    unmatched = list(actual)
    missing: list[ParsedCharge] = []
    for charge in expected:
        if charge in unmatched:
            unmatched.remove(charge)
        else:
            missing.append(charge)
    expected_count = Counter(charge.kind for charge in expected)
    actual_count = Counter(charge.kind for charge in actual)
    missing_count = Counter(charge.kind for charge in missing)
    unexpected_count = Counter(charge.kind for charge in unmatched)
    precision = {
        kind: (count - unexpected_count[kind]) / count for kind, count in actual_count.items()
    }
    recall = {kind: (count - missing_count[kind]) / count for kind, count in expected_count.items()}
    diffs = [_charge_diff("missing", charge) for charge in missing]
    diffs += [_charge_diff("unexpected", charge) for charge in unmatched]
    return precision, recall, diffs


def _charge_diff(problem: str, charge: ParsedCharge) -> str:
    return (
        f"charges: {problem} kind={charge.kind} label={_show(charge.label_raw)}"
        f" amount={charge.amount}"
    )


# --- report -----------------------------------------------------------------------------------


def _percent(part: int, whole: int) -> str:
    return "n/a" if whole == 0 else f"{100 * part / whole:.1f}%"


def _worst(ratios: dict[ChargeKind, float]) -> str:
    return f"{100 * min(ratios.values()):.0f}%" if ratios else "-"


def format_report(scores: Sequence[FileScore]) -> str:
    """The per-file table, the diffs and the overall verdict."""
    width = max([len("file"), *(len(console_name(score.name)) for score in scores)])
    lines = [
        f"{'file':<{width}}  order_id  grand_total  item_fields  charge_prec  charge_recall",
    ]
    for score in scores:
        item = score.item_fields
        lines.append(
            f"{console_name(score.name):<{width}}  {'ok' if score.order_id_ok else 'FAIL':<8}  "
            f"{'ok' if score.grand_total_ok else 'FAIL':<11}  "
            f"{f'{item.exact}/{item.total}':<11}  {_worst(score.charge_precision):<11}  "
            f"{_worst(score.charge_recall)}"
        )
    lines += [f"  {console_name(score.name)}: {diff}" for score in scores for diff in score.diffs]
    total = sum(score.item_fields.total for score in scores)
    exact = sum(score.item_fields.exact for score in scores)
    lines.append(f"item fields: {exact}/{total} ({_percent(exact, total)})")
    lines.append(f"GATE: {'PASS' if gate(scores) else 'FAIL'}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score the parser against golden files.")
    parser.add_argument("--folder", type=Path, default=DEFAULT_FOLDER)
    parser.add_argument("--gate", action="store_true", help="exit 1 if the accuracy gate fails")
    args = parser.parse_args(argv)
    folder: Path = args.folder
    scores = score_folder(folder) if folder.is_dir() else []
    if not scores:
        print(SKIP_MESSAGE)
        return 0
    print(format_report(scores))
    return 1 if args.gate and not gate(scores) else 0


if __name__ == "__main__":
    raise SystemExit(main())
