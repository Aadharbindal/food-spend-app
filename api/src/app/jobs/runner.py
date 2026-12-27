"""The shared runner every ``fsa-jobs`` command goes through (spec 5.4, the run rules).

A job is a ``Job``: its command name, a ``work(context, counts)`` function, and which of its
counts are changes and which are failures. ``run_job`` then:

- takes the command's session advisory lock, ``pg_try_advisory_lock(hashtext('fsa-jobs:<cmd>'))``,
  on a connection of its own opened outside the pool (the one non-pooled connection: a pooled
  one would be held for the whole run, across Storage and Auth calls, and take a pool slot). If
  another run holds the lock, this run does nothing and is ``already_running`` (exit 0: a
  scheduler overlap is not an error). Closing the connection releases the lock.
- runs the work, which adds to ``counts`` (``Counter``) as it goes, and times it;
- classifies the run from the job's declarations, never from the names of the counts: any
  declared failure count above 0 makes it ``partial`` (exit 1); a
  ``psycopg.errors.InsufficientPrivilege`` (a missing grant, for example the jobs pointed at the
  API's login) makes it ``config_error`` (exit 2); any other error escaping the work makes it
  ``error`` (exit 1). Errors are logged by class (and SQLSTATE, and where they happened), never
  by message: a message can quote user data;
- writes one ``job_run`` security event, ``details = {"command", "counts"}``, when a declared
  change count is above 0 and the run was not a dry run (even when the run then failed: what
  it changed is audited; if that write fails too, its error is logged and the work's error
  still decides the outcome);
- prints exactly one JSON summary line on stdout, ``{"command", "outcome", "counts",
  "seconds"}``, plus ``"ids"`` for a report that lists ids (``JobContext.listed_ids``).

Each run has a ``run_id`` (a UUID). It is the ``request_id`` of the run's log lines and of the
security events it writes, so they can be found together.

Per-item work goes through ``for_each_item``: an item that raises is counted ``failed`` and the
job moves on, except for ``InsufficientPrivilege``, which stops the run as a configuration error.
Each item opens its own short transaction (``read_committed_transaction``) on a pooled
connection and returns it before any Storage, Auth or sandbox call.
"""

from __future__ import annotations

import json
import logging
import sys
import time
import uuid
from collections import Counter
from collections.abc import Callable, Generator, Iterable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Final

import psycopg
from psycopg.errors import InsufficientPrivilege

from app.config import Settings
from app.config.clock import Clock
from app.config.logging import error_fields, request_id_var, stack_summary
from app.db.pool import (
    CONNECT_TIMEOUT_SECONDS,
    Conn,
    Pool,
    open_pool,
    read_committed_transaction,
)
from app.db.security_events import record_security_event
from app.identity import AuthAdminClient, open_auth_admin
from app.storage import DeletionLedger, InvoiceStore, open_deletion_ledger, open_invoice_store

__all__ = [
    "ALREADY_GONE",
    "DEFAULT_BATCH_SIZE",
    "PURGED",
    "SKIPPED_TOMBSTONED",
    "REMOVED",
    "WOULD_PURGE",
    "WOULD_REMOVE",
    "DatabaseClock",
    "FAILED",
    "JOB_RUN_EVENT",
    "Job",
    "JobContext",
    "JobSummary",
    "Outcome",
    "Work",
    "for_each_item",
    "in_transaction",
    "keyset_pages",
    "lock_name",
    "open_job_context",
    "print_summary",
    "report_config_error",
    "report_run_error",
    "run_job",
    "seconds_since",
]

logger = logging.getLogger(__name__)

JOB_RUN_EVENT: Final = "job_run"
# The count of items that raised (``for_each_item``); every job's default failure count.
FAILED: Final = "failed"
# Count names more than one job uses, defined here so no job imports another job's module.
# Nothing left to do for the item: it (or its account, or its ledger entry) is gone already.
ALREADY_GONE: Final = "already_gone"
# The item's account is being deleted: ``finish-deletions`` owns it.
SKIPPED_TOMBSTONED: Final = "skipped_tombstoned"
PURGED: Final = "purged"
REMOVED: Final = "removed"
WOULD_REMOVE: Final = "would_remove"
WOULD_PURGE: Final = "would_purge"
# Candidates a job selects per batch (``--batch-size``, at least 1).
DEFAULT_BATCH_SIZE: Final = 500
_LOCK_PREFIX: Final = "fsa-jobs:"
_TRY_LOCK = "select pg_try_advisory_lock(hashtext(%s))"
_DATABASE_NOW = "select now()"


class Outcome(StrEnum):
    OK = "ok"
    PARTIAL = "partial"
    ALREADY_RUNNING = "already_running"
    CONFIG_ERROR = "config_error"
    # An error escaped the work outside any item (for example the candidate query failed).
    ERROR = "error"


_EXIT_CODES: Final = {
    Outcome.OK: 0,
    Outcome.ALREADY_RUNNING: 0,
    Outcome.PARTIAL: 1,
    Outcome.ERROR: 1,
    Outcome.CONFIG_ERROR: 2,
}


@dataclass
class JobContext:
    """What a job's work runs with. ``clock`` is the one "now" of the run (``FakeClock`` in
    tests). ``store``, ``ledger`` and ``auth_admin`` are opened only for a job that declares it
    uses them (``Job.uses_store``, ``Job.uses_ledger``, ``Job.uses_auth_admin``); otherwise they
    are None."""

    settings: Settings
    pool: Pool
    clock: Clock
    dry_run: bool
    batch_size: int
    store: InvoiceStore | None = None
    auth_admin: AuthAdminClient | None = None
    ledger: DeletionLedger | None = None
    run_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    # Ids a report-only job lists in its summary line (`inactivity-report --ids`); None for
    # every other job, whose summary has no "ids".
    listed_ids: list[uuid.UUID] | None = None

    def require_store(self) -> InvoiceStore:
        """The invoice store; a ``RuntimeError`` if the job did not declare ``uses_store``."""
        return _declared(self.store, "uses_store")

    def require_auth_admin(self) -> AuthAdminClient:
        """The Auth admin client; a ``RuntimeError`` if the job did not declare
        ``uses_auth_admin``."""
        return _declared(self.auth_admin, "uses_auth_admin")

    def require_ledger(self) -> DeletionLedger:
        """The deletion ledger; a ``RuntimeError`` if the job did not declare ``uses_ledger``."""
        return _declared(self.ledger, "uses_ledger")


def _declared[T](service: T | None, declaration: str) -> T:
    """``service``, which the context opened because the job declared ``declaration``."""
    if service is None:
        raise RuntimeError(f"this job did not declare {declaration}")
    return service


type Work = Callable[[JobContext, Counter[str]], None]


@dataclass(frozen=True)
class Job:
    """One command. ``changes`` are the counts that mean data changed (a run with any above 0
    is audited as ``job_run``, unless a dry run); ``failures`` are the counts that make the run
    ``partial`` (exit 1). Any other count (``kept_*``, ``would_*``, ``skipped_*`` ...) is only
    reported."""

    command: str
    work: Work
    changes: frozenset[str]
    failures: frozenset[str] = frozenset({FAILED})
    uses_store: bool = False
    uses_auth_admin: bool = False
    uses_ledger: bool = False


@dataclass(frozen=True)
class JobSummary:
    """The run's result, printed as one JSON line (``line``)."""

    command: str
    outcome: Outcome
    counts: dict[str, int]
    seconds: float
    ids: list[str] | None = None

    @property
    def exit_code(self) -> int:
        """0 when every item succeeded, nothing was to do or another run holds the lock; 1 when
        an item (or the run) failed; 2 on a configuration or permission error."""
        return _EXIT_CODES[self.outcome]

    def line(self) -> str:
        """The summary object; "ids" only when the job listed ids (F18)."""
        listed = {} if self.ids is None else {"ids": self.ids}
        return json.dumps(
            {
                "command": self.command,
                "outcome": self.outcome.value,
                "counts": self.counts,
                "seconds": self.seconds,
                **listed,
            }
        )


def lock_name(command: str) -> str:
    """The text whose ``hashtext`` keys the command's advisory lock."""
    return f"{_LOCK_PREFIX}{command}"


@contextmanager
def open_job_context(
    settings: Settings, clock: Clock | None, job: Job, *, dry_run: bool, batch_size: int
) -> Generator[JobContext]:
    """A ``JobContext`` for ``job``: the pool on ``settings.database_url`` and the services the
    job declares, all closed with the block.

    ``clock`` None (production) is the database's clock (spec 6: "now" is the database's), a
    ``DatabaseClock``: ``run_job`` reads its ``now()`` once, right after taking the lock, and
    that is the run's one "now". Tests pass a ``FakeClock`` instead."""
    with ExitStack() as services, open_pool(settings) as pool:
        if clock is None:
            clock = DatabaseClock(pool)
        store = services.enter_context(open_invoice_store(settings)) if job.uses_store else None
        auth_admin = (
            services.enter_context(open_auth_admin(settings)) if job.uses_auth_admin else None
        )
        ledger = services.enter_context(open_deletion_ledger(settings)) if job.uses_ledger else None
        yield JobContext(settings, pool, clock, dry_run, batch_size, store, auth_admin, ledger)


class DatabaseClock:
    """The database's ``now()``, read on the first call and answered again on every later one:
    a run's one "now". Nothing is read until that first call, which ``run_job`` makes inside
    its error handling, so a database it cannot reach ends the run as ``error`` (exit 1, one
    summary line), not as a traceback."""

    def __init__(self, pool: Pool) -> None:
        self._pool = pool
        self._now: datetime | None = None

    def __call__(self) -> datetime:
        now = self._now
        if now is None:
            with self._pool.connection() as conn:
                [(now,)] = conn.execute(_DATABASE_NOW).fetchall()
            self._now = now
        return now


def run_job(context: JobContext, job: Job) -> JobSummary:
    """Runs ``job`` under its advisory lock, audits it and prints its summary line (see the
    module docstring)."""
    counts: Counter[str] = Counter()
    started = time.perf_counter()
    token = request_id_var.set(context.run_id)
    try:
        outcome = _run_locked(context, job, counts)
    finally:
        request_id_var.reset(token)
    ids = None if context.listed_ids is None else [str(listed) for listed in context.listed_ids]
    summary = JobSummary(
        job.command, outcome, dict(sorted(counts.items())), seconds_since(started), ids
    )
    print_summary(summary)
    return summary


def report_config_error(command: str, error: Exception) -> JobSummary:
    """For a run refused before it could start (its settings did not load): logs the error's
    class only and prints the ``config_error`` summary line."""
    logger.error("job configuration error", extra={"fields": error_fields(error)})
    return _summary_without_run(command, Outcome.CONFIG_ERROR)


def report_run_error(command: str, error: Exception) -> JobSummary:
    """For an error that escaped ``run_job`` (for example a service that did not open): logs its
    class and place, never its message, and prints the ``error`` summary line."""
    _log_failure(error)
    return _summary_without_run(command, Outcome.ERROR)


def _summary_without_run(command: str, outcome: Outcome) -> JobSummary:
    summary = JobSummary(command, outcome, {}, 0.0)
    print_summary(summary)
    return summary


def _log_failure(error: Exception) -> None:
    fields = {**error_fields(error), "stack": stack_summary(error)}
    logger.error("job failed", extra={"fields": fields})


def for_each_item[T](items: Iterable[T], handle: Callable[[T], str], counts: Counter[str]) -> None:
    """Handles each item in turn and counts what ``handle`` returns (the item's outcome, one of
    the job's count names). An item that raises is counted ``FAILED`` and logged by error class,
    and the next item is handled; an ``InsufficientPrivilege`` is raised on, so ``run_job``
    ends the run as a configuration error rather than failing every item."""
    for item in items:
        try:
            outcome = handle(item)
        except InsufficientPrivilege:
            raise
        except Exception as error:  # counted and logged by class; the job moves on
            counts[FAILED] += 1
            logger.warning("job item failed", extra={"fields": error_fields(error)})
        else:
            counts[outcome] += 1


def keyset_pages[T](
    context: JobContext,
    fetch: Callable[[Conn, int, uuid.UUID | None], list[T]],
    key: Callable[[T], uuid.UUID],
) -> Iterator[list[T]]:
    """A job's candidates in pages of ``batch_size``: ``fetch(conn, limit, after)`` returns up to
    ``limit`` of them in ``key`` order, from after the key ``after`` (None: from the first).
    Each page is read on a pooled connection that goes back to the pool before the page is
    handled. Keyset pages: a candidate the job skips or fails stays a candidate, and must not
    be read again in this run (as paging by offset or "until none are left" would)."""
    after: uuid.UUID | None = None
    while True:
        with context.pool.connection() as conn:
            page = fetch(conn, context.batch_size, after)
        if page:
            yield page
        if len(page) < context.batch_size:
            return
        after = key(page[-1])


def in_transaction[T](
    context: JobContext, statement: Callable[[Conn], T], *, roll_back: bool = False
) -> T:
    """Runs ``statement`` in a short READ COMMITTED transaction of its own on a pooled
    connection, returned to the pool when the transaction ends. The transaction commits, or with
    ``roll_back`` (a dry run that runs the real statements to count them) is rolled back."""
    with context.pool.connection() as conn:
        with read_committed_transaction(conn):
            result = statement(conn)
            if roll_back:
                # Ends the transaction block quietly, undoing the statement.
                raise psycopg.Rollback
        return result


def _run_locked(context: JobContext, job: Job, counts: Counter[str]) -> Outcome:
    try:
        with _advisory_lock(context.settings, job.command) as held:
            if not held:
                return Outcome.ALREADY_RUNNING
            context.clock()  # fixes the run's "now" (a DatabaseClock reads it here)
            try:
                job.work(context, counts)
            except Exception:
                # What the run changed before it failed is still audited, but a failing audit
                # write must not replace the work's own error, which decides the outcome.
                _record_run_keeping_the_error(context, job, counts)
                raise
            _record_run(context, job, counts)
    except InsufficientPrivilege as error:
        logger.error("job configuration error", extra={"fields": error_fields(error)})
        return Outcome.CONFIG_ERROR
    except Exception as error:  # logged by class and place, never by message
        _log_failure(error)
        return Outcome.ERROR
    failed = any(counts[name] > 0 for name in job.failures)
    return Outcome.PARTIAL if failed else Outcome.OK


@contextmanager
def _advisory_lock(settings: Settings, command: str) -> Generator[bool]:
    """Whether this session got the command's lock, held for the block on a connection of its
    own (outside the pool). Closing the connection releases the lock."""
    with psycopg.connect(
        settings.database_url.get_secret_value(),
        autocommit=True,
        connect_timeout=CONNECT_TIMEOUT_SECONDS,
    ) as conn:
        [(held,)] = conn.execute(_TRY_LOCK, (lock_name(command),)).fetchall()
        yield bool(held)


def _record_run(context: JobContext, job: Job, counts: Counter[str]) -> None:
    """The ``job_run`` event, if the run changed data and was not a dry run."""
    if context.dry_run or not any(counts[name] > 0 for name in job.changes):
        return
    details = {"command": job.command, "counts": dict(sorted(counts.items()))}
    record_security_event(context.pool, JOB_RUN_EVENT, context.run_id, details=details)


def _record_run_keeping_the_error(context: JobContext, job: Job, counts: Counter[str]) -> None:
    """``_record_run`` after the work failed: an error writing the event is logged by class and
    dropped, so the work's error is the one the run reports."""
    try:
        _record_run(context, job, counts)
    except Exception as error:  # logged by class; the work's error is raised on
        logger.error("job run event not recorded", extra={"fields": error_fields(error)})


def seconds_since(started: float) -> float:
    return round(time.perf_counter() - started, 3)


def print_summary(summary: JobSummary) -> None:
    """The run's one line on stdout."""
    sys.stdout.write(summary.line() + "\n")
    sys.stdout.flush()
