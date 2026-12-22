"""`fsa-jobs purge-pdfs` (spec 6.1): each invoice PDF is deleted once `public.pdf_held_until`
says it is no longer held (its 30-day retention and any feedback pin have ended). The row is
marked first (`pdf_deleted_at`, `storage_path` null) and committed, then the blob is deleted.

Invoices are real uploads (parsed without the sandbox), so their sealed blobs are in the local
Storage bucket. Time passing is set up in the rows (an upload or a pin backdated), so the clock
stays at about the database's own time. Every test asserts on its own invoices: the purge acts
on the whole database (F20).
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import AnyHttpUrl
from tests.api.support import assert_error, backdate_pins, backdate_upload
from tests.db_harness import (
    Stack,
    TestUser,
    admin_rows,
    auth_headers,
    connect_as_api,
    tombstone,
    wait_until_blocked_on_a_lock,
)
from tests.fake_clock import FakeClock, frozen_now
from tests.jobs.support import OpenJobContext, RunCli, closed_port, job_run_count, job_run_details
from tests.upload_support import Uploader, blob_created_at, stored_blobs, uploaded

from app.config import Settings
from app.db.ingest import PDF_RETENTION
from app.db.pool import Pool, read_committed_transaction
from app.db.profiles import lock_live_profile
from app.db.retention import PdfKept, purge_pdf
from app.jobs.purge_pdfs import PURGE_PDFS
from app.jobs.runner import Outcome, open_job_context, run_job
from app.jobs.sweep_orphans import SWEEP_ORPHANS

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("parsed_upload")]

COMMAND = "purge-pdfs"
# The longest a feedback pin holds a PDF (`public.feedback_pin_cap()`).
PIN_CAP = timedelta(days=60)
# The waiting statement of `lock_live_profile` in pg_stat_activity.
PROFILE_LOCK_QUERY = "%select tombstoned_at from public.profiles where id = % for no key update%"


def pdf_state(stack: Stack, invoice_id: uuid.UUID) -> tuple[str | None, datetime | None]:
    """The invoice's `storage_path` and `pdf_deleted_at`."""
    [(path, deleted_at)] = admin_rows(
        stack,
        "select storage_path, pdf_deleted_at from public.invoices where id = %s",
        (invoice_id,),
    )
    return path, deleted_at


def expired_upload(stack: Stack, client: TestClient, user: TestUser) -> tuple[uuid.UUID, str]:
    """An upload whose 30-day retention ended a day ago, with no pin: its id and blob path."""
    invoice_id = uploaded(client, user)
    backdate_upload(stack, invoice_id, PDF_RETENTION + timedelta(days=1))
    path, _ = pdf_state(stack, invoice_id)
    assert path is not None
    return invoice_id, path


def assert_purged(stack: Stack, user: TestUser, invoice_id: uuid.UUID, path: str) -> None:
    """The row says the PDF is gone, and so does Storage."""
    stored, deleted_at = pdf_state(stack, invoice_id)
    assert (stored, deleted_at is not None) == (None, True)
    assert path not in stored_blobs(stack, user)


def assert_kept(stack: Stack, user: TestUser, invoice_id: uuid.UUID, path: str) -> None:
    """The row still names the PDF, and the blob is still in Storage."""
    assert pdf_state(stack, invoice_id) == (path, None)
    assert path in stored_blobs(stack, user)


def pin(client: TestClient, user: TestUser, invoice_id: uuid.UUID) -> httpx.Response:
    """`POST /v1/feedback` pinning the invoice's PDF."""
    return client.post(
        "/v1/feedback",
        json={"invoice_id": str(invoice_id), "pin_pdf": True},
        headers=auth_headers(user),
    )


def test_purge_pdfs_boundary(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    """Held until `pdf_expires_at` (exclusive): kept a second before, purged a second after."""
    now = frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)
    backdate_upload(stack, invoice_id, PDF_RETENTION)  # the retention ends at about `now`
    [(expires_at,)] = admin_rows(
        stack, "select pdf_expires_at from public.invoices where id = %s", (invoice_id,)
    )
    path, _ = pdf_state(stack, invoice_id)
    assert path is not None and abs(expires_at - now) < timedelta(minutes=1)
    before = job_run_count(stack)

    clock.freeze(expires_at - timedelta(seconds=1))
    kept = run_cli(COMMAND)
    assert (kept.exit_code, kept.summary["outcome"]) == (0, "ok")
    assert_kept(stack, user, invoice_id, path)

    clock.freeze(expires_at + timedelta(seconds=1))
    result = run_cli(COMMAND)

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["purged"] >= 1
    assert_purged(stack, user, invoice_id, path)
    [(deleted_at,)] = admin_rows(
        stack, "select pdf_deleted_at from public.invoices where id = %s", (invoice_id,)
    )
    assert deleted_at == expires_at + timedelta(seconds=1)  # the run's clock
    assert job_run_count(stack) >= before + 1


def test_an_open_pin_keeps_the_pdf_until_the_60_day_cap(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)
    assert pin(api_client, user, invoice_id).status_code == 201
    backdate_upload(stack, invoice_id, PIN_CAP)  # retention long over
    backdate_pins(stack, invoice_id, PIN_CAP - timedelta(seconds=1))
    path, _ = pdf_state(stack, invoice_id)
    assert path is not None

    kept = run_cli(COMMAND)
    assert kept.exit_code == 0
    assert_kept(stack, user, invoice_id, path)

    backdate_pins(stack, invoice_id, timedelta(seconds=2))  # the pin is now past its cap
    result = run_cli(COMMAND)

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert_purged(stack, user, invoice_id, path)


def test_a_pin_made_while_the_job_waits_on_the_lock_keeps_the_pdf(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    job_context: OpenJobContext,
) -> None:
    """F17: the job picked the invoice while it was not held, then waits on the profile lock
    a pin's transaction holds. Once the pin commits, the job's re-check under the lock sees it:
    the PDF is held again and nothing changes."""
    now = frozen_now(clock)
    user = uploader()
    invoice_id, path = expired_upload(stack, api_client, user)

    with (
        connect_as_api(stack) as pinning,
        ThreadPoolExecutor(max_workers=1) as executor,
        job_context(PURGE_PDFS) as context,
    ):
        with read_committed_transaction(pinning):
            lock_live_profile(pinning, user.id)
            pinning.execute(
                "insert into public.parse_feedback (user_id, invoice_id, pinned_at)"
                " values (%s, %s, %s)",
                (user.id, invoice_id, now),
            )
            in_flight = executor.submit(run_job, context, PURGE_PDFS)
            wait_until_blocked_on_a_lock(stack, PROFILE_LOCK_QUERY)
        summary = in_flight.result()

    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert summary.counts["held_again"] >= 1
    assert_kept(stack, user, invoice_id, path)


def test_purge_pdfs_keeps_the_snapshot(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    """Only the PDF goes: the invoice row, its order and its sealed snapshot stay."""
    frozen_now(clock)
    user = uploader()
    invoice_id, path = expired_upload(stack, api_client, user)
    snapshot = "select ciphertext from public.invoice_snapshots where invoice_id = %s"
    invoice = (
        "select status::text, snapshot_status::text, order_id from public.invoices where id = %s"
    )
    [(ciphertext,)] = admin_rows(stack, snapshot, (invoice_id,))
    [(status, snapshot_status, order_id)] = admin_rows(stack, invoice, (invoice_id,))
    assert (status, snapshot_status, order_id is not None) == ("parsed", "stored", True)

    result = run_cli(COMMAND)

    assert result.exit_code == 0
    assert_purged(stack, user, invoice_id, path)
    assert admin_rows(stack, snapshot, (invoice_id,)) == [(ciphertext,)]
    assert admin_rows(stack, invoice, (invoice_id,)) == [(status, snapshot_status, order_id)]


def test_purge_pdfs_is_idempotent(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    frozen_now(clock)
    user = uploader()
    invoice_id, path = expired_upload(stack, api_client, user)

    first = run_cli(COMMAND)
    purged = pdf_state(stack, invoice_id)
    second = run_cli(COMMAND)

    assert first.summary["counts"]["purged"] >= 1
    assert (second.exit_code, second.summary["outcome"]) == (0, "ok")
    assert pdf_state(stack, invoice_id) == purged
    assert_purged(stack, user, invoice_id, path)


def test_purge_pdfs_dry_run_changes_nothing(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    frozen_now(clock)
    user = uploader()
    invoice_id, path = expired_upload(stack, api_client, user)
    before = job_run_count(stack)

    result = run_cli(COMMAND, "--dry-run")

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["would_purge"] >= 1
    assert set(result.summary["counts"]) == {"would_purge"}
    assert_kept(stack, user, invoice_id, path)
    assert job_run_count(stack) == before


def test_purge_pdfs_pages_through_more_candidates_than_a_batch(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    """With `--batch-size 1`, a skipped candidate (here a tombstoned one) does not stop the
    paging: the candidates after it are still purged."""
    frozen_now(clock)
    skipped_user = uploader()
    skipped, skipped_path = expired_upload(stack, api_client, skipped_user)
    tombstone(stack, skipped_user)
    users = [uploader(), uploader()]
    purged = [expired_upload(stack, api_client, user) for user in users]

    result = run_cli(COMMAND, "--batch-size", "1")

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["skipped_tombstoned"] >= 1
    assert result.summary["counts"]["purged"] >= len(purged)
    assert_kept(stack, skipped_user, skipped, skipped_path)
    for user, (invoice_id, path) in zip(users, purged, strict=True):
        assert_purged(stack, user, invoice_id, path)


def test_storage_failure_keeps_the_row_deleted_and_the_sweep_takes_the_blob(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    jobs_settings: Settings,
    clock: FakeClock,
) -> None:
    """Review Focus 1: the row is purged and committed, then the blob delete fails (Storage is
    unreachable; the job calls Storage only to delete). The row stays purged, `storage_path`
    stays null, the item counts `purged_blob_left` and the run exits 1. The blob is left for
    `sweep-orphans`, which then deletes it. The run is audited: its row change committed."""
    frozen_now(clock)
    user = uploader()
    invoice_id, path = expired_upload(stack, api_client, user)
    unreachable = jobs_settings.model_copy(
        update={"supabase_url": AnyHttpUrl(f"http://127.0.0.1:{closed_port()}")}
    )

    with open_job_context(unreachable, clock, PURGE_PDFS, dry_run=False, batch_size=500) as context:
        summary = run_job(context, PURGE_PDFS)

    assert (summary.outcome, summary.exit_code) == (Outcome.PARTIAL, 1)
    assert summary.counts["purged_blob_left"] >= 1
    stored, deleted_at = pdf_state(stack, invoice_id)
    assert (stored, deleted_at) == (None, clock())
    [details] = job_run_details(stack, context.run_id)
    assert details["counts"]["purged_blob_left"] >= 1
    assert path in stored_blobs(stack, user)

    # The sweep takes the blob once it is older than an upload still in flight could be,
    # counted from its put (Storage's created_at, later than the upload's claim).
    stale = timedelta(seconds=jobs_settings.stale_processing_seconds)
    clock.freeze(blob_created_at(stack, path) + stale + timedelta(seconds=1))
    with open_job_context(
        jobs_settings, clock, SWEEP_ORPHANS, dry_run=False, batch_size=500
    ) as sweep:
        swept = run_job(sweep, SWEEP_ORPHANS)

    assert (swept.outcome, swept.exit_code) == (Outcome.OK, 0)
    assert path not in stored_blobs(stack, user)
    assert pdf_state(stack, invoice_id) == (None, deleted_at)


def test_purge_pdfs_skips_a_tombstoned_profile(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    job_context: OpenJobContext,
) -> None:
    """Review Focus 5: an account deletion is in progress. The invoice is skipped and nothing
    is written; `finish-deletions` owns it."""
    frozen_now(clock)
    user = uploader()
    invoice_id, path = expired_upload(stack, api_client, user)
    tombstone(stack, user)

    with job_context(PURGE_PDFS) as context:
        summary = run_job(context, PURGE_PDFS)

    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert summary.counts["skipped_tombstoned"] >= 1
    assert_kept(stack, user, invoice_id, path)


def test_after_purge_the_pdf_route_answers_pdf_not_available(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    """After the purge the PDF is gone for every route: `GET /v1/invoices/{id}/pdf` answers the
    same 404 as an unknown invoice, and a feedback pin is refused `pdf_not_available`."""
    frozen_now(clock)
    user = uploader()
    invoice_id, path = expired_upload(stack, api_client, user)

    assert run_cli(COMMAND).exit_code == 0
    assert_purged(stack, user, invoice_id, path)

    get = api_client.get(f"/v1/invoices/{invoice_id}/pdf", headers=auth_headers(user))
    assert_error(get, 404, "not_found")
    assert_error(pin(api_client, user, invoice_id), 409, "pdf_not_available")


def test_purge_pdf_changes_nothing_for_a_pdf_already_gone(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    jobs_pool: Pool,
    run_cli: RunCli,
) -> None:
    """A candidate purged by another run after the listing: `pdf_held_until` is null for it
    too, so only the stored-and-not-deleted check keeps the second purge from writing."""
    now = frozen_now(clock)
    user = uploader()
    invoice_id, _ = expired_upload(stack, api_client, user)
    assert run_cli(COMMAND).exit_code == 0
    purged = pdf_state(stack, invoice_id)

    clock.advance(timedelta(seconds=1))
    with jobs_pool.connection() as conn, read_committed_transaction(conn):
        result = purge_pdf(conn, user.id, invoice_id, now + timedelta(seconds=1))

    assert result is PdfKept.ALREADY_GONE
    assert pdf_state(stack, invoice_id) == purged


@pytest.mark.parametrize("count", ["purged", "purged_blob_left", "failed"])
def test_which_counts_are_changes_and_failures(count: str) -> None:
    """A purge whose blob delete failed changed data and failed; `failed` (an error before the
    row change committed) failed but changed nothing, so it alone writes no `job_run`."""
    expected = {
        "purged": (True, False),
        "purged_blob_left": (True, True),
        "failed": (False, True),
    }[count]
    assert (count in PURGE_PDFS.changes, count in PURGE_PDFS.failures) == expected


def test_any_error_deleting_the_blob_after_the_commit_is_purged_blob_left(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    job_context: OpenJobContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Not only a `StorageError`: whatever the delete raises, the row change is committed, so
    the item counts as purged with its blob left (a change and a failure), never `failed`."""
    frozen_now(clock)
    user = uploader()
    invoice_id, path = expired_upload(stack, api_client, user)

    def broken_delete(_path: str) -> None:
        raise RuntimeError("injected fault")

    with job_context(PURGE_PDFS) as context:
        monkeypatch.setattr(context.require_store(), "delete", broken_delete)
        summary = run_job(context, PURGE_PDFS)

    assert (summary.outcome, summary.exit_code) == (Outcome.PARTIAL, 1)
    assert summary.counts["purged_blob_left"] >= 1
    assert "failed" not in summary.counts
    assert pdf_state(stack, invoice_id)[0] is None
    assert path in stored_blobs(stack, user)  # left for sweep-orphans
