"""Parses untrusted PDFs and order emails in a limited child process (``app.parsers.worker``).

The parent never opens a PDF itself. It does two cheap checks (size, magic bytes), then
hands the bytes to a fresh worker process that:
- gets an allow-listed environment, so no secret (keys, tokens, DB URLs) is inherited;
- caps its own memory before reading the PDF, and is killed after ``timeout_s``;
- answers with one JSON ``ParseOutcome`` on stdout, which the parent validates.
Any timeout, crash, non-zero exit, oversized or invalid output becomes
``pdf_unprocessable``. The worker's stderr is discarded, never logged, so PDF content
cannot leak through it.

On Linux the worker can open no socket and start no program, and it cannot read this process's
memory or environment (``app.parsers.isolation``).

Residual risk: the child runs with the parent's user rights and file-system access. On Windows
(development only) nothing but the code itself keeps it off the network.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import threading
from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import ValidationError

from app.parsers.isolation import hide_process_memory
from app.parsers.limits import MAX_PDF_BYTES, PARSE_TIMEOUT_SECONDS
from app.parsers.models import FileKind
from app.parsers.pipeline import ErrorCode, ParseOutcome

__all__ = [
    "DEFAULT_LIMITS",
    "PDF_MAGIC",
    "SandboxLimits",
    "SandboxResult",
    "build_child_env",
    "parse_mail_sandboxed",
    "parse_pdf_sandboxed",
]

SandboxResult = ParseOutcome

# Every PDF starts with these bytes. The upload endpoint refuses anything else as not a PDF.
PDF_MAGIC = b"%PDF-"

# The only parent variables the worker receives. Compared case-insensitively on Windows,
# where environment variable names are case-insensitive.
_CHILD_ENV_ALLOWLIST = frozenset(
    {
        "PATH",  # lets native extension modules find their dependent DLLs / shared libs
        "SYSTEMROOT",  # Windows: required by Python for random numbers and Winsock init
        "TEMP",  # Windows temp dir (tempfile); otherwise it falls back to the cwd
        "TMP",  # Windows temp dir, second choice
        "TMPDIR",  # POSIX temp dir (tempfile)
    }
)


@dataclass(frozen=True)
class SandboxLimits:
    max_bytes: int = MAX_PDF_BYTES
    max_pages: int = 10
    max_memory_mb: int = 512
    timeout_s: float = PARSE_TIMEOUT_SECONDS
    # The reply is one small JSON outcome; anything larger means the child misbehaved.
    max_output_bytes: int = 5 * 1024 * 1024


DEFAULT_LIMITS = SandboxLimits()


def parse_pdf_sandboxed(pdf_bytes: bytes, limits: SandboxLimits = DEFAULT_LIMITS) -> ParseOutcome:
    """Parse one untrusted PDF without ever opening it in this process."""
    if len(pdf_bytes) <= limits.max_bytes and not pdf_bytes.startswith(PDF_MAGIC):
        return ParseOutcome.failed(ErrorCode.NOT_SUPPORTED_INVOICE)
    return _parse(pdf_bytes, limits, FileKind.PDF)


def parse_mail_sandboxed(mail: bytes, limits: SandboxLimits = DEFAULT_LIMITS) -> ParseOutcome:
    """Parse the page of one order email (not the bills attached to it) the same way."""
    return _parse(mail, limits, FileKind.EMAIL)


def _parse(content: bytes, limits: SandboxLimits, kind: FileKind) -> ParseOutcome:
    if len(content) > limits.max_bytes:
        return ParseOutcome.failed(ErrorCode.FILE_TOO_LARGE)
    stdout = _run_worker(content, limits, kind)
    if stdout is None:
        return ParseOutcome.failed(ErrorCode.PDF_UNPROCESSABLE)
    try:
        return ParseOutcome.model_validate_json(stdout)
    except ValidationError:
        return ParseOutcome.failed(ErrorCode.PDF_UNPROCESSABLE)


def build_child_env(parent_env: Mapping[str, str], platform: str = sys.platform) -> dict[str, str]:
    """Copy only allow-listed variables from ``parent_env``; everything else is dropped."""

    def normalise(name: str) -> str:
        return name.upper() if platform == "win32" else name

    return {
        name: value for name, value in parent_env.items() if normalise(name) in _CHILD_ENV_ALLOWLIST
    }


def _worker_command(limits: SandboxLimits, kind: FileKind) -> list[str]:
    # -I (isolated mode) implies -E (ignore PYTHON* variables such as PYTHONPATH), -s (no user
    # site-packages) and -P (no working directory on sys.path), so nothing planted outside the
    # installed packages can be imported. The app is found because it is installed in the venv.
    return [
        sys.executable,
        "-I",
        "-m",
        "app.parsers.worker",
        "--kind",
        kind.value,
        "--max-pages",
        str(limits.max_pages),
        "--max-memory-mb",
        str(limits.max_memory_mb),
    ]


def _run_worker(content: bytes, limits: SandboxLimits, kind: FileKind) -> bytes | None:
    """The worker's stdout, or ``None`` if it did not start, timed out, exited non-zero or said
    too much.

    A watchdog timer kills the worker's process tree at ``timeout_s``; that closes every
    copy of its pipes, which unblocks any read or write below. At most
    ``max_output_bytes + 1`` bytes are read, so a misbehaving child cannot make the parent
    buffer unbounded output.
    """
    # The worker runs in a fresh empty directory, so a relative path it opens finds nothing
    # of ours; the directory is deleted when the parse ends. A cleanup failure (Windows keeps a
    # directory locked while any process still has it as its cwd) must not turn a finished
    # parse into an exception, so it is ignored and the OS temp cleaner removes the leftover.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as empty_cwd:
        return _run_worker_in(empty_cwd, content, limits, kind)


def _run_worker_in(cwd: str, content: bytes, limits: SandboxLimits, kind: FileKind) -> bytes | None:
    timed_out = threading.Event()
    try:
        hide_process_memory()
        process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell, the file goes via stdin
            _worker_command(limits, kind),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=build_child_env(os.environ),
            cwd=cwd,
            # POSIX: own session and process group, so _kill_process_tree reaches
            # grandchildren. Ignored on Windows, where the worker's Job Object does that job.
            start_new_session=True,
        )
    except OSError:  # not hidden, or the worker could not start (e.g. out of memory)
        return None
    with process:

        def kill_on_timeout() -> None:
            timed_out.set()
            _kill_process_tree(process)

        watchdog = threading.Timer(limits.timeout_s, kill_on_timeout)
        watchdog.start()
        try:
            stdout = _exchange(process, content, limits.max_output_bytes)
            returncode = process.wait()
        finally:
            watchdog.cancel()
            _kill_process_tree(process)  # harmless if it already exited; nothing outlives us
    if timed_out.is_set() or returncode != 0:
        return None
    return stdout


if sys.platform == "win32":  # pragma: skip-on-posix

    def _kill_process_tree(process: subprocess.Popen[bytes]) -> None:
        """Kill the worker. It cannot have children: its Job Object forbids them and kills
        the whole job when the worker's handle closes (see ``worker.limit_memory``)."""
        process.kill()

else:  # pragma: skip-on-Windows_NT

    def _kill_process_tree(process: subprocess.Popen[bytes]) -> None:
        """Kill the worker's whole process group (it leads its own session)."""
        with contextlib.suppress(ProcessLookupError):  # the group is already gone
            os.killpg(process.pid, signal.SIGKILL)


def _exchange(
    process: subprocess.Popen[bytes], content: bytes, max_output_bytes: int
) -> bytes | None:
    """Send the file, then read the reply; ``None`` if the child hung up or overflowed."""
    assert process.stdin is not None and process.stdout is not None  # noqa: S101 - PIPEs
    try:
        process.stdin.write(content)
        process.stdin.close()
    except OSError:  # the child died early (BrokenPipeError; EINVAL on Windows)
        return None
    stdout = process.stdout.read(max_output_bytes + 1)
    return stdout if len(stdout) <= max_output_bytes else None
