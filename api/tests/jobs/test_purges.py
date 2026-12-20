"""`fsa-jobs purge-failed` and `fsa-jobs purge-security-events` (spec 6.2 and 6.3): failed
upload rows go after 90 days, security events after a year, and a dry run only counts them.

Every test asserts on its own rows: other tests' leftovers may be purged too (F20). The clock
is frozen at the current instant, at or before the database's `now()`, so the security-events
purge measures from it (`least(p_now, now())`, F1).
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
from tests.jobs.commands import failed_upload, security_event
from tests.jobs.support import RunCli, job_run_count, job_run_details
from tests.upload_support import Uploader

from app.config import Settings
from app.db.retention import FAILED_INVOICE_AGE
from app.jobs.purges import PURGE_SECURITY_EVENTS
from app.jobs.runner import Outcome, open_job_context, run_job

pytestmark = pytest.mark.db

PURGE_FAILED = "purge-failed"
PURGE_EVENTS = "purge-security-events"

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
    """Which of `ids` are still rows of `table` (`invoices` or `security_events`)."""
    query = {
        "invoices": "select id from public.invoices where id = any(%s)",
        "security_events": "select id from public.security_events where id = any(%s)",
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


@pytest.mark.parametrize("command", [PURGE_FAILED, PURGE_EVENTS])
def test_purges_dry_run_change_nothing(
    stack: Stack,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
    make_event: MakeEvent,
    command: str,
) -> None:
    now = frozen_now(clock)
    if command == PURGE_FAILED:
        table, old = "invoices", failed_upload(stack, uploader(), now - timedelta(days=91))
    else:
        table, old = "security_events", make_event(now, "1 year 1 day")
    before = job_run_count(stack)

    result = run_cli(command, "--dry-run")

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["would_purge"] >= 1
    assert "purged" not in result.summary["counts"]
    assert remaining(stack, table, [old]) == {old}
    assert job_run_count(stack) == before


def test_purge_with_the_api_login_exits_2_and_deletes_nothing(
    stack: Stack,
    jobs_settings: Settings,
    clock: FakeClock,
    make_event: MakeEvent,
    log_output: io.StringIO,
) -> None:
    """Review Focus 2: the jobs pointed at the API's login (a member of fsa_api only). The
    security-events purge function is fsa_jobs's alone, so a real (not dry) run is refused:
    exit 2, the log names the error class only, and nothing is deleted.

    `purge-failed` is deliberately allowed under the API's role (F2): fsa_api may already
    delete invoice rows, so a missing grant cannot stop it. `purge-consent-audit` joins this
    test in Task 4."""
    old = make_event(frozen_now(clock), "1 year 1 day")
    api_settings = jobs_settings.model_copy(
        update={"database_url": SecretStr(stack.api_database_url)}
    )

    with open_job_context(
        api_settings, clock, PURGE_SECURITY_EVENTS, dry_run=False, batch_size=500
    ) as context:
        summary = run_job(context, PURGE_SECURITY_EVENTS)

    assert (summary.outcome, summary.exit_code) == (Outcome.CONFIG_ERROR, 2)
    [line] = [json.loads(line) for line in log_output.getvalue().splitlines()]
    assert (line["message"], line["error_type"]) == (
        "job configuration error",
        "InsufficientPrivilege",
    )
    assert "permission denied" not in log_output.getvalue()
    assert remaining(stack, "security_events", [old]) == {old}
    assert job_run_details(stack, context.run_id) == []
