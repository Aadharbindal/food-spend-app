"""Tests for the accuracy scorecard: scoring rules, the gate and the loud skip."""

import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from tests.fixtures.synth.generate import build_simple_pdf

from app.parsers.models import ChargeKind, ParsedInvoice
from app.parsers.pipeline import ErrorCode, ParseOutcome, SnapshotStatus
from app.tools import scorecard
from app.tools.expected import ExpectedInvoice
from app.tools.scorecard import FieldScore, gate, score_file, score_folder

SYNTH = Path(__file__).resolve().parents[1] / "fixtures" / "synth"
ITEM_FIELD_COUNT = 10  # fields of ParsedItem


def golden(name: str = "zomato_single_item") -> ExpectedInvoice:
    return ExpectedInvoice.model_validate_json(
        (SYNTH / f"{name}.expected.json").read_text(encoding="utf-8")
    )


def outcome_of(expected: ExpectedInvoice, **changes: object) -> ParseOutcome:
    """What a parser would output for ``expected``, with ``changes`` applied on top."""
    fields = expected.model_dump(exclude={"schema_version"}) | {
        "layout_fingerprint": "x",
        "confidence": 1.0,
        "parser_version": "test",
    }
    invoice = ParsedInvoice.model_validate(fields | changes)
    return ParseOutcome.from_invoice(invoice, None, SnapshotStatus.SKIPPED_UNPLACED_LINE)


def ten_item_golden() -> ExpectedInvoice:
    """10 items x 10 fields = 100 item fields, to test the 98% threshold exactly."""
    base = golden()
    items = [base.items[0].model_copy(update={"line_no": n}) for n in range(1, 11)]
    return base.model_copy(update={"items": items})


def with_wrong_fields(expected: ExpectedInvoice, wrong: int) -> ParseOutcome:
    """An outcome whose first ``wrong`` items each differ in one field."""
    items = [
        item.model_copy(update={"raw_name": "WRONG"}) if index < wrong else item
        for index, item in enumerate(expected.items)
    ]
    return outcome_of(expected, items=items)


def test_perfect_match_passes_the_gate() -> None:
    expected = golden()
    score = score_file("a", expected, outcome_of(expected))
    assert score.order_id_ok and score.grand_total_ok
    assert score.item_fields == FieldScore(total=ITEM_FIELD_COUNT, exact=ITEM_FIELD_COUNT)
    assert score.diffs == []
    assert gate([score])


def test_new_fingerprint_reason_is_ignored_like_in_the_golden_tests() -> None:
    expected = golden()
    outcome = outcome_of(expected, review_reasons=["new_fingerprint"])
    assert score_file("a", expected, outcome).diffs == []


def test_one_paisa_grand_total_miss_fails_the_gate() -> None:
    expected = golden()
    assert expected.grand_total is not None
    score = score_file("a", expected, outcome_of(expected, grand_total=expected.grand_total + 1))
    assert not score.grand_total_ok
    assert score.order_id_ok
    assert not gate([score])
    assert any(diff.startswith("grand_total:") for diff in score.diffs)


def test_wrong_order_id_fails_the_gate() -> None:
    expected = golden()
    score = score_file("a", expected, outcome_of(expected, external_order_id="999"))
    assert not score.order_id_ok
    assert not gate([score])


def test_item_fields_97_of_100_fail_and_98_of_100_pass() -> None:
    expected = ten_item_golden()
    three_wrong = score_file("a", expected, with_wrong_fields(expected, 3))
    two_wrong = score_file("a", expected, with_wrong_fields(expected, 2))
    assert three_wrong.item_fields == FieldScore(total=100, exact=97)
    assert two_wrong.item_fields == FieldScore(total=100, exact=98)
    assert not gate([three_wrong])
    assert gate([two_wrong])


def test_item_threshold_is_overall_not_per_file() -> None:
    expected = ten_item_golden()
    good = score_file("a", expected, with_wrong_fields(expected, 0))
    bad = score_file("b", expected, with_wrong_fields(expected, 3))
    assert bad.item_fields.exact == 97  # alone it fails ...
    assert not gate([bad])
    assert gate([good, bad])  # ... but 197 of 200 overall is 98.5%


def test_missing_and_extra_items_count_against_the_score() -> None:
    expected = ten_item_golden()
    fewer = outcome_of(expected, items=expected.items[:9])
    more = outcome_of(expected, items=[*expected.items, expected.items[0]])
    assert score_file("a", expected, fewer).item_fields == FieldScore(total=100, exact=90)
    assert score_file("a", expected, more).item_fields == FieldScore(total=110, exact=100)
    assert "items[9]: missing" in score_file("a", expected, fewer).diffs
    assert "items[10]: unexpected" in score_file("a", expected, more).diffs


def test_item_diff_shows_path_and_values_only() -> None:
    expected = golden()
    outcome = outcome_of(
        expected, items=[expected.items[0].model_copy(update={"quantity": Decimal(2)})]
    )
    diffs = score_file("a", expected, outcome).diffs
    assert diffs == ['items[0].quantity: expected "1" actual "2"']


def test_charge_precision_and_recall_per_kind() -> None:
    expected = golden()
    kinds = {charge.kind for charge in expected.charges}
    assert {ChargeKind.TAX, ChargeKind.PLATFORM} <= kinds
    tax_count = sum(charge.kind is ChargeKind.TAX for charge in expected.charges)
    wrong_platform = [
        c.model_copy(update={"amount": c.amount + 1}) if c.kind is ChargeKind.PLATFORM else c
        for c in expected.charges
    ]
    extra_tip = expected.charges[0].model_copy(update={"kind": ChargeKind.TIP, "amount": 500})
    score = score_file("a", expected, outcome_of(expected, charges=[*wrong_platform, extra_tip]))
    assert tax_count >= 1
    assert score.charge_precision[ChargeKind.TAX] == 1.0
    assert score.charge_recall[ChargeKind.TAX] == 1.0
    assert score.charge_precision[ChargeKind.PLATFORM] == 0.0
    assert score.charge_recall[ChargeKind.PLATFORM] == 0.0
    assert score.charge_precision[ChargeKind.TIP] == 0.0
    assert ChargeKind.TIP not in score.charge_recall
    assert any(diff.startswith("charges: missing kind=platform") for diff in score.diffs)
    assert any(diff.startswith("charges: unexpected kind=tip") for diff in score.diffs)


def test_failed_parse_scores_zero_and_names_the_error_code() -> None:
    expected = golden()
    failed = ParseOutcome.failed(ErrorCode.PDF_UNPROCESSABLE)
    score = score_file("a", expected, failed)
    assert not score.order_id_ok and not score.grand_total_ok
    assert score.item_fields == FieldScore(total=ITEM_FIELD_COUNT, exact=0)
    assert score.diffs == ["parse failed: error_code=pdf_unprocessable"]
    assert not gate([score])


def test_non_gated_header_fields_are_reported_as_diffs() -> None:
    expected = golden()
    score = score_file("a", expected, outcome_of(expected, review_reasons=["arithmetic_mismatch"]))
    assert gate([score])  # the gate is exactly the three rules of the spec
    assert any(diff.startswith("review_reasons:") for diff in score.diffs)


def copy_synth(destination: Path, *names: str) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for name in names:
        for suffix in (".pdf", ".expected.json"):
            shutil.copy(SYNTH / f"{name}{suffix}", destination / f"{name}{suffix}")


def test_score_folder_searches_subfolders_and_every_synthetic_fixture_passes(
    tmp_path: Path,
) -> None:
    names = sorted(p.name.removesuffix(".pdf") for p in SYNTH.glob("*.pdf"))
    copy_synth(tmp_path / "zomato", *names)
    scores = score_folder(tmp_path)
    assert [score.name for score in scores] == [f"zomato/{name}" for name in names]
    assert all(score.diffs == [] for score in scores)
    assert gate(scores)


def test_pdf_without_golden_fails_the_gate_and_says_so(tmp_path: Path) -> None:
    copy_synth(tmp_path, "zomato_single_item")
    (tmp_path / "zomato_single_item.expected.json").unlink()
    (score,) = score_folder(tmp_path)
    assert score.diffs == ["no expected.json next to the PDF"]
    assert not gate([score])


def test_unreadable_golden_fails_the_gate(tmp_path: Path) -> None:
    copy_synth(tmp_path, "zomato_single_item")
    (tmp_path / "zomato_single_item.expected.json").write_text("{}", encoding="utf-8")
    (score,) = score_folder(tmp_path)
    assert score.diffs == ["expected.json is not a valid golden file"]
    assert not gate([score])


def test_non_pdf_content_is_scored_as_a_failed_parse(tmp_path: Path) -> None:
    copy_synth(tmp_path, "zomato_single_item")
    (tmp_path / "zomato_single_item.pdf").write_bytes(build_simple_pdf(["not an invoice"]))
    (score,) = score_folder(tmp_path)
    assert score.diffs == ["parse failed: error_code=not_supported_invoice"]


def test_gate_is_false_for_a_single_failing_file_among_good_ones() -> None:
    expected = golden()
    good = score_file("a", expected, outcome_of(expected))
    bad = score_file("b", expected, outcome_of(expected, external_order_id="1"))
    assert not gate([good, bad])


# --- command line -----------------------------------------------------------------------------


def test_empty_folder_is_a_loud_skip_with_exit_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert scorecard.main(["--gate", "--folder", str(tmp_path)]) == 0
    assert capsys.readouterr().out == "SKIPPED: no real samples in samples/invoices\n"


def test_missing_folder_is_a_loud_skip_with_exit_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert scorecard.main(["--gate", "--folder", str(tmp_path / "nope")]) == 0
    assert capsys.readouterr().out == "SKIPPED: no real samples in samples/invoices\n"


def test_default_folder_is_samples_invoices_at_the_repo_root() -> None:
    assert scorecard.DEFAULT_FOLDER.parts[-2:] == ("samples", "invoices")
    assert (scorecard.DEFAULT_FOLDER.parents[1] / "CLAUDE.md").is_file()


def test_gate_flag_exits_1_when_the_gate_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy_synth(tmp_path, "zomato_single_item")
    (tmp_path / "zomato_single_item.expected.json").unlink()
    assert scorecard.main(["--folder", str(tmp_path)]) == 0  # report only
    assert scorecard.main(["--gate", "--folder", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert out.splitlines()[-1] == "GATE: FAIL"
    assert "  zomato_single_item: no expected.json next to the PDF" in out.splitlines()


def test_report_table_and_green_gate(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    copy_synth(tmp_path, "zomato_single_item", "zomato_merchant_only")
    assert scorecard.main(["--gate", "--folder", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[1].startswith("zomato_merchant_only  ok")
    assert lines[2].startswith("zomato_single_item    ok")
    assert lines[-2].startswith("item fields: ")
    assert lines[-1] == "GATE: PASS"


def test_a_golden_that_cannot_be_read_fails_only_that_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    copy_synth(tmp_path, "zomato_single_item")

    def locked(_path: Path, *_args: object, **_kwargs: object) -> str:
        raise PermissionError("no access")

    monkeypatch.setattr(Path, "read_text", locked)
    (score,) = score_folder(tmp_path)
    assert score.diffs == ["expected.json could not be read"]


def test_an_oversized_pdf_is_a_failed_parse_without_being_loaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    copy_synth(tmp_path, "zomato_single_item")
    monkeypatch.setattr(scorecard, "read_pdf", lambda _path: ErrorCode.FILE_TOO_LARGE)
    (score,) = score_folder(tmp_path)
    assert score.diffs == ["parse failed: error_code=file_too_large"]


def test_orphan_golden_fails_the_gate(tmp_path: Path) -> None:
    copy_synth(tmp_path, "zomato_single_item")
    shutil.copy(SYNTH / "zomato_single_item.expected.json", tmp_path / "lonely.expected.json")
    scores = score_folder(tmp_path)
    assert [score.name for score in scores] == ["zomato_single_item", "lonely"]
    assert scores[1].diffs == ["no PDF next to the expected.json"]
    assert not gate(scores)


def test_a_folder_of_only_goldens_is_not_skipped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sub_folder = tmp_path / "zomato"
    sub_folder.mkdir()
    shutil.copy(SYNTH / "zomato_single_item.expected.json", sub_folder / "lonely.expected.json")
    assert scorecard.main(["--gate", "--folder", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "SKIPPED" not in out
    assert "  zomato/lonely: no PDF next to the expected.json" in out.splitlines()
    assert out.splitlines()[-1] == "GATE: FAIL"


def test_same_stem_in_two_subfolders_is_scored_by_relative_path(tmp_path: Path) -> None:
    copy_synth(tmp_path / "zomato", "zomato_single_item")
    copy_synth(tmp_path / "other", "zomato_single_item")
    assert [score.name for score in score_folder(tmp_path)] == [
        "other/zomato_single_item",
        "zomato/zomato_single_item",
    ]


def test_scorecard_prints_odd_names_escaped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy_synth(tmp_path, "zomato_single_item")
    for suffix in (".pdf", ".expected.json"):
        (tmp_path / f"zomato_single_item{suffix}").rename(tmp_path / f"bill \u0915{suffix}")
    (tmp_path / "bill \u0915.expected.json").unlink()
    assert scorecard.main(["--folder", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert out.isascii()
    assert "bill \\u0915" in out
    assert "  bill \\u0915: no expected.json next to the PDF" in out.splitlines()
