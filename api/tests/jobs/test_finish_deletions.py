"""`fsa-jobs finish-deletions`: account deletions tombstoned over an hour ago and still unfinished
are finished (spec 6.7), and the deletion ledger ends up holding their entry.

Every deletion here is a real `DELETE /v1/me` interrupted by the route's fault hook
(`fail_after`), at the test's frozen clock; the clock then moves past the hour and the job runs
against the real local stack as the jobs' login. Other tests' leftovers may be candidates too, so
each test looks only at its own users and at its own run's events.
"""

from __future__ import annotations

import io
import os
import uuid
from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from tests.api.account_support import (
    NO_FAULT,
    assert_account_deleted,
    assert_gone,
    auth_email,
    delete_me,
    deleted_events,
    ledger_time,
    populated_user,
)
from tests.api.support import assert_error
from tests.db_harness import AuthAdmin, Stack, TestUser, admin_rows
from tests.fake_clock import FakeClock, frozen_now
from tests.jobs.support import OpenJobContext, deleted_events_of_run, job_run_details
from tests.order_support import count_for_user
from tests.upload_support import Uploader

from app.config import Settings
from app.db.deletion import DELETION_STEPS, UNFINISHED_AFTER
from app.identity import AuthAdminError
from app.jobs import deletions
from app.jobs.deletions import FINISH_DELETIONS
from app.jobs.runner import JobSummary, Outcome, run_job
from app.storage import DeletionLedger

pytestmark = pytest.mark.db

# Just past the hour after which a tombstoned deletion counts as unfinished.
PAST_THE_HOUR = timedelta(hours=1, seconds=1)


def interrupted_deletion(
    client: TestClient, user: TestUser, fail_after: Callable[[str], None], step: str
) -> None:
    """`DELETE /v1/me` for `user` fails right after `step` (answering 500), as a crash would
    leave it; the fault is then switched off."""
    fail_after(step)
    assert_error(delete_me(client, user), 500, "internal_error")
    fail_after(NO_FAULT)


def tombstoned(stack: Stack, user: TestUser) -> bool:
    rows = admin_rows(
        stack, "select tombstoned_at is not null from public.profiles where id = %s", (user.id,)
    )
    return bool(rows and rows[0][0])


def run_finish_deletions(job_context: OpenJobContext, *, dry_run: bool = False) -> JobSummary:
    with job_context(FINISH_DELETIONS, dry_run=dry_run) as context:
        return run_job(context, FINISH_DELETIONS)


@pytest.mark.usefixtures("parsed_upload")
@pytest.mark.parametrize("step", DELETION_STEPS)
def test_finish_deletions_finishes_after_a_fault_at_each_step(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    ledger: DeletionLedger,
    clock: FakeClock,
    job_context: OpenJobContext,
    fail_after: Callable[[str], None],
    step: str,
) -> None:
    """Whatever step the route stopped after, the job leaves nothing of the account, marks its
    consent rows, writes no second `account_deleted` event, and the ledger holds the entry
    with the tombstone time."""
    user = populated_user(api_client, stack, uploader)
    tombstoned_at = frozen_now(clock)
    interrupted_deletion(api_client, user, fail_after, step)
    clock.advance(PAST_THE_HOUR)

    with job_context(FINISH_DELETIONS) as context:
        summary = run_job(context, FINISH_DELETIONS)

    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert_account_deleted(stack, stack_settings, user, user.email)
    assert ledger_time(ledger, user.id) == tombstoned_at
    if step != "auth_user":  # otherwise the route had finished: nothing was left for the job
        assert summary.counts["finished"] >= 1
        assert job_run_details(stack, context.run_id) == [
            {"command": "finish-deletions", "counts": summary.counts}
        ]
    # The route's tombstone wrote the one `account_deleted` event; the run (whose events carry its
    # id as their request id) wrote none.
    assert deleted_events_of_run(stack, context.run_id) == 0


def test_finish_deletions_leaves_a_deletion_younger_than_an_hour(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    job_context: OpenJobContext,
    fail_after: Callable[[str], None],
) -> None:
    """Tombstoned exactly an hour ago is not over an hour: the route may still be finishing it.
    A second later it is the job's."""
    user = uploader()
    frozen_now(clock)
    interrupted_deletion(api_client, user, fail_after, "tombstone")
    clock.advance(timedelta(hours=1))

    assert run_finish_deletions(job_context).outcome == Outcome.OK

    assert tombstoned(stack, user)
    assert auth_email(stack_settings, user) == user.email

    clock.advance(timedelta(seconds=1))
    assert run_finish_deletions(job_context).outcome == Outcome.OK

    assert_gone(stack, stack_settings, user)


def test_finish_deletions_counts_a_gone_auth_user_as_done(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    auth_admin: AuthAdmin,
    clock: FakeClock,
    job_context: OpenJobContext,
    fail_after: Callable[[str], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review Focus 3 (F12): `profiles.id` cascades from `auth.users`, so a candidate always has
    its Auth user when it is selected; here the user is deleted right after the candidates are
    read (another deletion finishing meanwhile). Auth then has no email, the tombstone step finds
    nothing to insert, and the item is done: no failure, and no second event."""
    user = uploader()
    frozen_now(clock)
    interrupted_deletion(api_client, user, fail_after, "tombstone")
    clock.advance(PAST_THE_HOUR)

    def auth_user_gone(point: str) -> None:
        assert point == "candidate"
        auth_admin.delete_user(user.id)

    monkeypatch.setattr(deletions, "inject_fault", auth_user_gone)
    summary = run_finish_deletions(job_context)

    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert summary.counts["finished"] >= 1
    assert summary.counts.get("failed", 0) == 0
    assert_gone(stack, stack_settings, user)
    assert deleted_events(stack, stack_settings, user) == 1


def test_finish_deletions_removes_a_dek_recreated_after_the_shred(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    job_context: OpenJobContext,
    fail_after: Callable[[str], None],
) -> None:
    """An upload that claimed before the tombstone may create the user's key after step 3
    (spec 7.11); the job's run of the steps removes it with the rest."""
    user = uploader()
    frozen_now(clock)
    interrupted_deletion(api_client, user, fail_after, "shred")
    admin_rows(
        stack,
        "insert into public.user_keys (user_id, wrapped_dek, master_key_id)"
        " values (%s, %s, 'test') returning user_id",
        (user.id, os.urandom(60)),
    )
    clock.advance(PAST_THE_HOUR)

    assert run_finish_deletions(job_context).outcome == Outcome.OK

    assert count_for_user(stack, "user_keys", user) == 0
    assert_gone(stack, stack_settings, user)


def test_finish_deletions_is_idempotent(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    ledger: DeletionLedger,
    clock: FakeClock,
    job_context: OpenJobContext,
    fail_after: Callable[[str], None],
) -> None:
    user = uploader()
    tombstoned_at = frozen_now(clock)
    interrupted_deletion(api_client, user, fail_after, "audit")
    clock.advance(PAST_THE_HOUR)

    first, second = run_finish_deletions(job_context), run_finish_deletions(job_context)

    assert (first.outcome, second.outcome) == (Outcome.OK, Outcome.OK)
    assert_gone(stack, stack_settings, user)
    assert deleted_events(stack, stack_settings, user) == 1
    assert ledger_time(ledger, user.id) == tombstoned_at


def test_finish_deletions_dry_run_changes_nothing(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    ledger: DeletionLedger,
    clock: FakeClock,
    job_context: OpenJobContext,
    fail_after: Callable[[str], None],
) -> None:
    user = uploader()
    tombstoned_at = frozen_now(clock)
    interrupted_deletion(api_client, user, fail_after, "tombstone")
    ledger.remove([user.id])  # so the dry run is seen not to write it either
    clock.advance(PAST_THE_HOUR)

    with job_context(FINISH_DELETIONS, dry_run=True) as context:
        summary = run_job(context, FINISH_DELETIONS)

    assert summary.outcome == Outcome.OK
    assert summary.counts["would_finish"] >= 1
    assert "finished" not in summary.counts
    assert tombstoned(stack, user)
    assert auth_email(stack_settings, user) == user.email
    assert ledger_time(ledger, user.id) is None
    assert job_run_details(stack, context.run_id) == []

    assert run_finish_deletions(job_context).outcome == Outcome.OK
    assert ledger_time(ledger, user.id) == tombstoned_at


def test_finish_deletions_counts_a_failed_item_and_goes_on(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    job_context: OpenJobContext,
    fail_after: Callable[[str], None],
    log_output: io.StringIO,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Auth refuses to answer for one account: that item counts `failed` (logged by class, never
    the email), the run exits 1, and the other account is still finished."""
    refused, finished = uploader(), uploader()
    frozen_now(clock)
    for user in (refused, finished):
        interrupted_deletion(api_client, user, fail_after, "tombstone")
    clock.advance(PAST_THE_HOUR)

    with job_context(FINISH_DELETIONS) as context:
        auth_admin = context.require_auth_admin()
        working_user_email = auth_admin.user_email

        def email_refused_for_one(user_id: uuid.UUID) -> str | None:
            if user_id == refused.id:
                raise AuthAdminError("get user", 503)
            return working_user_email(user_id)

        monkeypatch.setattr(auth_admin, "user_email", email_refused_for_one)
        summary = run_job(context, FINISH_DELETIONS)

    assert (summary.outcome, summary.exit_code) == (Outcome.PARTIAL, 1)
    assert summary.counts["failed"] >= 1
    assert summary.counts["finished"] >= 1
    assert tombstoned(stack, refused)
    assert_gone(stack, stack_settings, finished)
    logs = log_output.getvalue()
    assert "AuthAdminError" in logs
    for secret in (refused.email, finished.email, str(refused.id)):
        assert secret not in logs


def test_finish_deletions_selects_in_pages(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    job_context: OpenJobContext,
    fail_after: Callable[[str], None],
) -> None:
    """More candidates than one page holds (a page of 1 here): every page is handled."""
    users = [uploader() for _ in range(3)]
    frozen_now(clock)
    for user in users:
        interrupted_deletion(api_client, user, fail_after, "tombstone")
    clock.advance(PAST_THE_HOUR)

    with job_context(FINISH_DELETIONS, batch_size=1) as context:
        summary = run_job(context, FINISH_DELETIONS)

    assert summary.outcome == Outcome.OK
    assert summary.counts["finished"] >= len(users)
    for user in users:
        assert_gone(stack, stack_settings, user)


def test_the_unfinished_threshold_is_an_hour() -> None:
    assert timedelta(hours=1) == UNFINISHED_AFTER
