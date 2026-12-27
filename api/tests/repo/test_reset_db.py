"""Pins scripts/reset-db: a service that only needs longer to come back does not fail the gate, and
everything else that goes wrong in a reset does.

No Docker here: the script's `npx` and the script it waits with are shell functions, which bash
loads from the file in BASH_ENV.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "reset-db"
# Resolve bash explicitly: on Windows a bare "bash" can pick WSL's System32 bash instead of Git's.
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash on PATH")

FAKE_COMMANDS = """
npx() { echo "$RESET_SAYS"; return "$RESET_EXIT"; }
bash() { echo "waited with $*"; return "$READY_EXIT"; }
"""
SLOW = "Restarting containers...\nsupabase_{}_food-spend-app container is not ready: unhealthy"


def _run(tmp_path: Path, says: str, *, reset: int, ready: int = 0) -> tuple[int, bool]:
    """The script's exit code, and whether it waited for the stack."""
    assert BASH is not None
    fakes = tmp_path / "fakes.sh"
    fakes.write_text(FAKE_COMMANDS, encoding="utf-8", newline="\n")
    done = subprocess.run(  # noqa: S603 - fixed interpreter and script
        [BASH, SCRIPT.as_posix()],
        env=os.environ
        | {
            "BASH_ENV": fakes.as_posix(),
            "RESET_SAYS": says,
            "RESET_EXIT": str(reset),
            "READY_EXIT": str(ready),
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert says in done.stdout + done.stderr  # nothing the reset said is lost
    return done.returncode, "waited with scripts/start-supabase" in done.stdout


def test_the_gate_resets_with_it() -> None:
    gate = (REPO_ROOT / "scripts" / "check").read_text(encoding="utf-8")
    assert "\nbash scripts/reset-db\n" in gate
    assert "db:reset" not in gate


def test_a_reset_that_works_still_waits_for_the_stack(tmp_path: Path) -> None:
    assert _run(tmp_path, "Finished", reset=0) == (0, True)
    assert _run(tmp_path, "Finished", reset=0, ready=1) == (1, True)


@pytest.mark.parametrize("service", ["storage", "auth", "rest", "kong"])
def test_a_service_that_is_only_slow_gets_the_time(tmp_path: Path, service: str) -> None:
    assert _run(tmp_path, SLOW.format(service), reset=1) == (0, True)
    assert _run(tmp_path, SLOW.format(service), reset=1, ready=1) == (1, True)


@pytest.mark.parametrize(
    "says",
    [
        "ERROR: syntax error in 20261227100000_backup_role.sql",
        SLOW.format("db"),  # then the migrations may not have run
        SLOW.format("storage").removeprefix("Restarting containers...\n"),
    ],
)
def test_any_other_failure_is_one(tmp_path: Path, says: str) -> None:
    assert _run(tmp_path, says, reset=1) == (1, False)
