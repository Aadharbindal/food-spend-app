"""`fsa-jobs sweep-orphans` (spec 6.5): a blob is deleted only when no invoice row names it and
its attempt time (or, failing that, its creation time) is more than `stale_processing_seconds`
old, the age that spares an upload still between its put and its ingest commit. A name of
another shape is reported and never deleted.

Blobs are either real uploads or put straight into the local bucket at a chosen attempt time.
The sweep acts on the whole bucket, so every test asserts on its own objects only (F20).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.api.support import assert_error
from tests.db_harness import LOCK_WAIT_SECONDS, Stack, TestUser, admin_rows
from tests.fake_clock import FakeClock, frozen_now
from tests.jobs.support import OpenJobContext, RunCli, job_run_details
from tests.upload_support import (
    Uploader,
    backdate_blob,
    blob_created_at,
    blob_exists,
    delete_blob,
    fault_at,
    put_blob,
    stall_upload_at,
    store_of,
    stored_blobs,
    upload,
    uploaded,
)

from app.config import Settings
from app.jobs import sweep_orphans
from app.jobs.runner import Outcome, run_job
from app.jobs.sweep_orphans import SWEEP_ORPHANS
from app.storage import ListedObject, StorageError, attempt_time, storage_path
from app.storage import store as storage_store

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("parsed_upload")]

COMMAND = "sweep-orphans"


def stale(settings: Settings) -> timedelta:
    return timedelta(seconds=settings.stale_processing_seconds)


def orphan(stack: Stack, user: TestUser, claimed_at: datetime) -> str:
    """A blob no row names, at an upload attempt's path claimed at `claimed_at`, which Storage
    created at that time too (an attempt whose put followed its claim at once)."""
    path = fresh_orphan(stack, user, claimed_at)
    backdate_blob(stack, path, claimed_at)
    return path


def fresh_orphan(stack: Stack, user: TestUser, claimed_at: datetime) -> str:
    """A blob no row names, at an attempt's path claimed at `claimed_at`, created just now."""
    path = storage_path(user.id, uuid.uuid4(), claimed_at)
    put_blob(stack, path)
    return path


def storage_path_of(stack: Stack, invoice_id: uuid.UUID) -> str | None:
    [(path,)] = admin_rows(
        stack, "select storage_path from public.invoices where id = %s", (invoice_id,)
    )
    return path


def test_sweep_spares_a_blob_of_an_upload_stalled_after_put(
    stack: Stack,
    jobs_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Between its put and its ingest commit no row names the upload's blob: only its age
    spares it. A second short of `stale_processing_seconds` it is kept, and the upload, once
    released, succeeds with its blob."""
    now = frozen_now(clock)
    user = uploader()
    reached, release = stall_upload_at(monkeypatch, "after_put")
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(upload, api_client, user)
            assert reached.wait(LOCK_WAIT_SECONDS)
            [path] = stored_blobs(stack, user)
            assert attempt_time(path) == now
            clock.freeze(now + stale(jobs_settings) - timedelta(seconds=1))

            result = run_cli(COMMAND)

            assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
            assert result.summary["counts"]["kept_young"] >= 1
            assert stored_blobs(stack, user) == [path]
            release.set()
            response = pending.result()
    finally:
        release.set()

    assert response.status_code == 201
    assert storage_path_of(stack, uuid.UUID(response.json()["invoice_id"])) == path
    assert stored_blobs(stack, user) == [path]


def test_sweep_deletes_an_old_unnamed_blob(
    stack: Stack,
    jobs_settings: Settings,
    uploader: Uploader,
    clock: FakeClock,
    job_context: OpenJobContext,
) -> None:
    """Older than `stale_processing_seconds`: deleted. Exactly that old: kept. The run is
    audited."""
    now = frozen_now(clock)
    user = uploader()
    old = orphan(stack, user, now - stale(jobs_settings) - timedelta(microseconds=1))
    boundary = orphan(stack, user, now - stale(jobs_settings))

    with job_context(SWEEP_ORPHANS) as context:
        summary = run_job(context, SWEEP_ORPHANS)

    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert summary.counts["deleted"] >= 1
    assert summary.counts["kept_young"] >= 1
    assert not blob_exists(stack, old)
    assert stored_blobs(stack, user) == [boundary]
    assert job_run_details(stack, context.run_id) == [
        {"command": COMMAND, "counts": summary.counts}
    ]


def test_sweep_keeps_a_named_blob_whatever_its_age(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    now = frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)
    path = storage_path_of(stack, invoice_id)
    assert path is not None
    clock.freeze(now + timedelta(days=3650))

    result = run_cli(COMMAND)

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["kept_named"] >= 1
    assert stored_blobs(stack, user) == [path]
    assert storage_path_of(stack, invoice_id) == path


def test_sweep_takes_a_blob_left_by_a_failed_best_effort_delete(
    stack: Stack,
    jobs_settings: Settings,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The upload fails after its put and its recovery cannot delete the blob: the row is
    failed, names nothing, and the blob is left. Once old enough, the sweep takes it."""
    frozen_now(clock)
    user = uploader()
    fault_at(monkeypatch, "after_put")

    def failing_delete(_path: str) -> None:
        raise StorageError("delete", 503, "SlowDown")

    monkeypatch.setattr(store_of(api_app), "delete", failing_delete)
    assert_error(upload(api_client, user), 500, "internal_error")
    [left] = stored_blobs(stack, user)
    # Its age runs from its put (Storage's created_at), the later of its two times.
    clock.freeze(blob_created_at(stack, left) + stale(jobs_settings) + timedelta(seconds=1))

    result = run_cli(COMMAND)

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert not blob_exists(stack, left)
    rows = admin_rows(
        stack,
        "select status::text, storage_path from public.invoices where user_id = %s",
        (user.id,),
    )
    assert rows == [("failed", None)]


def test_sweep_takes_a_blob_put_after_a_prefix_delete(
    stack: Stack,
    jobs_settings: Settings,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
    job_context: OpenJobContext,
) -> None:
    """An account deletion's prefix delete ran, then an attempt claimed before it put its blob
    late. No row names that blob, so once old enough the sweep takes it."""
    now = frozen_now(clock)
    user = uploader()
    orphan(stack, user, now - timedelta(days=1))
    with job_context(SWEEP_ORPHANS) as context:
        assert context.require_store().delete_user_prefix(user.id) == 1
    late = orphan(stack, user, now - stale(jobs_settings) - timedelta(seconds=1))

    result = run_cli(COMMAND)

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert not blob_exists(stack, late)
    assert stored_blobs(stack, user) == []


def test_sweep_never_deletes_a_name_of_unknown_shape(
    stack: Stack, clock: FakeClock, run_cli: RunCli
) -> None:
    """A name no upload builds is reported (`skipped_unknown_shape`), however old the run's
    clock makes it."""
    now = frozen_now(clock)
    stray = f"stray-{uuid.uuid4()}/notes"
    put_blob(stack, stray)
    try:
        clock.freeze(now + timedelta(days=3650))

        result = run_cli(COMMAND)

        assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
        assert result.summary["counts"]["skipped_unknown_shape"] >= 1
        assert blob_exists(stack, stray)
    finally:
        delete_blob(stack, stray)


def test_sweep_keeps_a_fresh_blob_whose_attempt_time_is_far_in_the_past(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    """The age runs from the later of the attempt time and Storage's `created_at`: a host
    clock far behind at upload time must not make a blob just put look old."""
    now = frozen_now(clock)
    user = uploader()
    fresh = fresh_orphan(stack, user, now - timedelta(days=365))

    result = run_cli(COMMAND)

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["kept_young"] >= 1
    assert blob_exists(stack, fresh)


def test_sweep_ages_a_path_with_no_real_attempt_time_by_its_creation_time(
    stack: Stack,
    jobs_settings: Settings,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
) -> None:
    """The path shape with an attempt that is no real time (month 13) falls back to the
    object's `created_at`: kept while young, deleted once old enough."""
    frozen_now(clock)
    user = uploader()
    odd = f"{user.id}/{uuid.uuid4()}/20261399T250000000000Z"
    put_blob(stack, odd)

    young = run_cli(COMMAND)
    assert young.summary["counts"]["kept_young"] >= 1
    assert blob_exists(stack, odd)

    clock.freeze(blob_created_at(stack, odd) + stale(jobs_settings) + timedelta(seconds=1))
    old = run_cli(COMMAND)

    assert (old.exit_code, old.summary["outcome"]) == (0, "ok")
    assert not blob_exists(stack, odd)


def test_sweep_is_idempotent(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    now = frozen_now(clock)
    user = uploader()
    path = orphan(stack, user, now - timedelta(days=1))

    first = run_cli(COMMAND)
    second = run_cli(COMMAND)

    assert first.summary["counts"]["deleted"] >= 1
    assert (second.exit_code, second.summary["outcome"]) == (0, "ok")
    assert "failed" not in second.summary["counts"]
    assert not blob_exists(stack, path)


def test_sweep_dry_run_changes_nothing(
    stack: Stack, uploader: Uploader, clock: FakeClock, job_context: OpenJobContext
) -> None:
    now = frozen_now(clock)
    user = uploader()
    path = orphan(stack, user, now - timedelta(days=1))

    with job_context(SWEEP_ORPHANS, dry_run=True) as context:
        summary = run_job(context, SWEEP_ORPHANS)

    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert summary.counts["would_delete"] >= 1
    assert "deleted" not in summary.counts
    assert blob_exists(stack, path)
    assert job_run_details(stack, context.run_id) == []


def test_sweep_pages_through_more_objects_than_a_batch(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    now = frozen_now(clock)
    user = uploader()
    paths = [orphan(stack, user, now - timedelta(days=1)) for _ in range(3)]

    result = run_cli(COMMAND, "--batch-size", "1")

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["deleted"] >= len(paths)
    assert stored_blobs(stack, user) == []


def test_a_failed_batch_delete_is_counted_and_the_sweep_goes_on(
    stack: Stack,
    uploader: Uploader,
    clock: FakeClock,
    job_context: OpenJobContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Storage refuses every delete: each blob of the batch counts `failed`, the run exits 1,
    nothing is audited (nothing was deleted) and the blobs stay for the next run."""
    now = frozen_now(clock)
    user = uploader()
    paths = [orphan(stack, user, now - timedelta(days=1)) for _ in range(2)]

    def refusing_delete(_paths: object) -> int:
        raise StorageError("delete", 503, "SlowDown")

    with job_context(SWEEP_ORPHANS, batch_size=1) as context:
        monkeypatch.setattr(context.require_store(), "delete_paths", refusing_delete)
        summary = run_job(context, SWEEP_ORPHANS)

    assert (summary.outcome, summary.exit_code) == (Outcome.PARTIAL, 1)
    assert summary.counts["failed"] >= len(paths)
    assert "deleted" not in summary.counts
    assert sorted(stored_blobs(stack, user)) == sorted(paths)
    assert job_run_details(stack, context.run_id) == []


@pytest.mark.parametrize("count", ["deleted", "failed"])
def test_which_counts_are_changes_and_failures(count: str) -> None:
    expected = {"deleted": (True, False), "failed": (False, True)}[count]
    assert (count in SWEEP_ORPHANS.changes, count in SWEEP_ORPHANS.failures) == expected


def test_an_object_of_unknown_age_is_kept() -> None:
    """No real attempt time and no `created_at` from Storage: its age is unknown, so it is
    kept, never guessed old."""
    listed = ListedObject(f"{uuid.uuid4()}/{uuid.uuid4()}/20261399T250000000000Z", None)
    far_future = datetime.max.replace(tzinfo=UTC)
    assert sweep_orphans._verdict(listed, set(), far_future) == "kept_young"  # pyright: ignore[reportPrivateUsage]


def test_each_storage_delete_call_is_counted_on_its_own(
    stack: Stack,
    uploader: Uploader,
    clock: FakeClock,
    job_context: OpenJobContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A batch larger than one Storage delete call (here a page of 1 name) is sent in calls of
    at most `PREFIX_PAGE_SIZE` names: one refused call counts only its own name `failed`, and
    the others still count `deleted`."""
    monkeypatch.setattr(storage_store, "PREFIX_PAGE_SIZE", 1)
    user = uploader()
    now = frozen_now(clock)
    refused, *others = [orphan(stack, user, now - timedelta(days=1)) for _ in range(3)]
    calls: list[list[str]] = []

    with job_context(SWEEP_ORPHANS, batch_size=500) as context:
        store = context.require_store()
        working_delete_paths = store.delete_paths

        def delete_refusing_one(paths: Sequence[str]) -> int:
            calls.append(list(paths))
            if refused in paths:
                raise StorageError("delete", 503, "SlowDown")
            return working_delete_paths(paths)

        monkeypatch.setattr(store, "delete_paths", delete_refusing_one)
        summary = run_job(context, SWEEP_ORPHANS)

    assert (summary.outcome, summary.exit_code) == (Outcome.PARTIAL, 1)
    assert all(len(call) == 1 for call in calls)
    assert summary.counts["failed"] >= 1
    assert summary.counts["deleted"] >= len(others)
    assert stored_blobs(stack, user) == [refused]
    [details] = job_run_details(stack, context.run_id)
    assert details["counts"]["deleted"] == summary.counts["deleted"]
