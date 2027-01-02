"""``fsa-jobs``: the scheduled maintenance jobs, one subcommand each.

    uv run fsa-jobs reset-stuck                       # reads .env.jobs in the working directory
    uv run fsa-jobs reset-stuck --dry-run             # reports what it would do, changes nothing
    uv run fsa-jobs reset-stuck --env-file PATH --batch-size 100

Every subcommand takes the common options ``--env-file`` (default ``.env.jobs``: the API's
settings with the jobs' own ``DATABASE_URL``; see ``api/.env.jobs.example``), ``--dry-run`` and
``--batch-size`` (default 500, at least 1). Each run prints one JSON summary line on stdout,
logs JSON lines on stderr and exits 0 (done, nothing to do, or already running), 1 (an item or
the run failed) or 2 (a configuration or permission error). See ``app.jobs.runner``.

``fsa-jobs scheduled hourly|daily|weekly`` runs every job of that cadence (``SCHEDULES``), one
after the other, so the scheduler needs one entry per cadence. It prints one summary line per job
and exits with the worst of their codes.

``context_factory`` builds each run's ``JobContext`` from the options. It is a seam: the tests
replace it to build the context from the test stack's settings and a ``FakeClock``.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Generator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Final, NoReturn

import typer

from app.config import SETTINGS_ERRORS, Settings
from app.config.logging import configure_logging
from app.jobs.deletions import FINISH_DELETIONS, PURGE_DELETION_LEDGER, REPLAY_DELETIONS
from app.jobs.owner import (
    CLEAR_MERCHANT_NAME,
    INACTIVITY_REPORT,
    RESOLVE_FEEDBACK,
    clear_merchant_name_job,
    inactivity_report_job,
    resolve_feedback_job,
)
from app.jobs.purge_backups import PURGE_BACKUPS
from app.jobs.purge_pdfs import PURGE_PDFS
from app.jobs.purges import (
    PURGE_CONFIRM_LINKS,
    PURGE_CONSENT_AUDIT,
    PURGE_FAILED,
    PURGE_SECURITY_EVENTS,
)
from app.jobs.reparse import reparse_job
from app.jobs.reset_stuck import RESET_STUCK
from app.jobs.rewrap_keys import REWRAP_KEYS
from app.jobs.runner import (
    DEFAULT_BATCH_SIZE,
    Job,
    JobContext,
    JobSummary,
    open_job_context,
    report_config_error,
    report_run_error,
    run_job,
)
from app.jobs.sweep_orphans import SWEEP_ORPHANS

__all__ = [
    "DEFAULT_ENV_FILE",
    "SCHEDULES",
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
        "does not (one statement, or one ledger listing) ignores it; its --help says so.",
    ),
]

OrderOption = Annotated[
    uuid.UUID | None,
    typer.Option("--order", help="Only this order (its id); otherwise every candidate order."),
]


@contextmanager
def context_from_env_file(job: Job, options: CliOptions) -> Generator[JobContext]:
    """The production context: settings from ``options.env_file`` (and the environment, which
    wins over the file), and the database's clock (``open_job_context``). Settings that do not
    load raise one of ``SETTINGS_ERRORS``."""
    settings = Settings(_env_file=options.env_file)  # pyright: ignore[reportCallIssue] - pydantic-settings init option
    with open_job_context(
        settings, None, job, dry_run=options.dry_run, batch_size=options.batch_size
    ) as context:
        yield context


context_factory: ContextFactory = context_from_env_file


def _summary_of(job: Job, options: CliOptions) -> JobSummary:
    """Runs ``job`` in a context from ``context_factory``; its summary line is printed."""
    try:
        with context_factory(job, options) as context:
            return run_job(context, job)
    except SETTINGS_ERRORS as error:
        return report_config_error(job.command, error)
    except Exception as error:  # reported by class; in a group the next job still runs
        return report_run_error(job.command, error)


def _run(job: Job, options: CliOptions) -> NoReturn:
    """Runs ``job`` and exits with its code."""
    raise typer.Exit(_summary_of(job, options).exit_code)


@app.callback()
def _jobs() -> None:
    """Scheduled maintenance jobs. Each prints one JSON summary line and exits 0, 1 or 2."""
    # A callback keeps the subcommands named even while there is only one.


def _register(job: Job, help_text: str) -> None:
    """Adds ``job`` as the subcommand ``job.command``, taking the common options."""

    def command(
        env_file: EnvFileOption = DEFAULT_ENV_FILE,
        dry_run: DryRunOption = False,
        batch_size: BatchSizeOption = DEFAULT_BATCH_SIZE,
    ) -> None:
        _run(job, CliOptions(env_file, dry_run, batch_size))

    app.command(job.command, help=help_text)(command)


# Every subcommand: its job and its --help text. A new job is one entry here.
_COMMANDS: Final[tuple[tuple[Job, str], ...]] = (
    (
        RESET_STUCK,
        "Fail upload rows left processing past the stale window (STALE_PROCESSING_SECONDS)."
        "\n\nOne UPDATE, so --batch-size does not apply.",
    ),
    (
        PURGE_CONFIRM_LINKS,
        "Remove Gmail's links to confirm an address for order emails, a day after they came."
        "\n\nOne UPDATE, so --batch-size does not apply.",
    ),
    (PURGE_FAILED, "Delete failed upload rows uploaded more than 90 days ago, in batches."),
    (
        PURGE_SECURITY_EVENTS,
        "Delete security events more than a year old (needs the jobs' login, in fsa_jobs)."
        "\n\nOne function call, so --batch-size does not apply.",
    ),
    (
        PURGE_CONSENT_AUDIT,
        "Delete consent audit rows 3 years past their last event (needs the jobs' login)."
        "\n\nOne function call, so --batch-size does not apply.",
    ),
    (
        PURGE_PDFS,
        "Delete each invoice PDF once it is no longer held (its 30-day retention and any "
        "feedback pin have ended), in batches.",
    ),
    (
        SWEEP_ORPHANS,
        "Delete invoice blobs no invoice row names once they are older than "
        "STALE_PROCESSING_SECONDS (an upload in flight is younger), in batches. A name of "
        "another shape is reported, never deleted.",
    ),
    (
        FINISH_DELETIONS,
        "Finish account deletions tombstoned over an hour ago and still unfinished, in "
        "batches, and record each in the deletion ledger.",
    ),
    (
        REPLAY_DELETIONS,
        "After a database restore: delete again every account the deletion ledger names that "
        "the restore brought back. Mandatory after any restore."
        "\n\nOne ledger listing, so --batch-size does not apply.",
    ),
    (
        PURGE_DELETION_LEDGER,
        "Remove deletion-ledger entries older than BACKUP_WINDOW_DAYS plus 30 days."
        "\n\nOne ledger listing, so --batch-size does not apply.",
    ),
    (
        PURGE_BACKUPS,
        "Remove the database backups that the vault shows as past the backup window (7 days)."
        "\n\nOne listing, so --batch-size does not apply.",
    ),
    (
        REWRAP_KEYS,
        "Re-wrap every DEK under ACTIVE_MASTER_KID after a master-key rotation, in batches. Run "
        "with the old key still in INVOICE_MASTER_KEYS. Remove it only once every API instance "
        "runs with the new active kid and a later --dry-run reports would_rewrap 0 and failed 0: "
        "keys made under the old kid during a run, or behind its cursor, are not visited.",
    ),
)
for _job, _help_text in _COMMANDS:
    _register(_job, _help_text)


class _Cadence(StrEnum):
    HOURLY = "hourly"
    DAILY = "daily"
    WEEKLY = "weekly"


# What each schedule runs, in this order. The runbook's table says the same (a test compares them).
SCHEDULES: Final[Mapping[str, tuple[Job, ...]]] = {
    _Cadence.HOURLY: (RESET_STUCK, SWEEP_ORPHANS, PURGE_CONFIRM_LINKS),
    _Cadence.DAILY: (
        FINISH_DELETIONS,
        PURGE_PDFS,
        PURGE_FAILED,
        PURGE_DELETION_LEDGER,
        PURGE_BACKUPS,
    ),
    _Cadence.WEEKLY: (PURGE_SECURITY_EVENTS, PURGE_CONSENT_AUDIT),
}


@app.command(
    "scheduled",
    help="Run every job of one schedule, one after the other: what the scheduler calls. A job "
    "that fails does not stop the next. Prints one summary line per job and exits with the "
    "worst of their codes.",
)
def _scheduled(
    cadence: Annotated[_Cadence, typer.Argument(help="The schedule.")],
    env_file: EnvFileOption = DEFAULT_ENV_FILE,
    dry_run: DryRunOption = False,
    batch_size: BatchSizeOption = DEFAULT_BATCH_SIZE,
) -> None:
    options = CliOptions(env_file, dry_run, batch_size)
    raise typer.Exit(max(_summary_of(job, options).exit_code for job in SCHEDULES[cadence]))


@app.command(
    "reparse",
    help="Re-parse the orders of invoices an older parser read with the current parser, in "
    "batches. A corrected order is never touched, and an order whose new parse ranks worse "
    "is left as it is.",
)
def _reparse(
    # The common options, as `_register` declares them; keep the two in step. typer reads a
    # command's options from its own signature, so each command repeats the parameters; their
    # types and help (the `*Option` aliases) are shared.
    env_file: EnvFileOption = DEFAULT_ENV_FILE,
    dry_run: DryRunOption = False,
    batch_size: BatchSizeOption = DEFAULT_BATCH_SIZE,
    order: OrderOption = None,
) -> None:
    _run(reparse_job(order), CliOptions(env_file, dry_run, batch_size))


# The owner tools (app.jobs.owner): run by hand. Each takes the common options, as `_register`
# declares them; keep them in step. None selects in batches, so --batch-size does not apply.
FeedbackIdArgument = Annotated[uuid.UUID, typer.Argument(help="The feedback report's id.")]
MerchantIdArgument = Annotated[uuid.UUID, typer.Argument(help="The merchant's id.")]
IdsOption = Annotated[
    bool, typer.Option("--ids", help='Also list the user ids, in the summary line\'s "ids".')
]


@app.command(
    RESOLVE_FEEDBACK,
    help="Owner tool: resolve a feedback report, releasing its PDF pin. Audited as "
    "feedback_resolved. Exits 1 if no report has this id.",
)
def _resolve_feedback(
    feedback_id: FeedbackIdArgument,
    env_file: EnvFileOption = DEFAULT_ENV_FILE,
    dry_run: DryRunOption = False,
    batch_size: BatchSizeOption = DEFAULT_BATCH_SIZE,
) -> None:
    _run(resolve_feedback_job(feedback_id), CliOptions(env_file, dry_run, batch_size))


@app.command(
    CLEAR_MERCHANT_NAME,
    help="Owner tool: clear a merchant's published name and its name reports, so two users "
    "must report a name again. Audited as merchant_name_cleared. Exits 1 if the merchant is "
    "unknown or has no published name.",
)
def _clear_merchant_name(
    merchant_id: MerchantIdArgument,
    env_file: EnvFileOption = DEFAULT_ENV_FILE,
    dry_run: DryRunOption = False,
    batch_size: BatchSizeOption = DEFAULT_BATCH_SIZE,
) -> None:
    _run(clear_merchant_name_job(merchant_id), CliOptions(env_file, dry_run, batch_size))


@app.command(
    INACTIVITY_REPORT,
    help="Owner tool: count the live accounts inactive for 3 years (and list their ids with "
    "--ids). Changes nothing.",
)
def _inactivity_report(
    ids: IdsOption = False,
    env_file: EnvFileOption = DEFAULT_ENV_FILE,
    dry_run: DryRunOption = False,
    batch_size: BatchSizeOption = DEFAULT_BATCH_SIZE,
) -> None:
    _run(inactivity_report_job(list_ids=ids), CliOptions(env_file, dry_run, batch_size))


def main() -> None:
    """The ``fsa-jobs`` console script: JSON logs on stderr, then the typer app."""
    configure_logging()
    app()
