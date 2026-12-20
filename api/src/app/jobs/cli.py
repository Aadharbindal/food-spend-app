"""``fsa-jobs``: the scheduled maintenance jobs, one subcommand each.

    uv run fsa-jobs reset-stuck                       # reads .env.jobs in the working directory
    uv run fsa-jobs reset-stuck --dry-run             # reports what it would do, changes nothing
    uv run fsa-jobs reset-stuck --env-file PATH --batch-size 100

Every subcommand takes the common options ``--env-file`` (default ``.env.jobs``: the API's
settings with the jobs' own ``DATABASE_URL``; see ``api/.env.jobs.example``), ``--dry-run`` and
``--batch-size`` (default 500, at least 1). Each run prints one JSON summary line on stdout,
logs JSON lines on stderr and exits 0 (done, nothing to do, or already running), 1 (an item or
the run failed) or 2 (a configuration or permission error). See ``app.jobs.runner``.

``context_factory`` builds each run's ``JobContext`` from the options. It is a seam: the tests
replace it to build the context from the test stack's settings and a ``FakeClock``.
"""

from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Final, NoReturn

import typer
from pydantic import ValidationError

from app.config import Settings
from app.config.clock import utc_now
from app.config.logging import configure_logging
from app.jobs.purges import PURGE_CONSENT_AUDIT, PURGE_FAILED, PURGE_SECURITY_EVENTS
from app.jobs.reset_stuck import RESET_STUCK
from app.jobs.runner import (
    DEFAULT_BATCH_SIZE,
    Job,
    JobContext,
    open_job_context,
    report_config_error,
    run_job,
)

__all__ = [
    "DEFAULT_ENV_FILE",
    "CliOptions",
    "ContextFactory",
    "app",
    "context_factory",
    "context_from_env_file",
    "main",
]

# Relative to the working directory the job runs in (the scheduler's, usually api/).
DEFAULT_ENV_FILE: Final = Path(".env.jobs")

# pretty_exceptions_enable=False: typer's rich traceback can print local variables (settings,
# keys) and exception text. Errors are handled in the runner; nothing should reach it anyway.
app = typer.Typer(
    add_completion=False,
    pretty_exceptions_enable=False,
    help="Scheduled maintenance jobs: retention purges, sweeps and repairs.",
)


@dataclass(frozen=True)
class CliOptions:
    """The options every subcommand takes."""

    env_file: Path
    dry_run: bool
    batch_size: int


type ContextFactory = Callable[[Job, CliOptions], AbstractContextManager[JobContext]]

EnvFileOption = Annotated[
    Path,
    typer.Option(
        "--env-file",
        help="Env file with the settings and the jobs' DATABASE_URL (api/.env.jobs.example).",
    ),
]
DryRunOption = Annotated[
    bool, typer.Option("--dry-run", help="Report what would change; change nothing.")
]
BatchSizeOption = Annotated[
    int,
    typer.Option(
        "--batch-size",
        min=1,
        help="Candidates selected per batch, for the jobs that select in batches. A job that "
        "runs one statement (reset-stuck, purge-security-events, purge-consent-audit) "
        "ignores it.",
    ),
]


@contextmanager
def context_from_env_file(job: Job, options: CliOptions) -> Generator[JobContext]:
    """The production context: settings from ``options.env_file`` (and the environment, which
    wins over the file), the real UTC clock. Settings that do not load raise
    ``ValidationError``."""
    settings = Settings(_env_file=options.env_file)  # pyright: ignore[reportCallIssue] - pydantic-settings init option
    with open_job_context(
        settings, utc_now, job, dry_run=options.dry_run, batch_size=options.batch_size
    ) as context:
        yield context


context_factory: ContextFactory = context_from_env_file


def _run(job: Job, options: CliOptions) -> NoReturn:
    """Runs ``job`` in a context from ``context_factory`` and exits with the run's code."""
    try:
        with context_factory(job, options) as context:
            summary = run_job(context, job)
    except ValidationError as error:
        summary = report_config_error(job.command, error)
    raise typer.Exit(summary.exit_code)


@app.callback()
def _jobs() -> None:
    """Scheduled maintenance jobs. Each prints one JSON summary line and exits 0, 1 or 2."""
    # A callback keeps the subcommands named even while there is only one.


@app.command("reset-stuck")
def reset_stuck_command(
    env_file: EnvFileOption = DEFAULT_ENV_FILE,
    dry_run: DryRunOption = False,
    batch_size: BatchSizeOption = DEFAULT_BATCH_SIZE,
) -> None:
    """Fail upload rows left processing past the stale window (STALE_PROCESSING_SECONDS).

    One UPDATE, so --batch-size does not apply."""
    _run(RESET_STUCK, CliOptions(env_file, dry_run, batch_size))


@app.command("purge-failed")
def purge_failed_command(
    env_file: EnvFileOption = DEFAULT_ENV_FILE,
    dry_run: DryRunOption = False,
    batch_size: BatchSizeOption = DEFAULT_BATCH_SIZE,
) -> None:
    """Delete failed upload rows uploaded more than 90 days ago, in batches."""
    _run(PURGE_FAILED, CliOptions(env_file, dry_run, batch_size))


@app.command("purge-security-events")
def purge_security_events_command(
    env_file: EnvFileOption = DEFAULT_ENV_FILE,
    dry_run: DryRunOption = False,
    batch_size: BatchSizeOption = DEFAULT_BATCH_SIZE,
) -> None:
    """Delete security events more than a year old (needs the jobs' login, in fsa_jobs).

    One function call, so --batch-size does not apply."""
    _run(PURGE_SECURITY_EVENTS, CliOptions(env_file, dry_run, batch_size))


@app.command("purge-consent-audit")
def purge_consent_audit_command(
    env_file: EnvFileOption = DEFAULT_ENV_FILE,
    dry_run: DryRunOption = False,
    batch_size: BatchSizeOption = DEFAULT_BATCH_SIZE,
) -> None:
    """Delete consent audit rows 3 years past their last event (needs the jobs' login).

    One function call, so --batch-size does not apply."""
    _run(PURGE_CONSENT_AUDIT, CliOptions(env_file, dry_run, batch_size))


def main() -> None:
    """The ``fsa-jobs`` console script: JSON logs on stderr, then the typer app."""
    configure_logging()
    app()
