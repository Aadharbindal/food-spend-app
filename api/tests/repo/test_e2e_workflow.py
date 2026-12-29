"""Pins how the end-to-end flows run on GitHub (.github/workflows/e2e.yml), and that GitHub's
runners keep the local stack's ports free for it."""

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
KEEP_PORTS = REPO_ROOT / "scripts" / "keep-ports-free"
E2E = (WORKFLOWS / "e2e.yml").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("workflow", "start"),
    [("ci.yml", "bash scripts/start-supabase"), ("e2e.yml", "supabase start")],
)
def test_the_ports_are_kept_before_the_stack_starts(workflow: str, start: str) -> None:
    text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    assert text.index("bash scripts/keep-ports-free") < text.index(f" {start}")


def test_the_kept_ports_are_the_ones_the_stack_uses() -> None:
    config = (REPO_ROOT / "supabase" / "config.jsonc").read_text(encoding="utf-8")
    used = {int(port) for port in re.findall(r'^\s*"\w*port": (54\d{3}),?$', config, re.MULTILINE)}
    match = re.search(r"ports=(\d+)-(\d+)", KEEP_PORTS.read_text(encoding="utf-8"))
    assert match
    assert used
    assert used <= set(range(int(match[1]), int(match[2]) + 1))


def test_somebody_who_starts_it_picks_from_a_list_what_the_emulator_draws_with() -> None:
    """The value ends up on a shell command line, so it is never free text."""
    for name in ("gpu", "cores"):
        choice = rf"^      {name}:\n(?:        .*\n)*?        type: choice\n"
        assert re.search(choice, E2E, re.MULTILINE)


def test_a_failed_run_keeps_what_the_machine_says_about_the_emulator() -> None:
    assert "dmesg" in E2E
    assert "e2e-results/machine.txt" in E2E
