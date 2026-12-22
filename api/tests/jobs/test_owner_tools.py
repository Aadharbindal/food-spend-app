"""The owner tools (spec 6.10 to 6.12): `resolve-feedback`, `clear-merchant-name` and
`inactivity-report`, and the activity a correction and a feedback now record.

The two tools that change data write only their own audit event (`feedback_resolved`,
`merchant_name_cleared`), never a `job_run`. Every test asserts on its own rows: the report
reads the whole database.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from tests.api.support import backdate_upload
from tests.db_harness import (
    MakeUser,
    MerchantKey,
    Stack,
    TestUser,
    admin_rows,
    auth_headers,
    tombstone,
    wait_until_blocked_on_a_lock,
)
from tests.fake_clock import FakeClock, frozen_now
from tests.jobs.support import OpenJobContext, RunCli, job_run_count
from tests.log_capture import captured_logs
from tests.order_support import COMBINED, ingested_order, new_order_id, outcome_of
from tests.upload_support import Uploader, stored_blobs, uploaded
from typer.testing import CliRunner

from app.db.ingest import PDF_RETENTION
from app.db.merchants import upsert_merchant
from app.db.pool import Conn
from app.jobs import cli
from app.jobs.owner import (
    CLEAR_MERCHANT_NAME,
    FEEDBACK_RESOLVED_EVENT,
    INACTIVITY_REPORT,
    MERCHANT_NAME_CLEARED_EVENT,
    RESOLVE_FEEDBACK,
    clear_merchant_name_job,
    inactivity_report_job,
    resolve_feedback_job,
)
from app.jobs.runner import FAILED, run_job
from app.parsers.models import Merchant, Platform

pytestmark = pytest.mark.db

# The waiting statement of `clear_published_name` (and of a publish) in pg_stat_activity.
MERCHANT_LOCK_QUERY = "%from public.merchants%for no key update%"


# --- helpers --------------------------------------------------------------------------------


def events(stack: Stack, event: str, key: str, value: object) -> list[dict[str, Any]]:
    """The `details` of the `event` rows whose `details[key]` is `value`."""
    rows = admin_rows(
        stack,
        "select details from public.security_events where event = %s and details ->> %s = %s",
        (event, key, str(value)),
    )
    return [details for (details,) in rows]


def security_event_count(stack: Stack) -> int:
    [(count,)] = admin_rows(stack, "select count(*) from public.security_events", ())
    return count


def feedback_state(stack: Stack, feedback_id: uuid.UUID) -> tuple[str, datetime | None]:
    [(status, resolved_at)] = admin_rows(
        stack,
        "select status::text, resolved_at from public.parse_feedback where id = %s",
        (feedback_id,),
    )
    return status, resolved_at


def pinned_upload(
    stack: Stack, client: TestClient, user: TestUser
) -> tuple[uuid.UUID, uuid.UUID, str]:
    """An upload past its 30-day retention, kept only by an open feedback pin: the invoice id,
    the feedback id and the PDF's path."""
    invoice_id = uploaded(client, user)
    response = client.post(
        "/v1/feedback",
        json={"invoice_id": str(invoice_id), "pin_pdf": True},
        headers=auth_headers(user),
    )
    assert response.status_code == 201
    backdate_upload(stack, invoice_id, PDF_RETENTION + timedelta(days=1))
    [(path,)] = admin_rows(
        stack, "select storage_path from public.invoices where id = %s", (invoice_id,)
    )
    return invoice_id, uuid.UUID(response.json()["feedback_id"]), path


def report_name(conn: Conn, user: TestUser, gstin: str, name: str) -> uuid.UUID | None:
    """`user`'s invoice prints the merchant `gstin` as `name`, ingested and committed."""
    printed = Merchant(name_raw=name, gstin=gstin, fssai=None, city=None, state=None)
    with conn.transaction():
        return upsert_merchant(conn, Platform.ZOMATO, printed, user.id)


def merchant_name(stack: Stack, merchant_id: uuid.UUID | None) -> str | None:
    [(name,)] = admin_rows(
        stack, "select name_raw from public.merchants where id = %s", (merchant_id,)
    )
    return name


def name_reports(stack: Stack, merchant_id: uuid.UUID | None) -> int:
    [(count,)] = admin_rows(
        stack,
        "select count(*) from public.merchant_name_reports where merchant_id = %s",
        (merchant_id,),
    )
    return count


def published_merchant(
    stack: Stack, conn: Conn, make_user: MakeUser, merchant_key: MerchantKey, name: str
) -> uuid.UUID:
    """A merchant whose `name` two users reported, so it is published."""
    gstin, _ = merchant_key()
    assert gstin is not None
    merchant_id = report_name(conn, make_user(), gstin, name)
    report_name(conn, make_user(), gstin, name)
    assert merchant_id is not None and merchant_name(stack, merchant_id) == name
    return merchant_id


def last_active_at(stack: Stack, user: TestUser) -> datetime:
    [(at,)] = admin_rows(
        stack, "select last_active_at from public.profiles where id = %s", (user.id,)
    )
    return at


def set_last_active_at(stack: Stack, user: TestUser, now: datetime, ago: str) -> None:
    """The user was last active `ago` (a Postgres interval, measured as the report measures it:
    calendar years) before `now`."""
    admin_rows(
        stack,
        "update public.profiles set last_active_at = %s::timestamptz - %s::interval"
        " where id = %s returning id",
        (now, ago, user.id),
    )


# --- resolve-feedback ---------------------------------------------------------------------


@pytest.mark.usefixtures("parsed_upload")
def test_resolve_feedback_releases_the_pin_for_purge_pdfs(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    now = frozen_now(clock)
    user = uploader()
    _, feedback_id, path = pinned_upload(stack, api_client, user)
    assert run_cli("purge-pdfs").exit_code == 0
    assert path in stored_blobs(stack, user)  # the open pin holds it
    job_runs = job_run_count(stack)

    result = run_cli(RESOLVE_FEEDBACK, str(feedback_id))

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"] == {"resolved": 1}
    assert feedback_state(stack, feedback_id) == ("resolved", now)
    assert events(stack, FEEDBACK_RESOLVED_EVENT, "feedback_id", feedback_id) == [
        {"feedback_id": str(feedback_id)}
    ]
    assert job_run_count(stack) == job_runs  # its own event only, never a job_run

    assert run_cli("purge-pdfs").exit_code == 0
    assert path not in stored_blobs(stack, user)


@pytest.mark.usefixtures("parsed_upload")
def test_resolve_feedback_twice_reports_already_resolved(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    now = frozen_now(clock)
    user = uploader()
    _, feedback_id, _ = pinned_upload(stack, api_client, user)
    assert run_cli(RESOLVE_FEEDBACK, str(feedback_id)).exit_code == 0
    before = security_event_count(stack)
    clock.freeze(now + timedelta(hours=1))

    result = run_cli(RESOLVE_FEEDBACK, str(feedback_id))

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"] == {"already_resolved": 1}
    assert feedback_state(stack, feedback_id) == ("resolved", now)  # the first time is kept
    assert security_event_count(stack) == before


def test_resolve_feedback_unknown_id_is_not_found_and_exits_1(
    stack: Stack, run_cli: RunCli
) -> None:
    before = security_event_count(stack)

    result = run_cli(RESOLVE_FEEDBACK, str(uuid.uuid4()))

    assert (result.exit_code, result.summary["outcome"]) == (1, "partial")
    assert result.summary["counts"] == {"not_found": 1}
    assert security_event_count(stack) == before


@pytest.mark.usefixtures("parsed_upload")
def test_resolve_feedback_dry_run_changes_nothing(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    frozen_now(clock)
    user = uploader()
    _, feedback_id, _ = pinned_upload(stack, api_client, user)
    before = security_event_count(stack)

    result = run_cli(RESOLVE_FEEDBACK, str(feedback_id), "--dry-run")

    assert (result.exit_code, result.summary["counts"]) == (0, {"would_resolve": 1})
    assert feedback_state(stack, feedback_id) == ("open", None)
    assert security_event_count(stack) == before


def test_resolve_feedback_refuses_an_id_that_is_not_a_uuid() -> None:
    """typer refuses it before any run: a usage error (exit 2), no summary line."""
    result = CliRunner().invoke(cli.app, [RESOLVE_FEEDBACK, "not-a-uuid"])
    assert result.exit_code == 2
    assert result.stdout == ""


# --- clear-merchant-name ------------------------------------------------------------------


def test_clear_merchant_name_lets_two_new_reports_publish_again(
    stack: Stack,
    api_conn: Conn,
    make_user: MakeUser,
    merchant_key: MerchantKey,
    run_cli: RunCli,
) -> None:
    gstin, _ = merchant_key()
    assert gstin is not None
    squatted = "Squatted Kitchen"
    merchant_id = report_name(api_conn, make_user(), gstin, squatted)
    report_name(api_conn, make_user(), gstin, squatted)
    assert merchant_name(stack, merchant_id) == squatted
    job_runs = job_run_count(stack)

    with captured_logs() as stream:
        result = run_cli(CLEAR_MERCHANT_NAME, str(merchant_id))

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"] == {"cleared": 1}
    assert (merchant_name(stack, merchant_id), name_reports(stack, merchant_id)) == (None, 0)
    assert events(stack, MERCHANT_NAME_CLEARED_EVENT, "merchant_id", merchant_id) == [
        {"merchant_id": str(merchant_id), "old_name": squatted}
    ]
    assert job_run_count(stack) == job_runs
    # The old name goes only to the event's details, never to the log or the summary.
    assert squatted not in stream.getvalue() + result.stdout + result.stderr

    # One new report is not enough; a second user agreeing publishes again.
    report_name(api_conn, make_user(), gstin, "Real Kitchen")
    assert merchant_name(stack, merchant_id) is None
    report_name(api_conn, make_user(), gstin, "Real Kitchen")
    assert merchant_name(stack, merchant_id) == "Real Kitchen"


def test_clear_merchant_name_without_a_published_name_is_not_found(
    stack: Stack,
    api_conn: Conn,
    make_user: MakeUser,
    merchant_key: MerchantKey,
    run_cli: RunCli,
) -> None:
    """Nothing published (one report so far) answers as an unknown id does: nothing to clear,
    the pending report stays, no event, exit 1."""
    gstin, _ = merchant_key()
    assert gstin is not None
    merchant_id = report_name(api_conn, make_user(), gstin, "Pending Kitchen")
    before = security_event_count(stack)

    for target in (merchant_id, uuid.uuid4()):
        result = run_cli(CLEAR_MERCHANT_NAME, str(target))
        assert (result.exit_code, result.summary["outcome"]) == (1, "partial")
        assert result.summary["counts"] == {"not_found": 1}

    assert name_reports(stack, merchant_id) == 1
    assert security_event_count(stack) == before


def test_clear_merchant_name_dry_run_changes_nothing(
    stack: Stack,
    api_conn: Conn,
    make_user: MakeUser,
    merchant_key: MerchantKey,
    run_cli: RunCli,
) -> None:
    merchant_id = published_merchant(stack, api_conn, make_user, merchant_key, "Dry Kitchen")
    before = security_event_count(stack)

    result = run_cli(CLEAR_MERCHANT_NAME, str(merchant_id), "--dry-run")

    assert (result.exit_code, result.summary["counts"]) == (0, {"would_clear": 1})
    assert (merchant_name(stack, merchant_id), name_reports(stack, merchant_id)) == (
        "Dry Kitchen",
        2,
    )
    assert security_event_count(stack) == before


def test_clear_merchant_name_waits_on_a_concurrent_publish(
    stack: Stack,
    api_conn: Conn,
    make_user: MakeUser,
    merchant_key: MerchantKey,
    job_context: OpenJobContext,
) -> None:
    """A publish holds the merchant's lock until it commits. The clear takes the same lock, so it
    waits, then sees the name the publish committed and clears it. Without the lock it would
    read no name, answer `not_found`, and the squatted name would stay published."""
    gstin, _ = merchant_key()
    assert gstin is not None
    merchant_id = report_name(api_conn, make_user(), gstin, "Racing Kitchen")
    assert merchant_id is not None
    job = clear_merchant_name_job(merchant_id)

    def clear() -> dict[str, int]:
        with job_context(job) as context:
            return run_job(context, job).counts

    with ThreadPoolExecutor(max_workers=1) as executor:
        with api_conn.transaction():
            printed = Merchant(
                name_raw="Racing Kitchen", gstin=gstin, fssai=None, city=None, state=None
            )
            upsert_merchant(api_conn, Platform.ZOMATO, printed, make_user().id)
            cleared = executor.submit(clear)
            wait_until_blocked_on_a_lock(stack, MERCHANT_LOCK_QUERY)
        counts = cleared.result()

    assert counts == {"cleared": 1}
    assert (merchant_name(stack, merchant_id), name_reports(stack, merchant_id)) == (None, 0)


# --- inactivity-report --------------------------------------------------------------------


def test_inactivity_report_counts_only_accounts_idle_three_years(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli
) -> None:
    now = frozen_now(clock)
    idle, recent, deleting = uploader(), uploader(), uploader()
    set_last_active_at(stack, idle, now, "3 years 1 second")
    set_last_active_at(stack, recent, now, "3 years -1 second")
    set_last_active_at(stack, deleting, now, "3 years 1 second")
    tombstone(stack, deleting)
    before = (security_event_count(stack), last_active_at(stack, idle))

    listed = run_cli(INACTIVITY_REPORT, "--ids")
    counted = run_cli(INACTIVITY_REPORT)

    assert (listed.exit_code, listed.summary["outcome"]) == (0, "ok")
    ids = listed.summary["ids"]
    assert str(idle.id) in ids
    assert str(recent.id) not in ids and str(deleting.id) not in ids
    assert listed.summary["counts"] == {"inactive": len(ids)}
    assert ids == sorted(ids)
    # Without --ids, the count only.
    assert "ids" not in counted.summary
    assert counted.summary["counts"] == listed.summary["counts"]
    assert (security_event_count(stack), last_active_at(stack, idle)) == before


# --- activity -------------------------------------------------------------------------------


def test_a_correction_and_a_feedback_mark_the_user_active(
    stack: Stack,
    api_client: TestClient,
    api_conn: Conn,
    uploader: Uploader,
    printed_merchant: Callable[[], Merchant],
    clock: FakeClock,
) -> None:
    now = frozen_now(clock)
    user = uploader()
    order_id, invoice_id = ingested_order(
        stack, api_conn, user, outcome_of(COMBINED, printed_merchant(), new_order_id())
    )

    set_last_active_at(stack, user, now, "1 year")
    corrected = api_client.patch(
        f"/v1/orders/{order_id}",
        json={"merchant_name_raw": "My Dosa Place"},
        headers=auth_headers(user),
    )
    assert corrected.status_code == 200
    assert last_active_at(stack, user) == now

    set_last_active_at(stack, user, now, "1 year")
    reported = api_client.post(
        "/v1/feedback", json={"invoice_id": str(invoice_id)}, headers=auth_headers(user)
    )
    assert reported.status_code == 201
    assert last_active_at(stack, user) == now


# --- declarations -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "job",
    [
        resolve_feedback_job(uuid.uuid4()),
        clear_merchant_name_job(uuid.uuid4()),
        inactivity_report_job(list_ids=True),
    ],
    ids=lambda job: job.command,
)
def test_the_owner_tools_never_write_a_job_run(job: Any) -> None:
    """Their own audit event is the record (F3): no count is a change, so the runner never
    writes `job_run`; an id that names nothing is a failure (exit 1)."""
    assert job.changes == frozenset()
    expected = {FAILED} if job.command == INACTIVITY_REPORT else {FAILED, "not_found"}
    assert job.failures == expected
