"""Fixtures for the `fsa-jobs` tests, which run against the local stack as the jobs' own login
(`fsa_jobs_local`, a member of `fsa_jobs`).

- `jobs_settings`: the stack settings (`tests/conftest.py`) with the jobs' `DATABASE_URL`.
- `jobs_pool`: a pool on that login.
- `job_context(job, dry_run=False, batch_size=DEFAULT_BATCH_SIZE)`: opens a `JobContext` for
  `job` on the jobs' settings and the test's `clock`, for tests that call `run_job` directly.
- `run_cli(*args)`: invokes the typer app in-process, with the context built from
  `jobs_settings` and the test's `clock` (the CLI's `context_factory` seam), and returns the exit
  code and the parsed summary line (`CliRun`). It fails the test unless stdout is exactly one
  line. The helpers and types these use are in `tests/jobs/support.py`.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager

import pytest
from pydantic import SecretStr
from tests.db_harness import Stack
from tests.fake_clock import FakeClock
from tests.jobs.support import OpenJobContext, RunCli, invoke_cli

from app.config import Settings
from app.db.pool import Pool, open_pool
from app.jobs import cli
from app.jobs.runner import DEFAULT_BATCH_SIZE, Job, JobContext, open_job_context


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
