"""Pins scripts/check-coverage-floors (the per-package coverage floors in scripts/check)."""

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "check-coverage-floors"


def summary(lines: int, statements: int, branches_covered: int, branches: int) -> dict[str, object]:
    return {
        "summary": {
            "covered_lines": lines,
            "num_statements": statements,
            "covered_branches": branches_covered,
            "num_branches": branches,
        }
    }


def run(tmp_path: Path, files: dict[str, object], *floors: str) -> subprocess.CompletedProcess[str]:
    report = tmp_path / "coverage.json"
    report.write_text(json.dumps({"files": files}), encoding="utf-8")
    return subprocess.run(  # noqa: S603 - fixed interpreter and script
        [sys.executable, "-I", str(SCRIPT), str(report), *floors],
        capture_output=True,
        text=True,
        check=False,
    )


def test_passes_when_every_package_meets_its_floor(tmp_path: Path) -> None:
    files = {
        r"src\app\parsers\a.py": summary(10, 10, 19, 20),  # Windows separators
        "src/app/parsers/zomato/b.py": summary(10, 10, 20, 20),
        "src/app/api/c.py": summary(9, 10, 9, 10),
    }
    result = run(tmp_path, files, "app.parsers=95", "app.api=90")
    assert result.returncode == 0, result.stdout
    assert "app.parsers: branch 39/40 = 97.50%" in result.stdout


def test_fails_when_branch_coverage_is_below_the_floor(tmp_path: Path) -> None:
    result = run(tmp_path, {"src/app/api/c.py": summary(100, 100, 8, 10)}, "app.api=90")
    assert result.returncode == 1
    assert "FAIL app.api" in result.stdout


def test_fails_when_statement_coverage_drags_the_total_below(tmp_path: Path) -> None:
    result = run(tmp_path, {"src/app/api/c.py": summary(50, 100, 10, 10)}, "app.api=90")
    assert result.returncode == 1


def test_skips_a_package_with_no_files(tmp_path: Path) -> None:
    files = {"src/app/api/c.py": summary(1, 1, 0, 0), "src/app/dbx/d.py": summary(0, 9, 0, 9)}
    result = run(tmp_path, files, "app.api=90", "app.db=90")
    assert result.returncode == 0
    assert "SKIPPED: app.db has no files yet" in result.stdout


def test_required_package_with_no_files_fails(tmp_path: Path) -> None:
    files = {"src/app/api/c.py": summary(1, 1, 0, 0)}
    result = run(tmp_path, files, "app.api=90!", "app.parsers=95!")
    assert result.returncode == 1
    assert "FAIL app.parsers: required" in result.stdout
    assert "ok   app.api" in result.stdout


def test_rejects_bad_arguments(tmp_path: Path) -> None:
    assert run(tmp_path, {}, "app.api").returncode == 2
    assert run(tmp_path, {}).returncode == 2
