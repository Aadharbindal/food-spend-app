"""Tests for the sandboxed PDF parse: pre-spawn checks, child limits and the child env.

Most tests spawn the real worker process, because the limits only mean something there.
"""

import os
import subprocess
import time
from collections.abc import Mapping
from typing import Any

import pytest
from tests.fixtures.hostile import build
from tests.fixtures.synth.generate import build_simple_pdf

from app.parsers import sandbox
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


def fake_worker(returncode: int = 0, stdout: bytes = b"") -> Any:
    """A stand-in for ``subprocess.run`` that records its keyword arguments."""

    def run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        run.calls.append(kwargs)  # type: ignore[attr-defined]
        return subprocess.CompletedProcess(command, returncode, stdout=stdout)

    run.calls = []  # type: ignore[attr-defined]
    return run


def error_code_of(pdf_bytes: bytes, limits: SandboxLimits = DEFAULT_LIMITS) -> ErrorCode | None:
    return parse_pdf_sandboxed(pdf_bytes, limits).error_code


# --- checks before the worker is spawned -------------------------------------------------


def test_rejects_oversized_before_spawn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "run", fail_if_spawned)
    assert error_code_of(build.oversized(5 * 1024 * 1024 + 1)) == ErrorCode.FILE_TOO_LARGE


def test_accepts_file_of_exactly_max_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    run = fake_worker(
        stdout=ParseOutcome.failed(ErrorCode.NOT_SUPPORTED_INVOICE).model_dump_json().encode()
    )
    monkeypatch.setattr(subprocess, "run", run)
    assert error_code_of(build.oversized(5 * 1024 * 1024)) == ErrorCode.NOT_SUPPORTED_INVOICE
    assert len(run.calls) == 1


def test_rejects_non_pdf_before_spawn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "run", fail_if_spawned)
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


def test_timeout_is_unprocessable() -> None:
    limits = SandboxLimits(timeout_s=0.01)
    assert error_code_of(build_simple_pdf(["Order ID: 1"]), limits) == ErrorCode.PDF_UNPROCESSABLE


# --- how the parent treats the worker's result -------------------------------------------


def test_nonzero_exit_is_unprocessable(monkeypatch: pytest.MonkeyPatch) -> None:
    valid_json = ParseOutcome.failed(ErrorCode.TOO_MANY_PAGES).model_dump_json().encode()
    monkeypatch.setattr(subprocess, "run", fake_worker(returncode=1, stdout=valid_json))
    assert error_code_of(build.pages(1)) == ErrorCode.PDF_UNPROCESSABLE


@pytest.mark.parametrize("stdout", [b"", b"not json", b'{"status": "parsed"}'])
def test_bad_worker_output_is_unprocessable(monkeypatch: pytest.MonkeyPatch, stdout: bytes) -> None:
    monkeypatch.setattr(subprocess, "run", fake_worker(stdout=stdout))
    assert error_code_of(build.pages(1)) == ErrorCode.PDF_UNPROCESSABLE


# --- the child environment -----------------------------------------------------------------


def test_worker_gets_exactly_the_allow_listed_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SECRET_NAMES:
        monkeypatch.setenv(name, "secret")
    run = fake_worker(
        stdout=ParseOutcome.failed(ErrorCode.TOO_MANY_PAGES).model_dump_json().encode()
    )
    monkeypatch.setattr(subprocess, "run", run)
    parse_pdf_sandboxed(build.pages(1))
    (kwargs,) = run.calls
    assert kwargs["env"] == build_child_env(os.environ)
    assert not set(SECRET_NAMES) & set(kwargs["env"])


def test_child_env_drops_secrets_and_keeps_allow_list() -> None:
    parent: Mapping[str, str] = {
        **dict.fromkeys(SECRET_NAMES, "secret"),
        "PATH": "/usr/bin",
        "TMPDIR": "tmp-dir",
        "PYTHONPATH": "src",
        "PYTHONSTARTUP": "evil.py",
    }
    env = build_child_env(parent, platform="linux")
    assert env == {"PATH": "/usr/bin", "TMPDIR": "tmp-dir", "PYTHONPATH": "src"}


def test_child_env_keys_are_case_insensitive_on_windows() -> None:
    parent = {"Path": r"C:\Windows", "SystemRoot": r"C:\Windows", "temp": "t", "Api_Key": "x"}
    env = build_child_env(parent, platform="win32")
    assert env == {"Path": r"C:\Windows", "SystemRoot": r"C:\Windows", "temp": "t"}


def test_child_env_keys_are_case_sensitive_on_posix() -> None:
    assert build_child_env({"Path": "/usr/bin", "path": "/bin"}, platform="linux") == {}


def test_sandbox_result_is_parse_outcome() -> None:
    assert sandbox.SandboxResult is ParseOutcome
