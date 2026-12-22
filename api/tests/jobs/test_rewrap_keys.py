"""`fsa-jobs rewrap-keys` (spec 6.9): every DEK wrapped under a master kid other than the active
one is re-wrapped under the active kid, one row per transaction, with its `dek_id` unchanged, so
every PDF and snapshot sealed under it still opens once the old master key is removed.

Runs use settings of their own (the session's master key plus this test's kids), so they open
their context directly rather than through `run_cli`. A run covers every key row in the
database; the tests assert on their own rows, and on exact counts only where the database's
rows give the number.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from tests.db_harness import Stack, TestUser, admin_rows, auth_headers, connect_as_api, random_key
from tests.fake_clock import FakeClock, frozen_now
from tests.jobs.commands import key_on_kid, key_rows, with_master_keys
from tests.jobs.support import assert_ran, job_run_count
from tests.upload_support import PARSED_PDF, Uploader, uploaded

from app.api.app import create_app
from app.config import Settings
from app.crypto.keys import get_user_key
from app.db.rebuild import replay_snapshot
from app.jobs.rewrap_keys import REWRAP_KEYS
from app.jobs.runner import DEFAULT_BATCH_SIZE, JobSummary, Outcome, open_job_context, run_job

pytestmark = pytest.mark.db


def run_rewrap(
    settings: Settings,
    clock: FakeClock,
    *,
    dry_run: bool = False,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> JobSummary:
    with open_job_context(
        settings, clock, REWRAP_KEYS, dry_run=dry_run, batch_size=batch_size
    ) as context:
        return run_job(context, REWRAP_KEYS)


def keyring(settings: Settings, active: str, *kids: str) -> Settings:
    """`settings` with the session's master key plus a fresh key for each of `kids`, `active`
    the active kid. The session's key stays, so the run can open any other test's leftovers."""
    keys = {**settings.invoice_master_keys, **{kid: random_key() for kid in kids}}
    return with_master_keys(settings, active, keys)


def kid_of(stack: Stack, user: TestUser) -> str:
    [(kid,)] = admin_rows(
        stack, "select master_key_id from public.user_keys where user_id = %s", (user.id,)
    )
    return kid


def rows_not_on(stack: Stack, kid: str) -> int:
    """How many key rows in the database are wrapped under a kid other than `kid`."""
    [(count,)] = admin_rows(
        stack, "select count(*) from public.user_keys where master_key_id <> %s", (kid,)
    )
    return count


def test_rewrap_moves_every_key_to_the_active_kid_and_blobs_still_open(
    stack: Stack,
    stack_settings: Settings,
    jobs_settings: Settings,
    uploader: Uploader,
    clock: FakeClock,
    cached_parse: None,
) -> None:
    frozen_now(clock)
    rotation = keyring(jobs_settings, "new", "old", "new")
    master_keys = rotation.invoice_master_keys
    users = [uploader(), uploader()]
    before_rotation = with_master_keys(stack_settings, "old", {"old": master_keys["old"]})
    with TestClient(create_app(before_rotation, clock=clock)) as client:
        invoice_ids = [uploaded(client, user) for user in users]
    before = [key_rows(stack, user) for user in users]

    # Batch size 1: each key is a page of its own.
    summary = run_rewrap(rotation, clock, batch_size=1)

    assert_ran(summary)
    assert summary.counts["rewrapped"] >= len(users)
    for user, [(dek_id, kid, wrapped)] in zip(users, before, strict=True):
        assert kid == "old"
        [(dek_id_after, kid_after, wrapped_after)] = key_rows(stack, user)
        assert (dek_id_after, kid_after) == (dek_id, "new")
        assert wrapped_after != wrapped
    # Only the new master key is left: the PDF route and the snapshot replay still open.
    after_rotation = with_master_keys(stack_settings, "new", {"new": master_keys["new"]})
    with TestClient(create_app(after_rotation, clock=clock)) as client:
        for user, invoice_id in zip(users, invoice_ids, strict=True):
            r = client.get(f"/v1/invoices/{invoice_id}/pdf", headers=auth_headers(user))
            assert (r.status_code, r.content) == (200, PARSED_PDF)
    with connect_as_api(stack) as conn:
        for user, invoice_id in zip(users, invoice_ids, strict=True):
            key = get_user_key(conn, after_rotation, user.id)
            assert key is not None
            assert replay_snapshot(conn, user.id, invoice_id, key) is not None


def test_rewrap_is_idempotent(
    stack: Stack, jobs_settings: Settings, uploader: Uploader, clock: FakeClock
) -> None:
    frozen_now(clock)
    rotation = keyring(jobs_settings, "new", "old", "new")
    user = uploader()
    key_on_kid(stack, rotation, user, "old")
    first = run_rewrap(rotation, clock)
    after_first = key_rows(stack, user)
    events = job_run_count(stack)

    second = run_rewrap(rotation, clock)

    assert first.counts["rewrapped"] >= 1
    assert kid_of(stack, user) == "new"
    assert_ran(second)
    assert "rewrapped" not in second.counts
    assert key_rows(stack, user) == after_first
    assert job_run_count(stack) == events


def test_rewrap_dry_run_changes_nothing(
    stack: Stack, jobs_settings: Settings, uploader: Uploader, clock: FakeClock
) -> None:
    frozen_now(clock)
    rotation = keyring(jobs_settings, "new", "old", "new")
    on_old, on_new = uploader(), uploader()
    key_on_kid(stack, rotation, on_old, "old")
    key_on_kid(stack, rotation, on_new, "new")
    before = [key_rows(stack, user) for user in (on_old, on_new)]
    events = job_run_count(stack)

    summary = run_rewrap(rotation, clock, dry_run=True)

    assert_ran(summary)
    # Exactly the keys not on the active kid (a leftover key whose kid this keyring lacks
    # counts `failed`): the one already on it is not counted.
    counted = summary.counts["would_rewrap"] + summary.counts.get("failed", 0)
    assert counted == rows_not_on(stack, "new")
    assert summary.counts["would_rewrap"] >= 1
    assert [key_rows(stack, user) for user in (on_old, on_new)] == before
    assert job_run_count(stack) == events


def test_a_key_whose_kid_is_missing_from_settings_counts_failed_and_exits_1(
    stack: Stack, jobs_settings: Settings, uploader: Uploader, clock: FakeClock
) -> None:
    frozen_now(clock)
    rotation = keyring(jobs_settings, "new", "gone", "old", "new")
    stranded, movable = uploader(), uploader()
    key_on_kid(stack, rotation, stranded, "gone")
    key_on_kid(stack, rotation, movable, "old")
    before = key_rows(stack, stranded)
    # The keyring lost "gone": that key cannot be unwrapped; the next one still moves.
    keys = {kid: key for kid, key in rotation.invoice_master_keys.items() if kid != "gone"}

    summary = run_rewrap(with_master_keys(jobs_settings, "new", keys), clock)

    assert (summary.outcome, summary.exit_code) == (Outcome.PARTIAL, 1)
    assert summary.counts["failed"] >= 1
    assert summary.counts["rewrapped"] >= 1
    assert key_rows(stack, stranded) == before
    assert kid_of(stack, movable) == "new"


def test_a_dry_run_counts_a_key_whose_kid_is_missing_as_failed_and_exits_1(
    stack: Stack, jobs_settings: Settings, uploader: Uploader, clock: FakeClock
) -> None:
    """A dry run counts exactly as a real run: the key it cannot unwrap is `failed`, not
    `would_rewrap`, and nothing is written."""
    frozen_now(clock)
    rotation = keyring(jobs_settings, "new", "gone", "old", "new")
    stranded, movable = uploader(), uploader()
    key_on_kid(stack, rotation, stranded, "gone")
    key_on_kid(stack, rotation, movable, "old")
    before = [key_rows(stack, user) for user in (stranded, movable)]
    keys = {kid: key for kid, key in rotation.invoice_master_keys.items() if kid != "gone"}
    events = job_run_count(stack)

    summary = run_rewrap(with_master_keys(jobs_settings, "new", keys), clock, dry_run=True)

    assert (summary.outcome, summary.exit_code) == (Outcome.PARTIAL, 1)
    assert summary.counts["failed"] >= 1
    assert summary.counts["would_rewrap"] >= 1
    assert "rewrapped" not in summary.counts
    assert [key_rows(stack, user) for user in (stranded, movable)] == before
    assert job_run_count(stack) == events
