"""Parses untrusted PDFs in a limited child process (``app.parsers.worker``).

The parent never opens a PDF itself. It does two cheap checks (size, magic bytes), then
hands the bytes to a fresh worker process that:
- gets an allow-listed environment, so no secret (keys, tokens, DB URLs) is inherited;
- caps its own memory before reading the PDF, and is killed after ``timeout_s``;
- answers with one JSON ``ParseOutcome`` on stdout, which the parent validates.
Any timeout, crash, non-zero exit or invalid JSON becomes ``pdf_unprocessable``. The
worker's stderr is discarded, never logged, so PDF content cannot leak through it.

Residual risks (accepted for M1):
- "No network" is enforced by code only: the worker imports no networking module. There
  is no OS-level network isolation, so code execution inside the worker (e.g. through a
  pdfminer bug) could still open sockets, though with no credentials to use.
- The child runs with the parent's user rights and file-system access.
- stdout is buffered in the parent without its own cap; only a compromised worker could
  write more than one bounded JSON document, and only until the timeout.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import ValidationError

from app.parsers.pipeline import ErrorCode, ParseOutcome

__all__ = [
    "DEFAULT_LIMITS",
    "SandboxLimits",
    "SandboxResult",
    "build_child_env",
    "parse_pdf_sandboxed",
]

SandboxResult = ParseOutcome

_PDF_MAGIC = b"%PDF-"

# The only parent variables the worker receives. Compared case-insensitively on Windows,
# where environment variable names are case-insensitive.
_CHILD_ENV_ALLOWLIST = frozenset(
    {
        "PATH",  # lets native extension modules find their dependent DLLs / shared libs
        "SYSTEMROOT",  # Windows: required by Python for random numbers and Winsock init
        "PYTHONPATH",  # only if the deployment relies on it to find the app package
        "TEMP",  # Windows temp dir (tempfile); otherwise it falls back to the cwd
        "TMP",  # Windows temp dir, second choice
        "TMPDIR",  # POSIX temp dir (tempfile)
    }
)


@dataclass(frozen=True)
class SandboxLimits:
    max_bytes: int = 5 * 1024 * 1024
    max_pages: int = 10
    max_memory_mb: int = 512
    timeout_s: float = 15


DEFAULT_LIMITS = SandboxLimits()


def parse_pdf_sandboxed(pdf_bytes: bytes, limits: SandboxLimits = DEFAULT_LIMITS) -> ParseOutcome:
    """Parse one untrusted PDF without ever opening it in this process."""
    rejection = _reject_before_spawn(pdf_bytes, limits)
    if rejection is not None:
        return ParseOutcome.failed(rejection)
    stdout = _run_worker(pdf_bytes, limits)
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


def _reject_before_spawn(pdf_bytes: bytes, limits: SandboxLimits) -> ErrorCode | None:
    if len(pdf_bytes) > limits.max_bytes:
        return ErrorCode.FILE_TOO_LARGE
    if not pdf_bytes.startswith(_PDF_MAGIC):
        return ErrorCode.NOT_SUPPORTED_INVOICE
    return None


def _worker_command(limits: SandboxLimits) -> list[str]:
    # -P: do not put the working directory on sys.path (no planted modules);
    # -s: ignore the user site-packages directory.
    return [
        sys.executable,
        "-P",
        "-s",
        "-m",
        "app.parsers.worker",
        "--max-pages",
        str(limits.max_pages),
        "--max-memory-mb",
        str(limits.max_memory_mb),
    ]


def _run_worker(pdf_bytes: bytes, limits: SandboxLimits) -> bytes | None:
    """The worker's stdout, or ``None`` if it timed out or exited non-zero.

    ``subprocess.run`` kills the child when the timeout expires.
    """
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv, no shell, PDF goes via stdin
            _worker_command(limits),
            input=pdf_bytes,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=build_child_env(os.environ),
            timeout=limits.timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None
    return completed.stdout if completed.returncode == 0 else None
