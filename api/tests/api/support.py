"""Constants, assertions and row helpers shared by the API tests."""

import uuid
from datetime import timedelta
from typing import Any

import httpx
from fastapi.testclient import TestClient
from tests.db_harness import Stack, TestUser, admin_rows, auth_headers

from app.config import Settings

# The placeholder settings in conftest require app version 1.0.0.
CURRENT_VERSION = {"X-App-Version": "1.0.0"}
CONSENT_PATH = "/v1/consent"


def assert_error(response: httpx.Response, status: int, code: str) -> None:
    """The response is the error body with this status and code, for its own request ID."""
    assert response.status_code == status
    body = response.json()
    assert body["error"]["code"] == code
    assert body["error"]["request_id"] == response.headers["X-Request-ID"]


def without_request_id(response: httpx.Response) -> dict[str, Any]:
    """The error body's fields other than its request ID: what two refusals must share."""
    error = dict(response.json()["error"])
    del error["request_id"]
    return error


def backdate_upload(stack: Stack, invoice_id: uuid.UUID, by: timedelta) -> None:
    """The invoice was uploaded `by` earlier, so its PDF retention ends `by` earlier too."""
    admin_rows(
        stack,
        "update public.invoices set uploaded_at = uploaded_at - %(by)s,"
        " pdf_expires_at = pdf_expires_at - %(by)s where id = %(id)s returning id",
        {"by": by, "id": invoice_id},
    )


def backdate_pins(stack: Stack, invoice_id: uuid.UUID, by: timedelta) -> None:
    """The invoice's pins were made `by` earlier (as if the clock had moved on since)."""
    admin_rows(
        stack,
        "update public.parse_feedback set pinned_at = pinned_at - %s"
        " where invoice_id = %s and pinned_at is not null returning id",
        (by, invoice_id),
    )


def security_event_subjects(stack: Stack, event: str, response: httpx.Response) -> list[str | None]:
    """The subject hashes of the `event` rows the response's request wrote."""
    rows = admin_rows(
        stack,
        "select subject_hash from public.security_events where event = %s and request_id = %s",
        (event, response.headers["X-Request-ID"]),
    )
    return [subject for (subject,) in rows]


def consent_body(settings: Settings) -> dict[str, Any]:
    """A `POST /v1/consent` body that accepts the settings' current notice."""
    return {
        "notice_version": settings.consent_notice_version,
        "notice_sha256": settings.consent_notice_sha256,
        "age_confirmed": True,
    }


def consent(client: TestClient, settings: Settings, user: TestUser) -> None:
    """`user` accepts the current notice through the API (a `consent_audit` row too)."""
    response = client.post(CONSENT_PATH, json=consent_body(settings), headers=auth_headers(user))
    assert response.status_code == 200
