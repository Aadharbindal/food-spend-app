"""`fsa-jobs replay-deletions` and `fsa-jobs purge-deletion-ledger` (spec 6.13): after a backup
restore, every account the deletion ledger names and the restore brought back is deleted again;
ledger entries older than the backup window plus 30 days are removed.

A restore is simulated the way it would look (ruling F13): an account is deleted through
`DELETE /v1/me` (which writes its ledger entry), then its Auth user is created again with the
same id (the Auth admin API's `id` field), then its profile row (as superuser), a `user_keys` row
and a blob. `make_user`'s teardown deletes the Auth user of that id, so it deletes the re-created
one too; `uploader`'s deletes the blob.

Both jobs list the whole shared ledger, which may hold other tests' entries meanwhile, so each
test looks only at its own ids and at its own run's events.
"""

from __future__ import annotations

import io
import json
import os
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from tests.api.account_support import (
    assert_gone,
    auth_email,
    delete_me,
    deleted_events,
    ledger_time,
    populated_user,
)
from tests.db_harness import AuthAdmin, Stack, TestUser, admin_rows
from tests.fake_clock import FakeClock, frozen_now
from tests.jobs.support import OpenJobContext, deleted_events_of_run, job_run_details
from tests.order_support import count_for_user
from tests.upload_support import Uploader, delete_blob, put_blob, stored_blobs

from app.config import Settings
from app.identity import AuthUser
from app.jobs.deletions import PURGE_DELETION_LEDGER, REPLAY_DELETIONS, ledger_retention
from app.jobs.runner import Job, JobSummary, Outcome, run_job
from app.storage import LEDGER_BUCKET, DeletionLedger, storage_path

pytestmark = pytest.mark.db


@pytest.fixture
def ledger_ids(ledger: DeletionLedger) -> Iterator[list[uuid.UUID]]:
    """Ids (of no account) the test records entries for; their entries are removed after."""
    ids: list[uuid.UUID] = []
    try:
        yield ids
    finally:
        if ids:
            ledger.remove(ids)


def run(job_context: OpenJobContext, job: Job, *, dry_run: bool = False) -> JobSummary:
    with job_context(job, dry_run=dry_run) as context:
        return run_job(context, job)


def deleted_through_the_route(client: TestClient, user: TestUser) -> None:
    response = delete_me(client, user)
    assert response.status_code == 204, response.text


def restored(stack: Stack, auth_admin: AuthAdmin, user: TestUser, now: datetime) -> TestUser:
    """Brings the deleted account of `user` back as a database restore would: the Auth user
    first (same id, a fresh email), then the profile row, a data key and a blob. Answers the
    restored user (its email is the new one)."""
    back = auth_admin.create_user(user_id=user.id)
    assert back.id == user.id
    admin_rows(stack, "insert into public.profiles (id) values (%s) returning id", (user.id,))
    admin_rows(
        stack,
        "insert into public.user_keys (user_id, wrapped_dek, master_key_id)"
        " values (%s, %s, 'test') returning user_id",
        (user.id, os.urandom(60)),
    )
    put_blob(stack, storage_path(user.id, uuid.uuid4(), now))
    return back


def profile_count(stack: Stack, user: TestUser) -> int:
    [(count,)] = admin_rows(stack, "select count(*) from public.profiles where id = %s", (user.id,))
    return count


# --- replay-deletions ----------------------------------------------------------------------


@pytest.mark.usefixtures("parsed_upload")
def test_replay_deletes_an_account_a_restore_brought_back(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    auth_admin: AuthAdmin,
    ledger: DeletionLedger,
    clock: FakeClock,
    job_context: OpenJobContext,
) -> None:
    """Nothing of the restored account is left, and the ledger keeps the first deletion's time
    (the replay's new tombstone never extends the entry's retention)."""
    user = populated_user(api_client, stack, uploader)
    deleted_at = frozen_now(clock)
    deleted_through_the_route(api_client, user)
    clock.advance(timedelta(days=2))  # the restore, and the replay, come later
    back = restored(stack, auth_admin, user, clock())
    assert stored_blobs(stack, user)

    with job_context(REPLAY_DELETIONS) as context:
        summary = run_job(context, REPLAY_DELETIONS)

    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert summary.counts["replayed"] >= 1
    assert_gone(stack, stack_settings, back)
    assert count_for_user(stack, "user_keys", back) == 0
    assert ledger_time(ledger, user.id) == deleted_at
    assert job_run_details(stack, context.run_id) == [
        {"command": "replay-deletions", "counts": summary.counts}
    ]
    # The replay's new tombstone wrote the restored account's `account_deleted` event under the
    # run's id, so it is found with the run's `job_run` event and log lines.
    assert deleted_events_of_run(stack, context.run_id) == 1


def test_replay_counts_a_still_deleted_account_as_already_gone(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    ledger: DeletionLedger,
    clock: FakeClock,
    job_context: OpenJobContext,
) -> None:
    """No restore: the account is still gone. The replay deletes nothing, writes no second
    `account_deleted` event and leaves the ledger entry alone."""
    user = uploader()
    deleted_at = frozen_now(clock)
    deleted_through_the_route(api_client, user)

    summary = run(job_context, REPLAY_DELETIONS)

    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert summary.counts["already_gone"] >= 1
    assert_gone(stack, stack_settings, user)
    assert deleted_events(stack, stack_settings, user) == 1
    assert ledger_time(ledger, user.id) == deleted_at


def test_replay_dry_run_changes_nothing(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    auth_admin: AuthAdmin,
    clock: FakeClock,
    job_context: OpenJobContext,
) -> None:
    user = uploader()
    frozen_now(clock)
    deleted_through_the_route(api_client, user)
    back = restored(stack, auth_admin, user, clock())
    blobs = stored_blobs(stack, user)

    with job_context(REPLAY_DELETIONS, dry_run=True) as context:
        summary = run_job(context, REPLAY_DELETIONS)

    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert summary.counts["would_replay"] >= 1
    assert "replayed" not in summary.counts
    assert auth_email(stack_settings, back) == back.email
    assert profile_count(stack, user) == 1
    assert count_for_user(stack, "user_keys", user) == 1
    assert stored_blobs(stack, user) == blobs
    assert job_run_details(stack, context.run_id) == []

    assert run(job_context, REPLAY_DELETIONS).outcome == Outcome.OK
    assert_gone(stack, stack_settings, back)


def test_replay_counts_an_entry_named_otherwise_failed_and_goes_on(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    auth_admin: AuthAdmin,
    clock: FakeClock,
    job_context: OpenJobContext,
    log_output: io.StringIO,
) -> None:
    """An object in the ledger not named for a user id (nothing this app writes) is counted
    `failed` (exit 1, so the operator looks) and logged by class only; it never stops the
    replay of the other entries."""
    user = uploader()
    frozen_now(clock)
    deleted_through_the_route(api_client, user)
    back = restored(stack, auth_admin, user, clock())
    stray = f"stray-{uuid.uuid4().hex}"
    put_blob(stack, stray, b"{}", bucket=LEDGER_BUCKET, content_type="application/json")
    try:
        summary = run(job_context, REPLAY_DELETIONS)
    finally:
        delete_blob(stack, stray, bucket=LEDGER_BUCKET)

    assert (summary.outcome, summary.exit_code) == (Outcome.PARTIAL, 1)
    assert summary.counts["failed"] >= 1
    assert summary.counts["replayed"] >= 1
    assert_gone(stack, stack_settings, back)
    logs = log_output.getvalue()
    assert "ValueError" in logs
    for secret in (stray, back.email, user.email):
        assert secret not in logs


def test_replay_counts_an_account_deleted_meanwhile_as_already_gone(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    auth_admin: AuthAdmin,
    clock: FakeClock,
    job_context: OpenJobContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The restored account's Auth user is deleted right after the job found it (another
    deletion finishing meanwhile): the tombstone step finds nothing to delete, so the item is
    `already_gone`, not `replayed` and not `failed`."""
    user = uploader()
    frozen_now(clock)
    deleted_through_the_route(api_client, user)
    back = restored(stack, auth_admin, user, clock())

    with job_context(REPLAY_DELETIONS) as context:
        job_auth = context.require_auth_admin()
        real_find_user = job_auth.find_user

        def found_then_deleted(user_id: uuid.UUID) -> AuthUser | None:
            found = real_find_user(user_id)
            if user_id == user.id:
                auth_admin.delete_user(user_id)
            return found

        monkeypatch.setattr(job_auth, "find_user", found_then_deleted)
        summary = run_job(context, REPLAY_DELETIONS)

    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert summary.counts["already_gone"] >= 1
    assert auth_email(stack_settings, back) is None
    assert profile_count(stack, user) == 0
    assert deleted_events(stack, stack_settings, back) == 0


def test_replay_and_purge_are_idempotent(
    stack: Stack,
    stack_settings: Settings,
    jobs_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    auth_admin: AuthAdmin,
    ledger: DeletionLedger,
    clock: FakeClock,
    job_context: OpenJobContext,
    ledger_ids: list[uuid.UUID],
) -> None:
    user = uploader()
    now = frozen_now(clock)
    deleted_through_the_route(api_client, user)
    back = restored(stack, auth_admin, user, now)
    expired = uuid.uuid4()
    ledger_ids.append(expired)
    ledger.record(expired, now - ledger_retention(jobs_settings) - timedelta(seconds=1))

    first, second = run(job_context, REPLAY_DELETIONS), run(job_context, REPLAY_DELETIONS)

    assert (first.outcome, second.outcome) == (Outcome.OK, Outcome.OK)
    assert first.counts["replayed"] >= 1
    assert_gone(stack, stack_settings, back)
    assert deleted_events(stack, stack_settings, back) == 1  # the replay's, for the new email
    assert ledger_time(ledger, user.id) == now

    first, second = (
        run(job_context, PURGE_DELETION_LEDGER),
        run(job_context, PURGE_DELETION_LEDGER),
    )

    assert (first.outcome, second.outcome) == (Outcome.OK, Outcome.OK)
    assert first.counts["removed"] >= 1
    assert ledger_time(ledger, expired) is None
    assert ledger_time(ledger, user.id) == now


# --- purge-deletion-ledger -----------------------------------------------------------------


def test_purge_deletion_ledger_boundary(
    stack: Stack,
    jobs_settings: Settings,
    ledger: DeletionLedger,
    clock: FakeClock,
    job_context: OpenJobContext,
    ledger_ids: list[uuid.UUID],
) -> None:
    """Exactly the backup window plus 30 days old is kept; a second older is removed."""
    now = frozen_now(clock)
    cutoff = now - timedelta(days=jobs_settings.backup_window_days + 30)
    at_boundary, past_it, young = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    ledger_ids.extend([at_boundary, past_it, young])
    ledger.record(at_boundary, cutoff)
    ledger.record(past_it, cutoff - timedelta(seconds=1))
    ledger.record(young, now)

    with job_context(PURGE_DELETION_LEDGER) as context:
        summary = run_job(context, PURGE_DELETION_LEDGER)

    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert summary.counts["removed"] >= 1
    assert summary.counts["kept"] >= 2
    assert ledger_time(ledger, at_boundary) == cutoff
    assert ledger_time(ledger, past_it) is None
    assert ledger_time(ledger, young) == now
    assert job_run_details(stack, context.run_id) == [
        {"command": "purge-deletion-ledger", "counts": summary.counts}
    ]


def test_purge_deletion_ledger_dry_run_changes_nothing(
    stack: Stack,
    jobs_settings: Settings,
    ledger: DeletionLedger,
    clock: FakeClock,
    job_context: OpenJobContext,
    ledger_ids: list[uuid.UUID],
) -> None:
    now = frozen_now(clock)
    expired = uuid.uuid4()
    ledger_ids.append(expired)
    deleted_at = now - ledger_retention(jobs_settings) - timedelta(days=1)
    ledger.record(expired, deleted_at)

    with job_context(PURGE_DELETION_LEDGER, dry_run=True) as context:
        summary = run_job(context, PURGE_DELETION_LEDGER)

    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert summary.counts["would_remove"] >= 1
    assert "removed" not in summary.counts
    assert ledger_time(ledger, expired) == deleted_at
    assert job_run_details(stack, context.run_id) == []


def test_purge_counts_an_unreadable_entry_failed_and_goes_on(
    stack: Stack,
    jobs_settings: Settings,
    ledger: DeletionLedger,
    clock: FakeClock,
    job_context: OpenJobContext,
    ledger_ids: list[uuid.UUID],
    log_output: io.StringIO,
) -> None:
    """An entry whose body is not a deletion time cannot be aged: it is counted `failed` (exit
    1), kept, and logged by class only; the other entries are still purged."""
    now = frozen_now(clock)
    unreadable, expired = uuid.uuid4(), uuid.uuid4()
    ledger_ids.extend([unreadable, expired])
    body = json.dumps({"deleted_at": "long ago"}).encode()
    put_blob(stack, str(unreadable), body, bucket=LEDGER_BUCKET, content_type="application/json")
    ledger.record(expired, now - ledger_retention(jobs_settings) - timedelta(days=1))

    summary = run(job_context, PURGE_DELETION_LEDGER)

    assert (summary.outcome, summary.exit_code) == (Outcome.PARTIAL, 1)
    assert summary.counts["failed"] >= 1
    assert summary.counts["removed"] >= 1
    assert str(unreadable) in ledger.names()
    assert ledger_time(ledger, expired) is None
    logs = log_output.getvalue()
    assert "StorageError" in logs
    assert str(unreadable) not in logs


@pytest.mark.parametrize("after", ["names", "entry"])
def test_purge_skips_an_entry_removed_meanwhile(
    jobs_settings: Settings,
    ledger: DeletionLedger,
    clock: FakeClock,
    job_context: OpenJobContext,
    ledger_ids: list[uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
    after: str,
) -> None:
    """Task 7 review Minor 1: an entry removed by another remover between the listing and its
    read (`names`), or between its read and its remove (`entry`), counts `already_gone`, not
    `failed` and not `removed`."""
    now = frozen_now(clock)
    vanishing = uuid.uuid4()
    ledger_ids.append(vanishing)
    ledger.record(vanishing, now - ledger_retention(jobs_settings) - timedelta(days=1))

    with job_context(PURGE_DELETION_LEDGER) as context:
        job_ledger = context.require_ledger()
        real = getattr(job_ledger, after)

        def then_removed(*args: str) -> object:
            answer = real(*args)
            if args in {(), (str(vanishing),)}:  # the listing, or this entry's read
                ledger.remove([vanishing])
            return answer

        monkeypatch.setattr(job_ledger, after, then_removed)
        summary = run_job(context, PURGE_DELETION_LEDGER)

    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert summary.counts["already_gone"] >= 1
    assert ledger_time(ledger, vanishing) is None


def test_the_ledger_retention_is_the_backup_window_plus_30_days(stack_settings: Settings) -> None:
    for days in (0, 7, 35):
        settings = stack_settings.model_copy(update={"backup_window_days": days})
        assert ledger_retention(settings) == timedelta(days=days + 30)
