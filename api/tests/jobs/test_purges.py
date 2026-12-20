"""`fsa-jobs purge-failed`, `purge-security-events` and `purge-consent-audit` (spec 6.2 to
6.4): failed upload rows go after 90 days, security events after a year, consent_audit rows 3
years after their last event, and a dry run only counts them.

Every test asserts on its own rows: other tests' leftovers may be purged too (F20). The clock
is frozen at the current instant, at or before the database's `now()`, so the purge functions
measure from it (`least(p_now, now())`, F1).

consent_audit rows cannot be deleted by a test (the table is append-only); the ones a test
leaves are young and go with a later purge.
"""

from __future__ import annotations

import hashlib
import io
import json
import uuid
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta

import pytest
from pydantic import SecretStr
from tests.db_harness import Stack, TestUser, admin_rows
from tests.fake_clock import FakeClock, frozen_now
from tests.jobs.commands import consent_audit_row, failed_upload, security_event
from tests.jobs.support import RunCli, job_run_count, job_run_details
from tests.upload_support import Uploader

from app.config import Settings
from app.db.retention import FAILED_INVOICE_AGE
from app.jobs.purges import PURGE_CONSENT_AUDIT, PURGE_SECURITY_EVENTS
from app.jobs.runner import Job, Outcome, open_job_context, run_job

pytestmark = pytest.mark.db

PURGE_FAILED = "purge-failed"
PURGE_EVENTS = "purge-security-events"
PURGE_CONSENT = "purge-consent-audit"

# `security_event(stack, now, age)` -> the new event's id; removed after the test.
type MakeEvent = Callable[[datetime, str], uuid.UUID]


@pytest.fixture
def make_event(stack: Stack) -> Iterator[MakeEvent]:
    """Seeds security events (no subject) and deletes the ones a test left behind."""
    made: list[uuid.UUID] = []

    def make(now: datetime, age: str) -> uuid.UUID:
        made.append(security_event(stack, now, age))
        return made[-1]

    yield make
    admin_rows(stack, "delete from public.security_events where id = any(%s) returning id", (made,))


def upload_row(stack: Stack, user: TestUser, status: str, uploaded_at: datetime) -> uuid.UUID:
    """A `processing` or `parsed` upload row (a parsed one without an order or snapshot)."""
    snapshot_status = "skipped_unplaced_line" if status == "parsed" else None
    [(invoice_id,)] = admin_rows(
        stack,
        "insert into public.invoices (user_id, sha256, status, snapshot_status, uploaded_at)"
        " values (%s, %s, %s::public.invoice_status, %s::public.snapshot_status, %s)"
        " returning id",
        (
            user.id,
            hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
            status,
            snapshot_status,
            uploaded_at,
        ),
    )
    return invoice_id


def remaining(stack: Stack, table: str, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Which of `ids` are still rows of `table` (`invoices`, `security_events` or
    `consent_audit`)."""
    query = {
        "invoices": "select id from public.invoices where id = any(%s)",
        "security_events": "select id from public.security_events where id = any(%s)",
        "consent_audit": "select id from public.consent_audit where id = any(%s)",
    }[table]
    return {row_id for (row_id,) in admin_rows(stack, query, (ids,))}


def test_purge_failed_boundary(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    user = uploader()
    cutoff = frozen_now(clock) - FAILED_INVOICE_AGE
    old = failed_upload(stack, user, cutoff - timedelta(seconds=1))
    at = failed_upload(stack, user, cutoff)
    young = failed_upload(stack, user, cutoff + timedelta(seconds=1))
    before = job_run_count(stack)

    result = run_cli(PURGE_FAILED)

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["purged"] >= 1
    assert remaining(stack, "invoices", [old, at, young]) == {at, young}
    assert job_run_count(stack) == before + 1


def test_purge_failed_never_touches_parsed_or_processing_rows(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    user = uploader()
    year_ago = frozen_now(clock) - timedelta(days=365)
    rows = [upload_row(stack, user, status, year_ago) for status in ("processing", "parsed")]

    result = run_cli(PURGE_FAILED)

    assert result.exit_code == 0
    assert remaining(stack, "invoices", rows) == set(rows)


def test_purge_failed_loops_batches_until_a_short_one(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    user = uploader()
    old = frozen_now(clock) - FAILED_INVOICE_AGE - timedelta(days=1)
    rows = [failed_upload(stack, user, old) for _ in range(3)]

    result = run_cli(PURGE_FAILED, "--batch-size", "1")

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["purged"] >= 3
    assert remaining(stack, "invoices", rows) == set()


def test_purge_failed_is_idempotent(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    user = uploader()
    old = failed_upload(stack, user, frozen_now(clock) - FAILED_INVOICE_AGE - timedelta(days=1))
    before = job_run_count(stack)

    first = run_cli(PURGE_FAILED)
    second = run_cli(PURGE_FAILED)

    assert first.summary["counts"]["purged"] >= 1
    assert (second.exit_code, second.summary["outcome"]) == (0, "ok")
    assert second.summary["counts"] == {"purged": 0}
    assert job_run_count(stack) == before + 1  # the first run's only
    assert remaining(stack, "invoices", [old]) == set()


def test_purge_security_events_boundary(
    stack: Stack, clock: FakeClock, run_cli: RunCli, make_event: MakeEvent
) -> None:
    now = frozen_now(clock)
    old = make_event(now, "1 year 1 second")
    at = make_event(now, "1 year")
    young = make_event(now, "1 year -1 second")
    before = job_run_count(stack)

    result = run_cli(PURGE_EVENTS)

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["purged"] >= 1
    assert remaining(stack, "security_events", [old, at, young]) == {at, young}
    assert job_run_count(stack) == before + 1


def test_purge_security_events_is_idempotent(
    stack: Stack, clock: FakeClock, run_cli: RunCli, make_event: MakeEvent
) -> None:
    old = make_event(frozen_now(clock), "1 year 1 day")

    first = run_cli(PURGE_EVENTS)
    before = job_run_count(stack)
    second = run_cli(PURGE_EVENTS)

    assert first.summary["counts"]["purged"] >= 1
    assert (second.exit_code, second.summary["outcome"]) == (0, "ok")
    assert second.summary["counts"] == {"purged": 0}
    assert job_run_count(stack) == before
    assert remaining(stack, "security_events", [old]) == set()


def test_purge_consent_audit_boundary(stack: Stack, clock: FakeClock, run_cli: RunCli) -> None:
    """The age runs from the row's last event: granted, withdrawn or account deleted, whichever
    is latest. A row exactly 3 years past it is kept."""
    now = frozen_now(clock)
    old, kept = "3 years 1 second", "3 years -1 second"
    gone = [
        consent_audit_row(stack, now, old),
        consent_audit_row(stack, now, "5 years", withdrawn_age=old),
        consent_audit_row(stack, now, "5 years", "4 years", deleted_age=old),
    ]
    stay = [
        consent_audit_row(stack, now, "3 years"),
        consent_audit_row(stack, now, kept),
        consent_audit_row(stack, now, "5 years", withdrawn_age=kept),
        consent_audit_row(stack, now, "5 years", "4 years", deleted_age=kept),
        consent_audit_row(stack, now, "5 years", deleted_age=kept),
    ]
    before = job_run_count(stack)

    result = run_cli(PURGE_CONSENT)

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["purged"] >= len(gone)
    assert remaining(stack, "consent_audit", gone + stay) == set(stay)
    assert job_run_count(stack) == before + 1


def test_purge_consent_audit_is_idempotent(stack: Stack, clock: FakeClock, run_cli: RunCli) -> None:
    old = consent_audit_row(stack, frozen_now(clock), "5 years", deleted_age="3 years 1 day")

    first = run_cli(PURGE_CONSENT)
    before = job_run_count(stack)
    second = run_cli(PURGE_CONSENT)

    assert first.summary["counts"]["purged"] >= 1
    assert (second.exit_code, second.summary["outcome"]) == (0, "ok")
    assert second.summary["counts"] == {"purged": 0}
    assert job_run_count(stack) == before
    assert remaining(stack, "consent_audit", [old]) == set()


def seed_old_row(
    command: str, stack: Stack, uploader: Uploader, make_event: MakeEvent, now: datetime
) -> tuple[str, uuid.UUID]:
    """A row `command` purges: its table and id."""
    if command == PURGE_FAILED:
        return "invoices", failed_upload(stack, uploader(), now - timedelta(days=91))
    if command == PURGE_EVENTS:
        return "security_events", make_event(now, "1 year 1 day")
    return "consent_audit", consent_audit_row(stack, now, "3 years 1 day")


@pytest.mark.parametrize("command", [PURGE_FAILED, PURGE_EVENTS, PURGE_CONSENT])
def test_purges_dry_run_change_nothing(
    stack: Stack,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
    make_event: MakeEvent,
    command: str,
) -> None:
    table, old = seed_old_row(command, stack, uploader, make_event, frozen_now(clock))
    before = job_run_count(stack)

    result = run_cli(command, "--dry-run")

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["would_purge"] >= 1
    assert "purged" not in result.summary["counts"]
    assert remaining(stack, table, [old]) == {old}
    assert job_run_count(stack) == before


@pytest.mark.parametrize("command", [PURGE_EVENTS, PURGE_CONSENT])
def test_purge_function_dry_run_counts_what_a_run_purges(
    stack: Stack,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
    make_event: MakeEvent,
    command: str,
) -> None:
    """A dry run calls the purge function and rolls it back, so its count is the function's
    own: the same rows, counted by the same predicate as the run that follows."""
    table, old = seed_old_row(command, stack, uploader, make_event, frozen_now(clock))

    dry = run_cli(command, "--dry-run")
    assert remaining(stack, table, [old]) == {old}
    real = run_cli(command)

    assert dry.summary["counts"]["would_purge"] >= 1
    assert dry.summary["counts"]["would_purge"] == real.summary["counts"]["purged"]
    assert remaining(stack, table, [old]) == set()


@pytest.mark.parametrize(
    "job",
    [PURGE_SECURITY_EVENTS, PURGE_CONSENT_AUDIT],
    ids=[PURGE_SECURITY_EVENTS.command, PURGE_CONSENT_AUDIT.command],
)
@pytest.mark.parametrize("dry_run", [False, True], ids=["run", "dry-run"])
def test_purge_with_the_api_login_exits_2_and_deletes_nothing(
    stack: Stack,
    uploader: Uploader,
    jobs_settings: Settings,
    clock: FakeClock,
    make_event: MakeEvent,
    log_output: io.StringIO,
    job: Job,
    dry_run: bool,
) -> None:
    """Review Focus 2: the jobs pointed at the API's login (a member of fsa_api only). The
    purge functions are fsa_jobs's alone, so a run is refused: exit 2, the log names the error
    class only, and nothing is deleted. A dry run calls the function too (then rolls back), so it
    is refused the same way.

    `purge-failed` is deliberately allowed under the API's role (F2): fsa_api may already
    delete invoice rows, so a missing grant cannot stop it."""
    table, old = seed_old_row(job.command, stack, uploader, make_event, frozen_now(clock))
    api_settings = jobs_settings.model_copy(
        update={"database_url": SecretStr(stack.api_database_url)}
    )

    with open_job_context(api_settings, clock, job, dry_run=dry_run, batch_size=500) as context:
        summary = run_job(context, job)

    assert (summary.outcome, summary.exit_code) == (Outcome.CONFIG_ERROR, 2)
    [line] = [json.loads(line) for line in log_output.getvalue().splitlines()]
    assert (line["message"], line["error_type"]) == (
        "job configuration error",
        "InsufficientPrivilege",
    )
    assert "permission denied" not in log_output.getvalue()
    assert remaining(stack, table, [old]) == {old}
    assert job_run_details(stack, context.run_id) == []
