"""`GET /v1/invoices/{id}/pdf`: the owner's original PDF while it is held (M2c-1 spec 7.6).

Invoices are real uploads, so their sealed blobs are in the local Storage bucket. The clock is
the only fake, and it cannot be moved forward by days (the test users' tokens would expire):
time passing is set up in the rows instead (an invoice uploaded long ago, a pin made earlier).
"""

from __future__ import annotations

import base64
import io
import os
import uuid
from collections.abc import Callable
from datetime import timedelta

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from tests.api.support import assert_error, backdate_pins, without_request_id
from tests.db_harness import MakeUser, Stack, TestUser, admin_rows, auth_headers
from tests.fake_clock import FakeClock, frozen_now
from tests.fixtures.synth.generate import build_simple_pdf
from tests.upload_support import PARSED_PDF, Uploader, store_of, upload

from app.api.app import create_app
from app.config import Settings
from app.crypto.envelope import seal
from app.db.ingest import PDF_RETENTION
from app.db.rate_limit import BUCKETS
from app.storage import StorageError, open_invoice_store

pytestmark = pytest.mark.db

# The wire value, written out on purpose (not imported from the router): renaming the event
# there must fail these tests, since stored security events and their readers use the name.
PDF_VIEWED_EVENT = "pdf_viewed"


def pdf_url(invoice_id: uuid.UUID | str) -> str:
    return f"/v1/invoices/{invoice_id}/pdf"


def get_pdf(client: TestClient, user: TestUser, invoice_id: uuid.UUID | str) -> httpx.Response:
    return client.get(pdf_url(invoice_id), headers=auth_headers(user))


def uploaded(client: TestClient, user: TestUser, pdf: bytes = PARSED_PDF) -> uuid.UUID:
    """The id of the invoice that uploading `pdf` as `user` made (a new one)."""
    response = upload(client, user, pdf)
    assert response.status_code == 201
    return uuid.UUID(response.json()["invoice_id"])


def blob_path(stack: Stack, invoice_id: uuid.UUID) -> str:
    [(path,)] = admin_rows(
        stack, "select storage_path from public.invoices where id = %s", (invoice_id,)
    )
    return path


def backdate_upload(stack: Stack, invoice_id: uuid.UUID, by: timedelta) -> None:
    """The invoice was uploaded `by` earlier, so its PDF retention ends `by` earlier too."""
    admin_rows(
        stack,
        "update public.invoices set uploaded_at = uploaded_at - %(by)s,"
        " pdf_expires_at = pdf_expires_at - %(by)s where id = %(id)s returning id",
        {"by": by, "id": invoice_id},
    )


def pdf_viewed_events(stack: Stack, request_ids: set[str]) -> list[tuple[str | None]]:
    """The subject hashes of the `pdf_viewed` events written by these requests."""
    return admin_rows(
        stack,
        "select subject_hash from public.security_events where event = %s and request_id = any(%s)",
        (PDF_VIEWED_EVENT, list(request_ids)),
    )


# --- the golden path -----------------------------------------------------------------------


def test_owner_gets_the_original_pdf(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)

    r = get_pdf(api_client, user, invoice_id)

    assert r.status_code == 200
    assert r.content == PARSED_PDF
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["content-disposition"] == 'attachment; filename="invoice.pdf"'
    [(subject_hash,)] = pdf_viewed_events(stack, {r.headers["X-Request-ID"]})
    assert subject_hash is not None


def test_pinned_pdf_is_served_after_expiry(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    """A feedback pin holds the PDF past its 30-day retention (up to 60 days from the pin)."""
    frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)
    pin = api_client.post(
        "/v1/feedback",
        json={"invoice_id": str(invoice_id), "pin_pdf": True},
        headers=auth_headers(user),
    )
    assert pin.status_code == 201
    backdate_upload(stack, invoice_id, PDF_RETENTION + timedelta(days=1))
    backdate_pins(stack, invoice_id, PDF_RETENTION + timedelta(days=1))

    r = get_pdf(api_client, user, invoice_id)

    assert r.status_code == 200
    assert r.content == PARSED_PDF


# --- every "no PDF" case is the same 404 ---------------------------------------------------


def _failed(stack: Stack, client: TestClient, caller: TestUser, _: TestUser) -> uuid.UUID:
    return uploaded(client, caller, build_simple_pdf(["Not an invoice at all"]))


def _expired(stack: Stack, client: TestClient, caller: TestUser, _: TestUser) -> uuid.UUID:
    invoice_id = uploaded(client, caller)
    backdate_upload(stack, invoice_id, PDF_RETENTION + timedelta(days=1))
    return invoice_id


def _pdf_deleted(stack: Stack, client: TestClient, caller: TestUser, _: TestUser) -> uuid.UUID:
    invoice_id = uploaded(client, caller)
    admin_rows(
        stack,
        "update public.invoices set pdf_deleted_at = now() where id = %s returning id",
        (invoice_id,),
    )
    return invoice_id


def _another_users(stack: Stack, client: TestClient, _: TestUser, other: TestUser) -> uuid.UUID:
    return uploaded(client, other)  # held, but not the caller's


type MakeUnheld = Callable[[Stack, TestClient, TestUser, TestUser], uuid.UUID]


@pytest.mark.parametrize(
    "make_unheld",
    [_failed, _expired, _pdf_deleted, _another_users],
    ids=["failed", "expired", "pdf-deleted", "another-users"],
)
def test_no_pdf_is_404(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    make_unheld: MakeUnheld,
) -> None:
    """The answer never says which case it is: each is the body a random ID gets."""
    frozen_now(clock)
    caller, other = uploader(), uploader()
    invoice_id = make_unheld(stack, api_client, caller, other)
    missing = get_pdf(api_client, caller, uuid.uuid4())

    r = get_pdf(api_client, caller, invoice_id)

    assert_error(r, 404, "not_found")
    assert without_request_id(r) == without_request_id(missing)
    assert "content-disposition" not in r.headers
    assert pdf_viewed_events(stack, {r.headers["X-Request-ID"]}) == []


def test_held_pdf_with_missing_blob_is_404(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    log_output: io.StringIO,
) -> None:
    frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)
    path = blob_path(stack, invoice_id)
    with open_invoice_store(stack_settings) as store:
        store.delete(path)

    r = get_pdf(api_client, user, invoice_id)

    assert_error(r, 404, "not_found")
    logs = log_output.getvalue()
    assert "held invoice pdf missing from storage" in logs
    assert path not in logs
    assert pdf_viewed_events(stack, {r.headers["X-Request-ID"]}) == []


def test_blob_that_fails_to_open_is_500(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    log_output: io.StringIO,
) -> None:
    frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)
    path = blob_path(stack, invoice_id)
    with open_invoice_store(stack_settings) as store:
        store.delete(path)
        store.put(path, seal(os.urandom(32), b"%PDF-1.4 someone else's", b"other aad"))

    r = get_pdf(api_client, user, invoice_id)

    assert_error(r, 500, "internal_error")
    assert b"%PDF" not in r.content
    logs = log_output.getvalue()
    assert "DecryptError" in logs
    assert path not in logs
    assert pdf_viewed_events(stack, {r.headers["X-Request-ID"]}) == []


def test_a_user_key_that_does_not_unwrap_is_500(
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    log_output: io.StringIO,
) -> None:
    """The master key under the stored kid is not the one that wrapped the user's DEK."""
    frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)
    kid = stack_settings.active_master_kid
    other_master = SecretStr(base64.b64encode(os.urandom(32)).decode())
    rekeyed = stack_settings.model_copy(update={"invoice_master_keys": {kid: other_master}})

    with TestClient(create_app(rekeyed, clock=clock)) as rekeyed_client:
        r = get_pdf(rekeyed_client, user, invoice_id)

    assert_error(r, 500, "internal_error")
    assert "DecryptError" in log_output.getvalue()


def test_a_held_pdf_without_a_user_key_is_500(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    log_output: io.StringIO,
) -> None:
    frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)
    admin_rows(stack, "delete from public.user_keys where user_id = %s returning 1", (user.id,))

    r = get_pdf(api_client, user, invoice_id)

    assert_error(r, 500, "internal_error")
    assert "NoUserKey" in log_output.getvalue()
    assert pdf_viewed_events(stack, {r.headers["X-Request-ID"]}) == []


def test_a_storage_failure_is_500(
    stack: Stack,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only a missing object is a 404: any other Storage failure is an error, not "no PDF"."""
    frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)

    def failing_get(_path: str) -> bytes:
        raise StorageError("get", 503, "SlowDown")

    monkeypatch.setattr(store_of(api_app), "get", failing_get)

    r = get_pdf(api_client, user, invoice_id)

    assert_error(r, 500, "internal_error")
    assert pdf_viewed_events(stack, {r.headers["X-Request-ID"]}) == []


# --- guards --------------------------------------------------------------------------------


def test_pdf_requires_consent(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_user: MakeUser,
    clock: FakeClock,
) -> None:
    frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)
    admin_rows(
        stack,
        "update public.profiles set consent_version = 'an older notice' where id = %s returning id",
        (user.id,),
    )

    assert_error(get_pdf(api_client, user, invoice_id), 403, "consent_required")
    assert_error(get_pdf(api_client, make_user(), uuid.uuid4()), 403, "consent_required")


def test_pdf_rate_limited_after_60(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    assert BUCKETS["pdf"] == (60, timedelta(hours=1))
    frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)
    # 60 views already counted in the current window (faked through the row).
    admin_rows(
        stack,
        "insert into public.rate_limits (user_id, bucket, window_start, count)"
        " values (%s, 'pdf', now(), 60) returning count",
        (user.id,),
    )

    r = get_pdf(api_client, user, invoice_id)

    assert_error(r, 429, "rate_limited")
    assert int(r.headers["Retry-After"]) > 0
    assert pdf_viewed_events(stack, {r.headers["X-Request-ID"]}) == []
