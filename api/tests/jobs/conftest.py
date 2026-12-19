"""Fixtures for the `fsa-jobs` tests, which run against the local stack as the jobs' own login
(`fsa_jobs_local`, a member of `fsa_jobs`).

- `jobs_settings`: the stack settings (`tests/conftest.py`) with the jobs' `DATABASE_URL`.
- `jobs_pool`: a pool on that login.
- `job_context(job, dry_run=False, batch_size=DEFAULT_BATCH_SIZE)`: opens a `JobContext` for
  `job` on the jobs' settings and the test's `clock`, for tests that call `run_job` directly.
- `run_cli(*args)`: invokes the typer app in-process, with the context built from
  `jobs_settings` and the test's `clock` (the CLI's `context_factory` seam), and returns the exit
  code and the parsed summary line (`CliRun`). It fails the test unless stdout is exactly one
  line.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from typing import Any

import pytest
from pydantic import SecretStr
from tests.db_harness import Stack
from tests.fake_clock import FakeClock
from typer.testing import CliRunner

from app.config import Settings
from app.db.pool import Pool, open_pool
from app.jobs import cli
from app.jobs.runner import DEFAULT_BATCH_SIZE, Job, JobContext, open_job_context


@dataclass(frozen=True)
class CliRun:
    """One in-process run of the CLI: its exit code, its summary line parsed, and its streams."""

    exit_code: int
    summary: dict[str, Any]
    stdout: str
    stderr: str


type RunCli = Callable[..., CliRun]
type OpenJobContext = Callable[..., AbstractContextManager[JobContext]]


@pytest.fixture(scope="session")
def jobs_settings(stack: Stack, stack_settings: Settings) -> Settings:
    """The stack settings (same keys and URLs as the API's), on the jobs' login role."""
    return stack_settings.model_copy(update={"database_url": SecretStr(stack.jobs_database_url)})


@pytest.fixture(scope="session")
def jobs_pool(jobs_settings: Settings) -> Iterator[Pool]:
    with open_pool(jobs_settings) as pool:
        yield pool


@pytest.fixture
def job_context(jobs_settings: Settings, clock: FakeClock) -> OpenJobContext:
    def open_context(
        job: Job, *, dry_run: bool = False, batch_size: int = DEFAULT_BATCH_SIZE
    ) -> AbstractContextManager[JobContext]:
        return open_job_context(jobs_settings, clock, job, dry_run=dry_run, batch_size=batch_size)

    return open_context


def invoke_cli(*args: str) -> CliRun:
    """Runs the CLI in-process with `args`; its stdout must be exactly one JSON line."""
    result = CliRunner().invoke(cli.app, list(args))
    lines = result.stdout.splitlines()
    assert len(lines) == 1, f"expected one summary line, got {len(lines)}"
    return CliRun(result.exit_code, json.loads(lines[0]), result.stdout, result.stderr)


@pytest.fixture
def run_cli(monkeypatch: pytest.MonkeyPatch, jobs_settings: Settings, clock: FakeClock) -> RunCli:
    @contextmanager
    def context_from_test(job: Job, options: cli.CliOptions) -> Iterator[JobContext]:
        with open_job_context(
            jobs_settings, clock, job, dry_run=options.dry_run, batch_size=options.batch_size
        ) as context:
            yield context

    monkeypatch.setattr(cli, "context_factory", context_from_test)
    return invoke_cli
