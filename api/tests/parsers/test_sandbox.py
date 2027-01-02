"""Tests for the sandboxed PDF parse: pre-spawn checks, child limits and the child env.

Most tests spawn the real worker process, because the limits only mean something there.
"""

import io
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from tests.fixtures.hostile import build
from tests.fixtures.synth.generate import build_simple_pdf

from app.parsers import sandbox
from app.parsers.models import FileKind
from app.parsers.pipeline import ErrorCode, ParseOutcome
from app.parsers.sandbox import (
    DEFAULT_LIMITS,
    SandboxLimits,
    build_child_env,
    parse_pdf_sandboxed,
)

SECRET_NAMES = ("INVOICE_MASTER_KEYS", "SUPABASE_SERVICE_ROLE_KEY", "DATABASE_URL", "AWS_SECRET")


def fail_if_spawned(*args: object, **kwargs: object) -> None:
    raise AssertionError("the worker must not be spawned")


class StdinThatHungUp(io.BytesIO):
    def write(self, data: Any) -> int:
        raise BrokenPipeError


def install_fake_worker(
    monkeypatch: pytest.MonkeyPatch,
    returncode: int = 0,
    stdout: bytes = b"",
    stdin_broken: bool = False,
) -> Any:
    """Replace ``subprocess.Popen`` with a fake; its ``calls`` records each spawn's kwargs.

    The process-tree kill is stubbed too: a fake process has no real pid, and ``killpg``
    on a made-up pid could hit a real process group.
    """

    class FakeProcess:
        calls: list[dict[str, Any]] = []

        def __init__(self, command: list[str], **kwargs: Any) -> None:
            self.calls.append(kwargs)
            self.stdin = StdinThatHungUp() if stdin_broken else io.BytesIO()
            self.stdout = io.BytesIO(stdout)

        def __enter__(self) -> "FakeProcess":
            return self

        def __exit__(self, *exc: object) -> None:
            pass

        def wait(self) -> int:
            return returncode

        def kill(self) -> None:
            pass

    monkeypatch.setattr(subprocess, "Popen", FakeProcess)
    monkeypatch.setattr(sandbox, "_kill_process_tree", lambda process: None)
    return FakeProcess


def error_code_of(pdf_bytes: bytes, limits: SandboxLimits = DEFAULT_LIMITS) -> ErrorCode | None:
    return parse_pdf_sandboxed(pdf_bytes, limits).error_code


# --- checks before the worker is spawned -------------------------------------------------


def test_rejects_oversized_before_spawn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "Popen", fail_if_spawned)
    assert error_code_of(build.oversized(5 * 1024 * 1024 + 1)) == ErrorCode.FILE_TOO_LARGE


def test_accepts_file_of_exactly_max_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    worker = install_fake_worker(
        monkeypatch,
        stdout=ParseOutcome.failed(ErrorCode.NOT_SUPPORTED_INVOICE).model_dump_json().encode(),
    )
    assert error_code_of(build.oversized(5 * 1024 * 1024)) == ErrorCode.NOT_SUPPORTED_INVOICE
    assert len(worker.calls) == 1


def test_rejects_non_pdf_before_spawn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "Popen", fail_if_spawned)
    assert error_code_of(build.not_a_pdf()) == ErrorCode.NOT_SUPPORTED_INVOICE


# --- the real worker -----------------------------------------------------------------------


def test_encrypted_pdf() -> None:
    assert error_code_of(build.encrypted_pdf()) == ErrorCode.PASSWORD_PROTECTED_PDF


def test_image_only_pdf() -> None:
    assert error_code_of(build.image_only_pdf()) == ErrorCode.IMAGE_PDF_UNSUPPORTED


def test_eleven_pages() -> None:
    assert error_code_of(build.pages(11)) == ErrorCode.TOO_MANY_PAGES


def test_ten_pages_pass_the_page_limit() -> None:
    assert error_code_of(build.pages(10)) == ErrorCode.NOT_SUPPORTED_INVOICE


def test_unknown_text_pdf() -> None:
    outcome = parse_pdf_sandboxed(build_simple_pdf(["Hello, this is not an invoice"]))
    assert outcome == ParseOutcome.failed(ErrorCode.NOT_SUPPORTED_INVOICE)


def test_malformed_pdf_is_unprocessable() -> None:
    assert error_code_of(b"%PDF-1.7\nthis is not a real pdf") == ErrorCode.PDF_UNPROCESSABLE


# Hard ceiling for the test itself, independent of the sandbox under test.
@pytest.mark.timeout(DEFAULT_LIMITS.timeout_s + 30)
def test_flate_bomb_is_contained() -> None:
    """~1 MB on disk, ~1 GiB decompressed: the memory cap must stop it, not the clock."""
    bomb = build.flate_bomb()
    started = time.monotonic()
    code = error_code_of(bomb)
    elapsed = time.monotonic() - started
    assert code == ErrorCode.PDF_UNPROCESSABLE
    assert elapsed < DEFAULT_LIMITS.timeout_s, f"bomb took {elapsed:.1f}s: memory cap not hit"


# A worker gone rogue: it applies the real limits, tries to leave a sleeping grandchild
# holding the stdout pipe (blocked on Windows by the Job Object), then hangs itself.
# It writes the grandchild's PID to the file named by argv[1] so the test can check it died.
ROGUE_WORKER = """
import subprocess, sys, time
from app.parsers.worker import limit_memory
limit_memory(512 * 1024 * 1024)
try:
    grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    with open(sys.argv[1], "w") as pid_file:
        pid_file.write(str(grandchild.pid))
except OSError:
    pass
time.sleep(120)
"""


def pid_is_gone(pid: int) -> bool:
    """True once the process no longer exists or is only a zombie.

    A killed grandchild is reparented to init and stays a zombie (still visible to
    `os.kill(pid, 0)`) until init reaps it, which may take a moment.
    """
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:  # no /proc (macOS) or the process vanished between the two checks
        return False
    # The state letter follows the last ")" because the command name may contain anything.
    return stat.rpartition(")")[2].split()[0] == "Z"


def wait_until_gone(pid: int, deadline_s: float = 5.0) -> bool:
    """Poll `pid_is_gone` until it holds or the deadline passes."""
    deadline = time.monotonic() + deadline_s
    while not pid_is_gone(pid):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


@pytest.mark.timeout(60)
def test_grandchild_does_not_stretch_wall_time(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pid_file = tmp_path / "grandchild.pid"
    monkeypatch.setattr(
        sandbox,
        "_worker_command",
        lambda limits, kind: [sys.executable, "-c", ROGUE_WORKER, str(pid_file)],
    )
    limits = SandboxLimits(timeout_s=3)
    started = time.monotonic()
    assert error_code_of(build.pages(1), limits) == ErrorCode.PDF_UNPROCESSABLE
    elapsed = time.monotonic() - started
    assert elapsed < limits.timeout_s + 5, f"took {elapsed:.1f}s: something outlived the kill"
    if sys.platform != "win32":  # on Windows the Job Object forbids the grandchild outright
        assert pid_file.exists(), "the rogue worker never started its grandchild"
        assert wait_until_gone(int(pid_file.read_text())), "the grandchild outlived the kill"


@pytest.mark.skipif(sys.platform == "win32", reason="process groups are POSIX-only")
@pytest.mark.parametrize("group_gone", [False, True])
def test_posix_kill_targets_the_whole_process_group(
    monkeypatch: pytest.MonkeyPatch, group_gone: bool
) -> None:
    import signal

    calls: list[tuple[int, int]] = []

    def fake_killpg(pgid: int, sig: int) -> None:
        calls.append((pgid, sig))
        if group_gone:
            raise ProcessLookupError

    class Process:
        pid = 4321

    monkeypatch.setattr(os, "killpg", fake_killpg)
    sandbox._kill_process_tree(Process())  # type: ignore[arg-type]
    assert calls == [(4321, signal.SIGKILL)]


def test_timeout_is_unprocessable() -> None:
    limits = SandboxLimits(timeout_s=0.01)
    assert error_code_of(build_simple_pdf(["Order ID: 1"]), limits) == ErrorCode.PDF_UNPROCESSABLE


# --- how the parent treats the worker's result -------------------------------------------


def test_nonzero_exit_is_unprocessable(monkeypatch: pytest.MonkeyPatch) -> None:
    valid_json = ParseOutcome.failed(ErrorCode.TOO_MANY_PAGES).model_dump_json().encode()
    install_fake_worker(monkeypatch, returncode=1, stdout=valid_json)
    assert error_code_of(build.pages(1)) == ErrorCode.PDF_UNPROCESSABLE


def test_worker_that_cannot_start_is_unprocessable(monkeypatch: pytest.MonkeyPatch) -> None:
    """A start-up failure is one file's error, never an exception that stops a whole batch."""

    def no_more_processes(*_args: object, **_kwargs: object) -> subprocess.Popen[bytes]:
        raise OSError("Resource temporarily unavailable")

    monkeypatch.setattr(sandbox.subprocess, "Popen", no_more_processes)
    assert error_code_of(build.pages(1)) == ErrorCode.PDF_UNPROCESSABLE


@pytest.mark.parametrize("stdout", [b"", b"not json", b'{"status": "parsed"}'])
def test_bad_worker_output_is_unprocessable(monkeypatch: pytest.MonkeyPatch, stdout: bytes) -> None:
    install_fake_worker(monkeypatch, stdout=stdout)
    assert error_code_of(build.pages(1)) == ErrorCode.PDF_UNPROCESSABLE


def test_worker_that_hangs_up_on_its_input_is_unprocessable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    valid_json = ParseOutcome.failed(ErrorCode.TOO_MANY_PAGES).model_dump_json().encode()
    install_fake_worker(monkeypatch, stdout=valid_json, stdin_broken=True)
    assert error_code_of(build.pages(1)) == ErrorCode.PDF_UNPROCESSABLE


def test_output_beyond_cap_is_unprocessable() -> None:
    """A real worker's reply is ~100 bytes; a 10-byte cap must reject it, not truncate it."""
    limits = SandboxLimits(max_output_bytes=10)
    assert error_code_of(build_simple_pdf(["Hello"]), limits) == ErrorCode.PDF_UNPROCESSABLE


def test_output_at_cap_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    reply = ParseOutcome.failed(ErrorCode.TOO_MANY_PAGES).model_dump_json().encode()
    install_fake_worker(monkeypatch, stdout=reply)
    limits = SandboxLimits(max_output_bytes=len(reply))
    assert error_code_of(build.pages(1), limits) == ErrorCode.TOO_MANY_PAGES


# --- how the worker is started -------------------------------------------------------------

# Records where the worker runs, then answers with a valid outcome.
CWD_RECORDING_WORKER = """
import json, os, sys
with open(sys.argv[1], "w") as report:
    json.dump({"cwd": os.getcwd(), "entries": os.listdir()}, report)
sys.stdout.write(sys.argv[2])
"""


def test_worker_runs_isolated() -> None:
    command = sandbox._worker_command(DEFAULT_LIMITS, FileKind.PDF)
    assert command[:4] == [sys.executable, "-I", "-m", "app.parsers.worker"]
    assert "-P" not in command
    assert "-s" not in command


def test_worker_cwd_is_an_empty_temp_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    report_file = tmp_path / "cwd.json"
    reply = ParseOutcome.failed(ErrorCode.TOO_MANY_PAGES).model_dump_json()
    monkeypatch.setattr(
        sandbox,
        "_worker_command",
        lambda limits, kind: [sys.executable, "-c", CWD_RECORDING_WORKER, str(report_file), reply],
    )
    assert error_code_of(build.pages(1)) == ErrorCode.TOO_MANY_PAGES
    report = json.loads(report_file.read_text())
    worker_cwd = Path(report["cwd"]).resolve()
    assert report["entries"] == []
    assert worker_cwd != Path.cwd().resolve()
    assert worker_cwd.parent == Path(tempfile.gettempdir()).resolve()
    assert not worker_cwd.exists(), "the temp working directory must be removed after the parse"


# --- the child environment -----------------------------------------------------------------


def test_worker_gets_exactly_the_allow_listed_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SECRET_NAMES:
        monkeypatch.setenv(name, "secret")
    worker = install_fake_worker(
        monkeypatch,
        stdout=ParseOutcome.failed(ErrorCode.TOO_MANY_PAGES).model_dump_json().encode(),
    )
    parse_pdf_sandboxed(build.pages(1))
    (kwargs,) = worker.calls
    assert kwargs["env"] == build_child_env(os.environ)
    assert not set(SECRET_NAMES) & set(kwargs["env"])


def test_child_env_drops_secrets_and_keeps_allow_list() -> None:
    parent: Mapping[str, str] = {
        **dict.fromkeys(SECRET_NAMES, "secret"),
        "PATH": "/usr/bin",
        "TMPDIR": "tmp-dir",
        "PYTHONSTARTUP": "evil.py",
    }
    env = build_child_env(parent, platform="linux")
    assert env == {"PATH": "/usr/bin", "TMPDIR": "tmp-dir"}


def test_pythonpath_is_not_passed_to_the_worker() -> None:
    assert build_child_env({"PYTHONPATH": "x", "PATH": "p"}, platform="linux") == {"PATH": "p"}


def test_child_env_keys_are_case_insensitive_on_windows() -> None:
    parent = {"Path": r"C:\Windows", "SystemRoot": r"C:\Windows", "temp": "t", "Api_Key": "x"}
    env = build_child_env(parent, platform="win32")
    assert env == {"Path": r"C:\Windows", "SystemRoot": r"C:\Windows", "temp": "t"}


def test_child_env_keys_are_case_sensitive_on_posix() -> None:
    assert build_child_env({"Path": "/usr/bin", "path": "/bin"}, platform="linux") == {}


def test_sandbox_result_is_parse_outcome() -> None:
    assert sandbox.SandboxResult is ParseOutcome


def test_the_parent_hides_its_memory_before_the_worker_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    def no_process(*_args: Any, **_kwargs: Any) -> None:
        events.append("start")
        raise OSError

    monkeypatch.setattr(sandbox, "hide_process_memory", lambda: events.append("hide"))
    monkeypatch.setattr(subprocess, "Popen", no_process)
    parse_pdf_sandboxed(build_simple_pdf(["text"]))
    assert events == ["hide", "start"]


def test_a_parent_that_cannot_hide_its_memory_starts_no_worker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refused() -> None:
        raise OSError

    monkeypatch.setattr(sandbox, "hide_process_memory", refused)
    outcome = parse_pdf_sandboxed(build_simple_pdf(["text"]))
    assert outcome == ParseOutcome.failed(ErrorCode.PDF_UNPROCESSABLE)
