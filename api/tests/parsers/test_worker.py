"""In-process tests for the sandbox worker's logic.

The end-to-end behaviour (real child process, real limits) is covered in ``test_sandbox``.
Here the OS memory-limit calls are replaced by fakes: applying a real 512 MB cap to the
pytest process itself would be irreversible on Windows.
"""

import io
import subprocess
import sys
from typing import Any

import pytest
from tests.fixtures.hostile import build
from tests.fixtures.synth.generate import build_simple_pdf

from app.parsers import worker
from app.parsers.pipeline import ErrorCode, ParseOutcome

TEXT_PDF = build_simple_pdf(["Hello, this is not an invoice"])


def test_text_beyond_char_cap_is_unprocessable() -> None:
    outcome = worker.outcome_for_pdf(TEXT_PDF, max_pages=10, max_chars=5)
    assert outcome == ParseOutcome.failed(ErrorCode.PDF_UNPROCESSABLE)


def test_text_within_char_cap_reaches_the_registry() -> None:
    outcome = worker.outcome_for_pdf(TEXT_PDF, max_pages=10)
    assert outcome == ParseOutcome.failed(ErrorCode.NOT_SUPPORTED_INVOICE)


@pytest.mark.parametrize(
    ("pdf_bytes", "error_code"),
    [
        (build.encrypted_pdf(), ErrorCode.PASSWORD_PROTECTED_PDF),
        (build.image_only_pdf(), ErrorCode.IMAGE_PDF_UNSUPPORTED),
        (build.pages(11), ErrorCode.TOO_MANY_PAGES),
    ],
    ids=["encrypted", "image-only", "eleven-pages"],
)
def test_rejections_become_error_codes(pdf_bytes: bytes, error_code: ErrorCode) -> None:
    assert worker.outcome_for_pdf(pdf_bytes, max_pages=10) == ParseOutcome.failed(error_code)


def test_malformed_pdf_raises_so_the_worker_exits_nonzero() -> None:
    with pytest.raises(Exception):  # noqa: B017 - any crash is mapped by the parent
        worker.outcome_for_pdf(b"%PDF-1.7\nnot a pdf", max_pages=10)


def test_main_applies_every_limit_before_it_reads_the_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []

    def fake_limit(max_bytes: int) -> None:
        events.append(f"limit {max_bytes}")

    class Stdin(io.BytesIO):
        def read(self, size: int | None = -1) -> bytes:
            events.append("read")
            return super().read(size)

    stdin = io.TextIOWrapper(Stdin(build.pages(11)))
    stdout = io.TextIOWrapper(io.BytesIO())
    monkeypatch.setattr(worker, "limit_memory", fake_limit)
    monkeypatch.setattr(worker, "hide_process_memory", lambda: events.append("hide"))
    monkeypatch.setattr(worker, "block_network_and_programs", lambda: events.append("isolate"))
    monkeypatch.setattr(sys, "stdin", stdin)
    monkeypatch.setattr(sys, "stdout", stdout)

    assert worker.main(["--kind", "pdf", "--max-pages", "10", "--max-memory-mb", "512"]) == 0

    assert events == [f"limit {512 * 1024 * 1024}", "hide", "isolate", "read"]
    printed = stdout.buffer.getvalue()  # type: ignore[attr-defined]
    assert ParseOutcome.model_validate_json(printed) == ParseOutcome.failed(
        ErrorCode.TOO_MANY_PAGES
    )


@pytest.mark.skipif(sys.platform == "win32", reason="RLIMIT_AS exists only on POSIX")
def test_posix_memory_limit_sets_rlimit_as(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[int, tuple[int, int]]] = []
    monkeypatch.setattr(
        worker.resource,  # type: ignore[attr-defined]
        "setrlimit",
        lambda kind, limits: calls.append((kind, limits)),
    )
    worker.limit_memory(1234)
    assert calls == [(worker.resource.RLIMIT_AS, (1234, 1234))]  # type: ignore[attr-defined]


class FakeKernel32:
    """Records Job Object calls; ``fail`` names one call that should report failure."""

    def __init__(self, fail: str | None = None) -> None:
        self.fail = fail
        self.calls: list[str] = []
        self.memory_limit: int | None = None
        self.limit_flags: int | None = None
        self.active_process_limit: int | None = None

    def _result(self, name: str, value: int) -> int:
        self.calls.append(name)
        return 0 if name == self.fail else value

    def CreateJobObjectW(self, attributes: Any, name: Any) -> int:  # noqa: N802 - Win32 name
        return self._result("CreateJobObjectW", 42)

    def SetInformationJobObject(self, job: int, kind: int, info: Any, size: int) -> int:  # noqa: N802
        limits = info._obj  # the structure behind ctypes.byref
        self.memory_limit = limits.ProcessMemoryLimit
        self.limit_flags = limits.BasicLimitInformation.LimitFlags
        self.active_process_limit = limits.BasicLimitInformation.ActiveProcessLimit
        return self._result("SetInformationJobObject", 1)

    def GetCurrentProcess(self) -> int:  # noqa: N802
        return -1

    def AssignProcessToJobObject(self, job: int, process: int) -> int:  # noqa: N802
        return self._result("AssignProcessToJobObject", 1)


windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Job Objects are Windows-only")


@windows_only
def test_windows_memory_limit_assigns_self_to_a_job(monkeypatch: pytest.MonkeyPatch) -> None:
    kernel32 = FakeKernel32()
    monkeypatch.setattr(worker, "_kernel32", lambda: kernel32)
    worker.limit_memory(1234)
    assert kernel32.calls == [
        "CreateJobObjectW",
        "SetInformationJobObject",
        "AssignProcessToJobObject",
    ]
    assert kernel32.memory_limit == 1234
    assert kernel32.limit_flags == (
        worker.JOB_OBJECT_LIMIT_PROCESS_MEMORY  # type: ignore[attr-defined]
        | worker.JOB_OBJECT_LIMIT_ACTIVE_PROCESS  # type: ignore[attr-defined]
        | worker.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE  # type: ignore[attr-defined]
    )
    assert kernel32.active_process_limit == 1


# Runs in a fresh interpreter: the real Job Object cannot be undone, so never in pytest.
TRY_TO_SPAWN_UNDER_LIMIT = """
import subprocess, sys
from app.parsers.worker import limit_memory
limit_memory(512 * 1024 * 1024)
try:
    subprocess.run([sys.executable, "-c", "pass"], check=False)
except OSError:
    print("blocked")
else:
    print("spawned")
"""


@windows_only
def test_windows_worker_cannot_start_child_processes() -> None:
    completed = subprocess.run(  # noqa: S603 - fixed argv, our own script
        [sys.executable, "-c", TRY_TO_SPAWN_UNDER_LIMIT],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert completed.stdout.strip() == "blocked"


@windows_only
def test_kernel32_binding_declares_handle_types() -> None:
    """Without these declarations ctypes would truncate 64-bit handles to C ints."""
    from ctypes import wintypes

    kernel32 = worker._kernel32()  # type: ignore[attr-defined]
    assert kernel32.CreateJobObjectW.restype is wintypes.HANDLE
    assert kernel32.GetCurrentProcess.restype is wintypes.HANDLE
    assert kernel32.AssignProcessToJobObject.argtypes == (wintypes.HANDLE, wintypes.HANDLE)


@windows_only
@pytest.mark.parametrize(
    "failing_call", ["CreateJobObjectW", "SetInformationJobObject", "AssignProcessToJobObject"]
)
def test_windows_memory_limit_fails_closed(
    monkeypatch: pytest.MonkeyPatch, failing_call: str
) -> None:
    """If the cap cannot be applied the worker must crash, not parse without it."""
    monkeypatch.setattr(worker, "_kernel32", lambda: FakeKernel32(fail=failing_call))
    with pytest.raises(OSError):
        worker.limit_memory(1234)
