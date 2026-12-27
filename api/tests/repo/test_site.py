"""Pins the public page (`scripts/build-site`, `site/`, pages.yml): it carries the notice the app
bundles, a draft is refused, and only a manual start from main publishes it."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "build-site"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "pages.yml"
BASH = shutil.which("bash")
needs_bash = pytest.mark.skipif(BASH is None, reason="needs bash on PATH")

FINAL = "# Privacy notice\n\nVersion: v1\n\nWe keep {{ this }} as it is.\n"


def _build(tmp_path: Path, notice: str) -> tuple[subprocess.CompletedProcess[str], Path]:
    assert BASH is not None
    source = tmp_path / "notice.md"
    source.write_text(notice, encoding="utf-8", newline="\n")
    target = tmp_path / "pages"
    done = subprocess.run(  # noqa: S603 - our own script
        [BASH, SCRIPT.as_posix(), target.as_posix()],
        env={**os.environ, "NOTICE": source.as_posix()},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    return done, target


@needs_bash
def test_the_page_holds_the_notice_word_for_word(tmp_path: Path) -> None:
    done, target = _build(tmp_path, FINAL)
    assert done.returncode == 0, done.stderr
    page = (target / "privacy.md").read_text(encoding="utf-8")
    head, _, rest = page.partition("{% raw %}\n")
    assert "permalink: /privacy/" in head
    assert rest.partition("\n{% endraw %}")[0] == FINAL
    for name in ("index.md", "delete-account.md", "style.css", "_config.yml"):
        assert (target / name).is_file()


@needs_bash
@pytest.mark.parametrize(
    "unfinished",
    [
        "Contact: [PLACEHOLDER: the owner's address]",
        "**Owner checks before publishing** (remove this list)",
        "This is a **draft**. It describes",
        "Version: v1-draft",
        "# Privacy notice (draft)",
        "grievance@example.invalid",
    ],
)
def test_a_notice_that_is_not_final_is_refused(tmp_path: Path, unfinished: str) -> None:
    done, target = _build(tmp_path, f"{FINAL}\n{unfinished}\n")
    assert done.returncode == 1
    assert "not final" in done.stderr
    assert not target.exists()


def test_only_a_manual_start_from_main_publishes() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    match = re.search(r"^on:\n((?:  .*\n)+)", text, re.MULTILINE)
    assert match
    assert match.group(1) == "  workflow_dispatch:\n"
    assert "if: github.ref == 'refs/heads/main'" in text
    assert "bash scripts/build-site pages" in text


def test_the_page_loads_nothing_from_elsewhere() -> None:
    files = [path for path in (REPO_ROOT / "site").rglob("*") if path.is_file()]
    assert files
    for path in files:
        assert not re.search(r"(https?:)?//[\w-]+\.", path.read_text(encoding="utf-8")), path.name
