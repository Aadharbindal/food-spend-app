"""`fsa-jobs reset-stuck`: upload rows left `processing` past `stale_processing_seconds` are
marked `failed` / `pdf_unprocessable` in one statement (spec 6.6), and a late attempt then
loses its claim.

Every test asserts on its own rows: other tests' leftovers may be reset too (F20).
"""

from __future__ import annotations

import hashlib
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from tests.api.support import assert_error
from tests.db_harness import LOCK_WAIT_SECONDS, Stack, TestUser, admin_rows
from tests.fake_clock import FakeClock, frozen_now
from tests.jobs.conftest import RunCli
from tests.jobs.support import job_run_count
from tests.upload_support import Uploader, stored_blobs, upload

from app.api import upload as flow
from app.config import Settings

pytestmark = pytest.mark.db

COMMAND = "reset-stuck"


def stuck_row(stack: Stack, user: TestUser, claimed_at: datetime) -> uuid.UUID:
    """An upload row claimed at `claimed_at` and left `processing` (its request died)."""
    [(invoice_id,)] = admin_rows(
        stack,
        "insert into public.invoices (user_id, sha256, status, uploaded_at)"
        " values (%s, %s, 'processing', %s) returning id",
        (user.id, hashlib.sha256(uuid.uuid4().bytes).hexdigest(), claimed_at),
    )
    return invoice_id


def row_state(stack: Stack, invoice_id: uuid.UUID) -> tuple[str, str | None]:
    [(status, error_code)] = admin_rows(
        stack,
        "select status::text, error_code::text from public.invoices where id = %s",
        (invoice_id,),
    )
    return status, error_code


def stale_before(settings: Settings, now: datetime) -> datetime:
    return now - timedelta(seconds=settings.stale_processing_seconds)


def test_reset_stuck_resets_only_rows_past_the_stale_threshold(
    stack: Stack,
    stack_settings: Settings,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
) -> None:
    user = uploader()
    threshold = stale_before(stack_settings, frozen_now(clock))
    past = stuck_row(stack, user, threshold - timedelta(seconds=1))
    at = stuck_row(stack, user, threshold)
    young = stuck_row(stack, user, threshold + timedelta(seconds=1))

    result = run_cli(COMMAND)

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["reset"] >= 2
    assert row_state(stack, past) == ("failed", "pdf_unprocessable")
    assert row_state(stack, at) == ("failed", "pdf_unprocessable")
    assert row_state(stack, young) == ("processing", None)


def test_reset_stuck_is_idempotent(
    stack: Stack,
    stack_settings: Settings,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
) -> None:
    user = uploader()
    stuck = stuck_row(stack, user, stale_before(stack_settings, frozen_now(clock)))
    before = job_run_count(stack)

    first = run_cli(COMMAND)
    second = run_cli(COMMAND)

    assert first.summary["counts"]["reset"] >= 1
    assert job_run_count(stack) == before + 1  # the first run's only
    assert (second.exit_code, second.summary["outcome"]) == (0, "ok")
    assert second.summary["counts"] == {"reset": 0}
    assert row_state(stack, stuck) == ("failed", "pdf_unprocessable")


def test_reset_stuck_dry_run_changes_nothing(
    stack: Stack,
    stack_settings: Settings,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
) -> None:
    user = uploader()
    stuck = stuck_row(stack, user, stale_before(stack_settings, frozen_now(clock)))
    before = job_run_count(stack)

    result = run_cli(COMMAND, "--dry-run")

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"]["would_reset"] >= 1
    assert "reset" not in result.summary["counts"]
    assert row_state(stack, stuck) == ("processing", None)
    assert job_run_count(stack) == before


@pytest.mark.usefixtures("cached_parse")
def test_a_late_attempt_after_reset_gets_claim_lost(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
    run_cli: RunCli,
) -> None:
    """An upload stalls after its put; the clock passes the stale window and `reset-stuck`
    fails its row. The upload then resumes: its ingest finds the row no longer its claim and it
    answers 500 as any claim-lost attempt does, leaving the row `failed` / `pdf_unprocessable`
    and deleting its own blob (no row names it)."""
    user = uploader()
    frozen_now(clock)
    reached, resume = threading.Event(), threading.Event()

    def stall(point: str) -> None:
        if point == "after_put":
            reached.set()
            assert resume.wait(LOCK_WAIT_SECONDS)

    monkeypatch.setattr(flow, "inject_fault", stall)
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            late = executor.submit(upload, api_client, user)
            assert reached.wait(LOCK_WAIT_SECONDS)
            clock.advance(timedelta(seconds=stack_settings.stale_processing_seconds))
            result = run_cli(COMMAND)
            resume.set()
            response = late.result()
    finally:
        resume.set()

    assert result.summary["counts"]["reset"] >= 1
    assert_error(response, 500, "internal_error")
    [(invoice_id,)] = admin_rows(
        stack, "select id from public.invoices where user_id = %s", (user.id,)
    )
    assert row_state(stack, invoice_id) == ("failed", "pdf_unprocessable")
    assert stored_blobs(stack, user) == []
