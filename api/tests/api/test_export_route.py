"""`GET /v1/me/export`: everything the account holds, as one JSON download (M2c-1 spec 7.2).

What the export holds is pinned in `tests/db/test_export_build.py`; these tests pin the route:
its headers, its security event, money on the wire and its guards. Invoices are real uploads.
"""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.api.support import assert_error, security_event_subjects
from tests.db_harness import AuthAdmin, MakeUser, Stack, TestUser, admin_rows, auth_headers
from tests.fake_clock import FakeClock, frozen_now
from tests.upload_support import Uploader, uploaded

from app.config import Settings
from app.db.rate_limit import BUCKETS
from app.identity import subject_hash

pytestmark = pytest.mark.db

EXPORT_PATH = "/v1/me/export"
# The wire value, written out on purpose (not imported from the router): stored security
# events and their readers use the name.
EXPORT_REQUESTED_EVENT = "export_requested"
TOTALS = ("item_total", "discount_total", "fee_total", "tax_total", "grand_total")


def get_export(client: TestClient, user: TestUser) -> httpx.Response:
    return client.get(EXPORT_PATH, headers=auth_headers(user))


def test_export_answers_with_headers_and_event(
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

    r = get_export(api_client, user)

    assert r.status_code == 200
    assert r.headers["content-disposition"] == 'attachment; filename="food-spend-export.json"'
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["content-type"] == "application/json"
    body = r.json()
    assert body["schema_version"] == 1
    assert body["account"]["email"] == user.email
    assert datetime.fromisoformat(body["exported_at"]) == clock()
    [invoice] = body["tables"]["invoices"]
    assert invoice["id"] == str(invoice_id)
    assert invoice["snapshot"] is not None
    assert len(body["consent_audit"]) == 0  # the harness gave consent without an audit row
    _, subject = subject_hash(stack_settings, user.email)
    assert security_event_subjects(stack, EXPORT_REQUESTED_EVENT, r) == [subject]
    logs = log_output.getvalue()
    assert user.email not in logs
    assert str(invoice_id) not in logs


def test_money_is_integer_paise(
    api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    frozen_now(clock)
    user = uploader()
    uploaded(api_client, user)

    body = get_export(api_client, user).json()

    [order] = body["tables"]["orders"]
    for total in TOTALS:
        assert type(order[total]) is int
    amounts = [item["line_total"] for item in body["tables"]["order_items"]]
    amounts += [charge["amount"] for charge in body["tables"]["order_charges"]]
    assert amounts
    assert all(type(amount) is int for amount in amounts)


def test_pdfs_listed_with_held_until(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)

    body = get_export(api_client, user).json()

    [pdf] = body["pdfs"]
    assert pdf["invoice_id"] == str(invoice_id)
    assert pdf["pdf_deleted_at"] is None
    assert pdf["held_until"] is not None
    assert datetime.fromisoformat(pdf["held_until"]) == datetime.fromisoformat(
        pdf["pdf_expires_at"]
    )


def test_a_deleted_pdf_is_listed_as_not_held(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    frozen_now(clock)
    user = uploader()
    invoice_id = uploaded(api_client, user)
    admin_rows(
        stack,
        "update public.invoices set pdf_deleted_at = now() where id = %s returning id",
        (invoice_id,),
    )

    [pdf] = get_export(api_client, user).json()["pdfs"]

    assert pdf["invoice_id"] == str(invoice_id)
    assert pdf["pdf_deleted_at"] is not None
    assert pdf["held_until"] is None


def test_the_event_hashes_the_email_auth_holds_now(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    auth_admin: AuthAdmin,
    log_output: io.StringIO,
) -> None:
    """The account changed its email after the token was issued: the export names the address
    Auth holds now, and so does its event's subject hash (review M2), as the deletion's does."""
    user = uploader()
    current = auth_admin.change_email(user.id)

    r = get_export(api_client, user)

    assert r.status_code == 200
    assert r.json()["account"]["email"] == current
    _, subject = subject_hash(stack_settings, current)
    assert security_event_subjects(stack, EXPORT_REQUESTED_EVENT, r) == [subject]
    assert current not in log_output.getvalue()


def test_an_account_gone_from_auth_is_401(
    stack: Stack,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Auth no longer knows the user (a deletion finishing meanwhile): no export, no event."""
    frozen_now(clock)
    user = uploader()

    def no_such_user(_user_id: uuid.UUID) -> None:
        return None

    monkeypatch.setattr(api_app.state.auth_admin, "user_email", no_such_user)

    r = get_export(api_client, user)

    assert_error(r, 401, "unauthorized")
    assert "content-disposition" not in r.headers
    assert security_event_subjects(stack, EXPORT_REQUESTED_EVENT, r) == []


# What breaks the user's sealed data, by the error class the export logs for it.
UNOPENABLE = {
    "UserKeyMissing": "delete from public.user_keys where user_id = %s returning 1",
    "DecryptError": "update public.invoice_snapshots set ciphertext = '\\x00'::bytea"
    " where user_id = %s returning 1",
}


@pytest.mark.parametrize("error_type", UNOPENABLE)
def test_a_snapshot_that_does_not_open_is_500_logged_like_the_pdf_route(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    log_output: io.StringIO,
    error_type: str,
) -> None:
    """A missing key or a snapshot that does not decrypt is the 500 the PDF route and the
    invoice delete give (review M4): one log line with the error class, no stack, no event."""
    frozen_now(clock)
    user = uploader()
    uploaded(api_client, user)
    assert admin_rows(stack, UNOPENABLE[error_type], (user.id,)) != []

    r = get_export(api_client, user)

    assert_error(r, 500, "internal_error")
    logs = log_output.getvalue()
    assert "sealed invoice data could not be opened" in logs
    assert f'"error_type": "{error_type}"' in logs
    assert "unhandled error" not in logs
    assert security_event_subjects(stack, EXPORT_REQUESTED_EVENT, r) == []


def test_export_requires_consent(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_user: MakeUser,
    clock: FakeClock,
) -> None:
    frozen_now(clock)
    user = uploader()
    admin_rows(
        stack,
        "update public.profiles set consent_version = 'an older notice' where id = %s returning id",
        (user.id,),
    )

    for refused in (user, make_user()):
        r = get_export(api_client, refused)
        assert_error(r, 403, "consent_required")
        assert security_event_subjects(stack, EXPORT_REQUESTED_EVENT, r) == []


def test_export_rate_limited_after_5_per_day(
    stack: Stack, api_client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    assert BUCKETS["export"] == (5, timedelta(days=1))
    frozen_now(clock)
    user = uploader()
    for _ in range(5):
        assert get_export(api_client, user).status_code == 200

    r = get_export(api_client, user)

    assert_error(r, 429, "rate_limited")
    assert int(r.headers["Retry-After"]) > 0
    assert security_event_subjects(stack, EXPORT_REQUESTED_EVENT, r) == []
