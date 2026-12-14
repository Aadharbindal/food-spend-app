"""`POST /v1/feedback`: "Something's wrong" reports and their 60-day PDF pins (M2c-1 spec 7.5).

The invoices are written straight into the local database as the superuser (test setup): the
route only reads their status and PDF columns, so no upload or parse is needed. The clock is
the only fake. It cannot be moved forward by days (the test users' tokens would expire), so
time passing is set up in the rows instead: an invoice uploaded long ago, a pin made earlier.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from tests.api.support import assert_error, backdate_pins, without_request_id
from tests.db_harness import (
    MakeUser,
    Stack,
    TestUser,
    admin_rows,
    auth_headers,
    tombstone,
)
from tests.fake_clock import FakeClock, frozen_now
from tests.upload_support import Uploader

from app.api.routers import feedback as feedback_router
from app.db.ingest import PDF_RETENTION
from app.db.rate_limit import BUCKETS
from app.parsers.models import ReviewReason
from app.storage import storage_path

FEEDBACK_PATH = "/v1/feedback"
RESPONSE_FIELDS = {"feedback_id", "status", "pinned_at"}


def make_invoice(
    stack: Stack, user: TestUser, uploaded_at: datetime, status: str = "parsed"
) -> uuid.UUID:
    """An invoice of `user` as the upload leaves it, uploaded at `uploaded_at`: a parsed or
    needs-review one keeps its PDF for `PDF_RETENTION`; a failed or processing one keeps none."""
    invoice_id = uuid.uuid4()
    kept = status in ("parsed", "needs_review")
    admin_rows(
        stack,
        "insert into public.invoices (id, user_id, sha256, status, error_code, review_reasons,"
        " snapshot_status, storage_path, uploaded_at, pdf_expires_at)"
        " values (%s, %s, %s, %s, %s, %s::public.review_reason[], %s, %s, %s, %s) returning id",
        (
            invoice_id,
            user.id,
            uuid.uuid4().hex * 2,  # 64 hex characters, unique per invoice
            status,
            "pdf_unprocessable" if status == "failed" else None,
            [ReviewReason.NEW_FINGERPRINT.value] if status == "needs_review" else [],
            "stored" if kept else None,
            storage_path(user.id, invoice_id, uploaded_at) if kept else None,
            uploaded_at,
            uploaded_at + PDF_RETENTION if kept else None,
        ),
    )
    return invoice_id


def send_feedback(
    client: TestClient, user: TestUser, invoice_id: uuid.UUID, **fields: Any
) -> httpx.Response:
    return client.post(
        FEEDBACK_PATH,
        json={"invoice_id": str(invoice_id), **fields},
        headers=auth_headers(user),
    )


def feedback_rows(stack: Stack, user: TestUser) -> list[dict[str, Any]]:
    rows = admin_rows(
        stack,
        "select to_jsonb(f) from public.parse_feedback f where user_id = %s order by created_at",
        (user.id,),
    )
    return [row[0] for row in rows]


# --- the golden path -----------------------------------------------------------------------


@pytest.mark.db
def test_feedback_without_pin_is_201_open(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    user = uploader()
    invoice_id = make_invoice(stack, user, frozen_now(clock))

    r = send_feedback(api_client, user, invoice_id, field_path="items[0].name", note="wrong dish")

    assert r.status_code == 201 and r.json()["status"] == "open" and r.json()["pinned_at"] is None
    assert set(r.json()) == RESPONSE_FIELDS
    assert r.headers["cache-control"] == "no-store"
    [row] = feedback_rows(stack, user)
    assert row["id"] == r.json()["feedback_id"]
    assert (row["invoice_id"], row["field_path"], row["note"], row["status"]) == (
        str(invoice_id),
        "items[0].name",
        "wrong dish",
        "open",
    )
    assert row["pinned_at"] is None


@pytest.mark.db
def test_pin_on_a_held_pdf_sets_pinned_at(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    user = uploader()
    invoice_id = make_invoice(stack, user, frozen_now(clock))

    r = send_feedback(api_client, user, invoice_id, pin_pdf=True)

    assert r.status_code == 201
    assert datetime.fromisoformat(r.json()["pinned_at"]) == clock()
    [row] = feedback_rows(stack, user)
    assert datetime.fromisoformat(row["pinned_at"]) == clock()


@pytest.mark.db
def test_repin_keeps_the_earliest_pinned_at(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    user = uploader()
    now = frozen_now(clock)
    invoice_id = make_invoice(stack, user, now)
    assert send_feedback(api_client, user, invoice_id, pin_pdf=True).status_code == 201
    backdate_pins(stack, invoice_id, timedelta(days=5))

    second = send_feedback(api_client, user, invoice_id, pin_pdf=True)

    assert second.status_code == 201
    assert datetime.fromisoformat(second.json()["pinned_at"]) == now - timedelta(days=5)
    pins = [datetime.fromisoformat(row["pinned_at"]) for row in feedback_rows(stack, user)]
    assert pins == [now - timedelta(days=5)] * 2


@pytest.mark.db
def test_an_open_pin_keeps_an_expired_pdf_pinnable(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    """The pin, not the 30-day retention, holds the PDF: a later pin is still accepted after
    the retention ended, and takes the first pin's time."""
    user = uploader()
    now = frozen_now(clock)
    invoice_id = make_invoice(stack, user, now - PDF_RETENTION + timedelta(days=1))
    assert send_feedback(api_client, user, invoice_id, pin_pdf=True).status_code == 201
    backdate_pins(stack, invoice_id, timedelta(days=2))  # the PDF expired a day ago

    later = send_feedback(api_client, user, invoice_id, pin_pdf=True)

    assert later.status_code == 201
    assert datetime.fromisoformat(later.json()["pinned_at"]) == now - timedelta(days=2)


@pytest.mark.db
def test_a_pin_past_the_60_day_cap_no_longer_holds_the_pdf(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    user = uploader()
    now = frozen_now(clock)
    invoice_id = make_invoice(stack, user, now - timedelta(days=61))
    assert send_feedback(api_client, user, invoice_id).status_code == 201
    admin_rows(
        stack,
        "update public.parse_feedback set pinned_at = %s where invoice_id = %s returning id",
        (now - timedelta(days=61), invoice_id),
    )

    r = send_feedback(api_client, user, invoice_id, pin_pdf=True)

    assert_error(r, 409, "pdf_not_available")
    assert len(feedback_rows(stack, user)) == 1


@pytest.mark.db
def test_pin_on_a_needs_review_invoice_with_a_held_pdf_is_201(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    user = uploader()
    invoice_id = make_invoice(stack, user, frozen_now(clock), status="needs_review")

    r = send_feedback(api_client, user, invoice_id, pin_pdf=True)

    assert r.status_code == 201
    assert datetime.fromisoformat(r.json()["pinned_at"]) == clock()


# --- refusals ------------------------------------------------------------------------------


def _fail(stack: Stack, user: TestUser, clock: FakeClock) -> uuid.UUID:
    return make_invoice(stack, user, frozen_now(clock), status="failed")


def _expire(stack: Stack, user: TestUser, clock: FakeClock) -> uuid.UUID:
    return make_invoice(stack, user, frozen_now(clock) - PDF_RETENTION - timedelta(seconds=1))


def _delete_pdf(stack: Stack, user: TestUser, clock: FakeClock) -> uuid.UUID:
    invoice_id = make_invoice(stack, user, frozen_now(clock))
    admin_rows(
        stack,
        "update public.invoices set pdf_deleted_at = %s where id = %s returning id",
        (clock(), invoice_id),
    )
    return invoice_id


@pytest.mark.db
@pytest.mark.parametrize(
    "make_unheld", [_fail, _expire, _delete_pdf], ids=["failed", "expired", "deleted"]
)
def test_pin_refused_when_pdf_not_held(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    make_unheld: Any,
) -> None:
    user = uploader()
    invoice_id = make_unheld(stack, user, clock)

    r = send_feedback(api_client, user, invoice_id, pin_pdf=True, note="please check")

    assert r.status_code == 409 and r.json()["error"]["code"] == "pdf_not_available"
    assert feedback_rows(stack, user) == []


@pytest.mark.db
def test_pin_on_a_processing_invoice_is_409(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    """Nothing is parsed yet, so there is no result to report on and no PDF to keep."""
    user = uploader()
    invoice_id = make_invoice(stack, user, frozen_now(clock), status="processing")

    r = send_feedback(api_client, user, invoice_id, pin_pdf=True)

    assert_error(r, 409, "pdf_not_available")
    assert feedback_rows(stack, user) == []


@pytest.mark.db
def test_feedback_without_pin_is_accepted_when_pdf_not_held(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    """Only a pin needs the PDF: a failed invoice can still be reported."""
    user = uploader()
    invoice_id = _fail(stack, user, clock)

    r = send_feedback(api_client, user, invoice_id, note="it failed")

    assert r.status_code == 201
    assert len(feedback_rows(stack, user)) == 1


@pytest.mark.db
def test_feedback_on_another_users_invoice_is_404(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    user_a, user_b = uploader(), uploader()
    invoice_b = make_invoice(stack, user_b, frozen_now(clock))
    before = feedback_rows(stack, user_b)

    for fields in ({}, {"pin_pdf": True}):
        r = send_feedback(api_client, user_a, invoice_b, **fields)
        assert_error(r, 404, "not_found")
    missing = send_feedback(api_client, user_a, uuid.uuid4())

    assert_error(missing, 404, "not_found")
    assert feedback_rows(stack, user_a) == []
    assert feedback_rows(stack, user_b) == before


@pytest.mark.db
def test_feedback_text_with_nul_or_surrogate_is_422(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    user = uploader()
    invoice_id = make_invoice(stack, user, frozen_now(clock))

    nul = send_feedback(api_client, user, invoice_id, note="a\u0000b")
    nul_path = send_feedback(api_client, user, invoice_id, field_path="a\u0000b")
    # A lone surrogate cannot be encoded by httpx's JSON encoder, so the body is sent raw.
    raw = '{"invoice_id": "%s", "note": "\\ud800"}' % invoice_id  # noqa: UP031 - raw JSON
    surrogate = api_client.post(
        FEEDBACK_PATH,
        content=raw.encode(),
        headers={**auth_headers(user), "Content-Type": "application/json"},
    )

    for r in (nul, nul_path, surrogate):
        assert_error(r, 422, "validation_error")
    assert feedback_rows(stack, user) == []


@pytest.mark.db
def test_note_over_2000_chars_is_422(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    user = uploader()
    invoice_id = make_invoice(stack, user, frozen_now(clock))

    assert send_feedback(api_client, user, invoice_id, note="x" * 2000).status_code == 201
    assert_error(
        send_feedback(api_client, user, invoice_id, note="x" * 2001), 422, "validation_error"
    )
    assert_error(
        send_feedback(api_client, user, invoice_id, field_path="x" * 201), 422, "validation_error"
    )
    assert len(feedback_rows(stack, user)) == 1


@pytest.mark.db
@pytest.mark.parametrize(
    "extra",
    [{"pin_pdf": 1}, {"pin_pdf": "true"}, {"unknown": 1}],
    ids=["int-pin", "string-pin", "unknown-field"],
)
def test_body_is_strict(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    extra: dict[str, Any],
) -> None:
    user = uploader()
    invoice_id = make_invoice(stack, user, frozen_now(clock))

    assert_error(send_feedback(api_client, user, invoice_id, **extra), 422, "validation_error")
    assert feedback_rows(stack, user) == []


# --- guards --------------------------------------------------------------------------------


@pytest.mark.db
def test_feedback_requires_consent(
    stack: Stack, api_client: TestClient, make_user: MakeUser, clock: FakeClock
) -> None:
    user = make_user()  # signed in, no consent
    invoice_id = make_invoice(stack, user, frozen_now(clock))

    assert_error(send_feedback(api_client, user, invoice_id), 403, "consent_required")
    assert feedback_rows(stack, user) == []


@pytest.mark.db
def test_feedback_rate_limited_after_30(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    assert BUCKETS["feedback"] == (30, timedelta(hours=1))
    user = uploader()
    invoice_id = make_invoice(stack, user, frozen_now(clock))
    # 30 calls already counted in the current window (faked through the row).
    admin_rows(
        stack,
        "insert into public.rate_limits (user_id, bucket, window_start, count)"
        " values (%s, 'feedback', now(), 30) returning count",
        (user.id,),
    )

    r = send_feedback(api_client, user, invoice_id)

    assert_error(r, 429, "rate_limited")
    assert int(r.headers["Retry-After"]) > 0
    assert feedback_rows(stack, user) == []


@pytest.mark.db
def test_feedback_tombstoned_after_auth_is_401(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The account deletion lands after `current_caller` let the request in: the profile lock
    refuses it, and the answer is the 401 `current_caller` gives a tombstoned caller."""
    user = uploader()
    invoice_id = make_invoice(stack, user, frozen_now(clock))
    record_feedback = feedback_router.record_feedback

    def tombstoned_first(*args: Any, **kwargs: Any) -> Any:
        tombstone(stack, user)
        return record_feedback(*args, **kwargs)

    monkeypatch.setattr(feedback_router, "record_feedback", tombstoned_first)

    r = send_feedback(api_client, user, invoice_id, pin_pdf=True)
    elsewhere = send_feedback(api_client, user, invoice_id)  # refused by current_caller

    for response in (r, elsewhere):
        assert_error(response, 401, "unauthorized")
        assert response.headers["WWW-Authenticate"] == "Bearer"
    assert without_request_id(r) == without_request_id(elsewhere)
    assert feedback_rows(stack, user) == []
