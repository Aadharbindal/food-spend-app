"""`POST /v1/invoices`: the atomic, idempotent, encrypted upload (foundation 7.3, M2 design 7.9).

Everything runs against the local stack: the real sandboxed parser, Postgres and Storage. The
only fakes are the clock and fault injection (a parse stub that fails or spies, a fault hook
that raises at a named step). PDFs are the synthetic fixtures; nothing comes from `samples/`.
Every blob a test's users stored is deleted afterwards (`uploader`).
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import threading
import uuid
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast

import anyio
import httpx
import psycopg
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from tests.api.support import assert_error
from tests.db_harness import (
    LOCK_WAIT_SECONDS,
    MakeUser,
    Stack,
    TestUser,
    admin_rows,
    auth_headers,
    connect_as_api,
    single_connection_pool,
    tombstone,
    wait_until,
)
from tests.fake_clock import FakeClock, frozen_now
from tests.fixtures.hostile.build import not_a_pdf, oversized, pages
from tests.fixtures.synth.generate import build_simple_pdf
from tests.order_support import count_for_user, invoice_state
from tests.upload_support import (
    PARSED_PDF,
    UPLOAD_PATH,
    ParseStub,
    Uploader,
    fault_at,
    other_bytes,
    parsed_outcome,
    postgrest,
    store_of,
    stored_blobs,
    upload,
)

from app.api import upload as flow
from app.api.admission import AdmissionGate
from app.api.state import RequestContext
from app.config import Settings
from app.crypto.envelope import InvoiceBlob, invoice_aad, open_sealed
from app.crypto.keys import get_or_create_user_key
from app.db.ingest import FAULT_POINTS, PDF_RETENTION
from app.identity import Caller
from app.parsers.models import FileKind
from app.parsers.pipeline import ErrorCode, ParseOutcome
from app.parsers.sandbox import PDF_MAGIC, SandboxLimits, parse_pdf_sandboxed
from app.storage import (
    MAX_PDF_BYTES,
    StorageError,
    storage_path,
)

RESPONSE_FIELDS = {"invoice_id", "status", "error_code", "review_reasons", "order_id", "duplicate"}
BOUNDARY = "fsa-test-boundary"
CHUNK_BYTES = 64 * 1024


# --- fixtures and helpers ------------------------------------------------------------------


def invoices_of(stack: Stack, user: TestUser) -> list[dict[str, Any]]:
    rows = admin_rows(
        stack, "select to_jsonb(i) from public.invoices i where user_id = %s", (user.id,)
    )
    return [row[0] for row in rows]


class CountingBody:
    """A request body streamed in `CHUNK_BYTES` chunks that counts what the server pulled."""

    def __init__(self, *parts: bytes) -> None:
        self._data = b"".join(parts)
        self.sent = 0

    @property
    def size(self) -> int:
        return len(self._data)

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for start in range(0, len(self._data), CHUNK_BYTES):
            chunk = self._data[start : start + CHUNK_BYTES]
            self.sent += len(chunk)
            yield chunk


def part_head(name: str = "file", content_type: str = "application/pdf") -> bytes:
    return (
        f"--{BOUNDARY}\r\n"
        f'Content-Disposition: form-data; name="{name}"; filename="invoice.pdf"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode()


# Ends the last part's content and closes the body.
CLOSING = f"\r\n--{BOUNDARY}--\r\n".encode()


def multipart(*parts: tuple[str, bytes]) -> bytes:
    """A complete multipart body with these (field name, content) parts."""
    body = b"\r\n".join(part_head(name) + data for name, data in parts)
    return body + CLOSING


def stream_upload(
    app: FastAPI, user: TestUser, body: CountingBody, headers: dict[str, str] | None = None
) -> httpx.Response:
    """Posts `body` through httpx's ASGI transport, which pulls one chunk per `receive`, so
    `body.sent` is what the app read (TestClient reads the whole body before the app runs)."""

    async def run() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.post(
                UPLOAD_PATH,
                content=body,
                headers={
                    **auth_headers(user),
                    "Content-Type": f"multipart/form-data; boundary={BOUNDARY}",
                    **(headers or {}),
                },
            )

    return anyio.run(run)


# --- the golden path -----------------------------------------------------------------------


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_upload_parsed_end_to_end(
    stack: Stack,
    stack_settings: Settings,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
) -> None:
    user = uploader()
    now = frozen_now(clock)

    response = upload(api_client, user)

    assert response.status_code == 201
    body = response.json()
    assert set(body) == RESPONSE_FIELDS
    assert (body["status"], body["error_code"], body["duplicate"]) == ("parsed", None, False)
    assert body["review_reasons"] == []
    invoice_id = uuid.UUID(body["invoice_id"])
    # The order is the user's own, readable with their token through PostgREST.
    [order] = postgrest(stack, user, "orders", body["order_id"])
    assert order["user_id"] == str(user.id)
    [invoice] = invoices_of(stack, user)
    path = storage_path(user.id, invoice_id, now)
    assert (invoice["id"], invoice["status"], invoice["storage_path"]) == (
        str(invoice_id),
        "parsed",
        path,
    )
    assert invoice["sha256"] == hashlib.sha256(PARSED_PDF).hexdigest()
    assert datetime.fromisoformat(invoice["uploaded_at"]) == now
    assert datetime.fromisoformat(invoice["pdf_expires_at"]) == now + PDF_RETENTION
    assert stored_blobs(stack, user) == [path]
    # The stored object is the PDF sealed under the user's key, bound to this invoice.
    blob = store_of(api_app).get(path)
    assert not blob.startswith(PDF_MAGIC)
    with connect_as_api(stack) as conn:
        key = get_or_create_user_key(conn, stack_settings, user.id)
    pdf_aad = invoice_aad(InvoiceBlob.PDF, invoice_id, user.id, key.dek_id)
    assert open_sealed(key.dek, blob, pdf_aad) == PARSED_PDF
    assert count_for_user(stack, "invoice_snapshots", user) == 1


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_duplicate_returns_stored_result(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    first = upload(api_client, user).json()

    second = upload(api_client, user)

    assert second.status_code == 200
    assert second.json() == first | {"duplicate": True}
    assert len(invoices_of(stack, user)) == 1


@pytest.mark.db
@pytest.mark.parametrize(
    "code",
    [
        ErrorCode.PDF_UNPROCESSABLE,
        ErrorCode.NOT_SUPPORTED_INVOICE,
        ErrorCode.UNSUPPORTED_INVOICE_TYPE,
    ],
)
def test_retryable_failure_is_reparsed(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    parse_stub: ParseStub,
    code: ErrorCode,
) -> None:
    """A timeout or crash is not the file's fault, and a kind of invoice we did not know may be
    known by now: the same bytes are parsed again on the same row."""
    user = uploader()
    parse_stub(lambda _pdf: ParseOutcome.failed(code))
    first = upload(api_client, user).json()
    assert (first["status"], first["error_code"]) == ("failed", code)
    parse_stub(parse_pdf_sandboxed)

    second = upload(api_client, user)

    assert second.status_code == 201
    body = second.json()
    assert (body["invoice_id"], body["status"], body["duplicate"]) == (
        first["invoice_id"],
        "parsed",
        False,
    )
    [invoice] = invoices_of(stack, user)
    assert (invoice["status"], invoice["error_code"]) == ("parsed", None)


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_a_retry_at_the_same_instant_never_shares_a_claim(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    monkeypatch: pytest.MonkeyPatch,
    clock: FakeClock,
) -> None:
    """A claim's `uploaded_at` is its token: a retry at the instant of the failed attempt would
    take the same token (and blob path), so it gets the stored result instead. One microsecond
    later the row is claimed again."""
    user = uploader()
    frozen_now(clock)
    fault_at(monkeypatch, "after_put")
    failed = upload(api_client, user)
    assert_error(failed, 500, "internal_error")
    [invoice] = invoices_of(stack, user)
    invoice_id = uuid.UUID(invoice["id"])
    assert (invoice["status"], invoice["error_code"]) == ("failed", "pdf_unprocessable")
    first_claim = invoice["uploaded_at"]
    monkeypatch.setattr(flow, "inject_fault", lambda _point: None)

    r = upload(api_client, user)

    assert r.status_code == 200 and r.json()["duplicate"] is True
    assert invoice_state(stack, invoice_id)["uploaded_at"] == first_claim
    clock.advance(timedelta(microseconds=1))
    retry = upload(api_client, user)
    assert retry.status_code == 201
    assert (retry.json()["invoice_id"], retry.json()["status"]) == (str(invoice_id), "parsed")


@pytest.mark.db
def test_deterministic_failure_is_returned(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    too_many_pages = pages(11)

    first = upload(api_client, user, too_many_pages)
    second = upload(api_client, user, too_many_pages)

    assert first.status_code == 201
    assert first.json() == {
        "invoice_id": first.json()["invoice_id"],
        "status": "failed",
        "error_code": "too_many_pages",
        "review_reasons": [],
        "order_id": None,
        "duplicate": False,
    }
    assert second.status_code == 200
    assert second.json() == first.json() | {"duplicate": True}
    [invoice] = invoices_of(stack, user)
    assert invoice["storage_path"] is None
    assert stored_blobs(stack, user) == []


@pytest.mark.db
def test_failed_invoice_stores_no_pdf(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()

    response = upload(api_client, user, build_simple_pdf(["Not an invoice at all"]))

    assert response.status_code == 201
    assert (response.json()["status"], response.json()["error_code"]) == (
        "failed",
        "not_supported_invoice",
    )
    [invoice] = invoices_of(stack, user)
    assert (invoice["status"], invoice["storage_path"], invoice["pdf_expires_at"]) == (
        "failed",
        None,
        None,
    )
    assert stored_blobs(stack, user) == []
    assert count_for_user(stack, "invoice_snapshots", user) == 0
    assert count_for_user(stack, "orders", user) == 0


# --- size, type and body shape ---------------------------------------------------------------


@pytest.mark.db
def test_file_too_large_is_rejected_before_buffering(
    stack: Stack, api_app: FastAPI, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    head = part_head()
    # More than the server should ever pull: the whole body is 1 MiB past the cap.
    body = CountingBody(head, oversized(MAX_PDF_BYTES + 1), b"\x00" * (1024 * 1024), CLOSING)

    response = stream_upload(api_app, user, body)

    assert_error(response, 413, "file_too_large")
    assert body.sent <= flow.MAX_REQUEST_BYTES + CHUNK_BYTES
    assert body.sent < body.size
    assert invoices_of(stack, user) == []


@pytest.mark.db
def test_declared_content_length_over_the_cap_is_rejected_unread(
    stack: Stack, api_app: FastAPI, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    body = CountingBody(part_head(), PARSED_PDF, CLOSING)

    response = stream_upload(
        api_app, user, body, {"Content-Length": str(flow.MAX_REQUEST_BYTES + 1)}
    )

    assert_error(response, 413, "file_too_large")
    assert body.sent == 0
    assert invoices_of(stack, user) == []


@pytest.mark.db
def test_request_over_the_cap_is_rejected_while_streaming(
    stack: Stack, api_app: FastAPI, api_client: TestClient, uploader: Uploader
) -> None:
    """The file part is small, but the request goes on past the request cap (an epilogue after
    the closing boundary): the server stops reading there."""
    user = uploader()
    epilogue = b"x" * (flow.MAX_REQUEST_BYTES + 1024 * 1024)
    body = CountingBody(part_head(), PARSED_PDF, CLOSING, epilogue)

    response = stream_upload(api_app, user, body)

    assert_error(response, 413, "file_too_large")
    assert body.sent <= flow.MAX_REQUEST_BYTES + CHUNK_BYTES
    assert invoices_of(stack, user) == []


@pytest.mark.db
def test_exactly_5_mib_is_accepted_for_size(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()

    response = upload(api_client, user, oversized(MAX_PDF_BYTES))

    # Not refused for its size; the parser then cannot read it, which is fine.
    assert response.status_code == 201
    assert response.json()["status"] == "failed"
    assert response.json()["error_code"] != "file_too_large"


@pytest.mark.db
def test_not_a_pdf_is_415_and_creates_no_row(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    request_id = str(uuid.uuid4())

    response = upload(api_client, user, not_a_pdf(), request_id=request_id)

    assert_error(response, 415, "not_a_pdf")
    assert invoices_of(stack, user) == []
    [(event, subject_hash)] = admin_rows(
        stack,
        "select event, subject_hash from public.security_events where request_id = %s",
        (request_id,),
    )
    assert event == "pdf_rejected"
    assert subject_hash is not None


@pytest.mark.db
def test_octet_stream_with_pdf_magic_is_accepted(
    api_client: TestClient, uploader: Uploader
) -> None:
    response = upload(api_client, uploader(), content_type="application/octet-stream")
    assert response.status_code == 201
    assert response.json()["status"] == "parsed"


def _json_body(client: TestClient, user: TestUser) -> httpx.Response:
    return client.post(UPLOAD_PATH, json={"file": "x"}, headers=auth_headers(user))


def _multipart_body(client: TestClient, user: TestUser, body: bytes) -> httpx.Response:
    headers = {
        **auth_headers(user),
        "Content-Type": f"multipart/form-data; boundary={BOUNDARY}",
    }
    return client.post(UPLOAD_PATH, content=body, headers=headers)


@pytest.mark.db
@pytest.mark.parametrize(
    "send",
    [
        _json_body,
        lambda client, user: _multipart_body(client, user, multipart(("other", PARSED_PDF))),
        lambda client, user: _multipart_body(
            client, user, multipart(("file", PARSED_PDF), ("file", PARSED_PDF))
        ),
        lambda client, user: _multipart_body(
            client, user, multipart(("file", PARSED_PDF), ("note", b"hi"))
        ),
        # The closing boundary never comes: the body was cut short.
        lambda client, user: _multipart_body(client, user, part_head() + PARSED_PDF),
        # A part without a Content-Disposition name.
        lambda client, user: _multipart_body(
            client,
            user,
            f"--{BOUNDARY}\r\nContent-Type: application/pdf\r\n\r\n".encode()
            + PARSED_PDF
            + CLOSING,
        ),
        lambda client, user: _multipart_body(client, user, b"garbage without boundaries"),
        lambda client, user: client.post(
            UPLOAD_PATH,
            content=multipart(("file", PARSED_PDF)),
            headers={**auth_headers(user), "Content-Type": "multipart/form-data"},
        ),
        lambda client, user: client.post(
            UPLOAD_PATH,
            content=multipart(("file", PARSED_PDF)),
            headers={
                **auth_headers(user),
                "Content-Type": f"multipart/form-data; boundary={'b' * 300}",
            },
        ),
    ],
    ids=[
        "json",
        "no file part",
        "two file parts",
        "extra part",
        "truncated",
        "unnamed part",
        "malformed",
        "no boundary",
        "boundary too long",
    ],
)
def test_a_body_that_is_not_one_file_part_is_refused(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    send: Callable[[TestClient, TestUser], httpx.Response],
) -> None:
    user = uploader()
    assert_error(send(api_client, user), 422, "validation_error")
    assert invoices_of(stack, user) == []


# --- guards --------------------------------------------------------------------------------


@pytest.mark.db
def test_upload_requires_consent(stack: Stack, api_client: TestClient, make_user: MakeUser) -> None:
    user = make_user()  # signed in, no consent
    assert_error(upload(api_client, user), 403, "consent_required")
    assert invoices_of(stack, user) == []


@pytest.mark.db
def test_upload_needs_a_signed_in_caller(api_client: TestClient) -> None:
    response = api_client.post(
        UPLOAD_PATH,
        files={"file": ("invoice.pdf", PARSED_PDF, "application/pdf")},
        headers={"X-App-Version": "1.0.0"},
    )
    assert_error(response, 401, "unauthorized")


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_the_120th_upload_in_an_hour_is_allowed(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    # 119 uploads already counted in the current window (faked through the row).
    admin_rows(
        stack,
        "insert into public.rate_limits (user_id, bucket, window_start, count)"
        " values (%s, 'upload', now(), 119) returning count",
        (user.id,),
    )

    response = upload(api_client, user)

    assert response.status_code == 201
    assert len(invoices_of(stack, user)) == 1


@pytest.mark.db
def test_upload_rate_limited_after_120(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    # 120 uploads already counted in the current window (faked through the row).
    admin_rows(
        stack,
        "insert into public.rate_limits (user_id, bucket, window_start, count)"
        " values (%s, 'upload', now(), 120) returning count",
        (user.id,),
    )

    response = upload(api_client, user)

    assert_error(response, 429, "rate_limited")
    assert int(response.headers["Retry-After"]) > 0
    assert invoices_of(stack, user) == []


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_a_rejected_upload_counts_against_the_limit(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    assert upload(api_client, user, not_a_pdf()).status_code == 415
    [(count,)] = admin_rows(
        stack,
        "select count from public.rate_limits where user_id = %s and bucket = 'upload'",
        (user.id,),
    )
    assert count == 1


# --- isolation and concurrency -------------------------------------------------------------


def assert_unauthorized_like_a_tombstoned_caller(
    response: httpx.Response, client: TestClient, user: TestUser
) -> None:
    """The answer is the one `current_caller` gives a tombstoned caller: the same user's next
    upload is refused there, and both answers match."""
    elsewhere = upload(client, user, other_bytes("after the tombstone"))
    assert_error(elsewhere, 401, "unauthorized")
    assert_error(response, 401, "unauthorized")
    assert response.headers["WWW-Authenticate"] == elsewhere.headers["WWW-Authenticate"]


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_an_upload_tombstoned_before_its_claim_is_refused_and_leaves_no_row(
    stack: Stack, api_client: TestClient, uploader: Uploader, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The account deletion lands after `current_caller` let the request in but before the
    claim: the claim's profile lock sees the tombstone and claims nothing."""
    user = uploader()
    claim_or_stored = flow._claim_or_stored  # pyright: ignore[reportPrivateUsage]

    def tombstoned_first(*args: Any) -> Any:
        tombstone(stack, user)
        return claim_or_stored(*args)

    monkeypatch.setattr(flow, "_claim_or_stored", tombstoned_first)

    response = upload(api_client, user)

    assert_unauthorized_like_a_tombstoned_caller(response, api_client, user)
    assert invoices_of(stack, user) == []
    assert stored_blobs(stack, user) == []


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_an_upload_tombstoned_before_its_ingest_is_refused_and_keeps_nothing(
    stack: Stack, api_client: TestClient, uploader: Uploader, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The account deletion lands after the claim and the put: ingest refuses the tombstoned
    profile, the recovery marks the row failed and deletes the blob, and the answer is 401."""
    user = uploader()

    def tombstone_after_put(point: str) -> None:
        if point == "after_put":
            tombstone(stack, user)

    monkeypatch.setattr(flow, "inject_fault", tombstone_after_put)

    response = upload(api_client, user)

    assert_unauthorized_like_a_tombstoned_caller(response, api_client, user)
    [invoice] = invoices_of(stack, user)
    assert (invoice["status"], invoice["error_code"]) == ("failed", "pdf_unprocessable")
    assert stored_blobs(stack, user) == []
    assert count_for_user(stack, "orders", user) == 0


@pytest.mark.db
def test_tombstone_found_by_a_failed_parse_answers_401(
    stack: Stack, api_client: TestClient, uploader: Uploader, parse_stub: ParseStub
) -> None:
    """The account deletion lands while the parse runs, and the parse fails: marking the row
    takes the profile lock, sees the tombstone, and the recovery path answers 401."""
    user = uploader()
    too_many_pages = pages(11)

    def tombstoned_while_parsing(pdf: bytes) -> ParseOutcome:
        tombstone(stack, user)
        return parse_pdf_sandboxed(pdf)

    parse_stub(tombstoned_while_parsing)

    r = upload(api_client, user, too_many_pages)

    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
    [invoice] = invoices_of(stack, user)
    assert (invoice["status"], invoice["error_code"]) == ("failed", "pdf_unprocessable")


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_user_b_cannot_see_user_a_upload(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    user_a, user_b = uploader(), uploader()
    a = upload(api_client, user_a).json()

    b = upload(api_client, user_b)

    # The same bytes from B are B's own new invoice, not A's stored result.
    assert b.status_code == 201
    assert b.json()["duplicate"] is False
    assert b.json()["invoice_id"] != a["invoice_id"]
    assert b.json()["order_id"] != a["order_id"]
    assert postgrest(stack, user_b, "invoices", a["invoice_id"]) == []
    assert postgrest(stack, user_b, "orders", a["order_id"]) == []
    assert len(postgrest(stack, user_a, "invoices", a["invoice_id"])) == 1


@pytest.mark.db
def test_concurrent_same_bytes_create_one_invoice(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    parse_stub: ParseStub,
) -> None:
    """The second request finds the first one's row still processing and gets 409; the parse
    is held until then, so the two requests overlap whichever claims the row first."""
    user = uploader()
    one_finished = threading.Event()

    def slow_parse(pdf: bytes) -> ParseOutcome:
        one_finished.wait(LOCK_WAIT_SECONDS)
        return parsed_outcome()

    parse_stub(slow_parse)

    def post() -> int:
        status = upload(api_client, user).status_code
        one_finished.set()
        return status

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = sorted(executor.map(lambda _: post(), range(2)))

    assert statuses == [201, 409]
    [invoice] = invoices_of(stack, user)
    assert invoice["status"] == "parsed"


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
@pytest.mark.parametrize(
    ("age_seconds", "reparsed"), [(0, True), (-1, False)], ids=["stale", "young"]
)
def test_stale_processing_row_is_reparsed(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    age_seconds: int,
    reparsed: bool,
) -> None:
    """A row left `processing` (its request died) is parsed again once it is
    `stale_processing_seconds` old; younger, it is an upload in progress."""
    user = uploader()
    now = frozen_now(clock)
    started = now - timedelta(seconds=stack_settings.stale_processing_seconds + age_seconds)
    [(stuck_id,)] = admin_rows(
        stack,
        "insert into public.invoices (user_id, sha256, status, uploaded_at)"
        " values (%s, %s, 'processing', %s) returning id",
        (user.id, hashlib.sha256(PARSED_PDF).hexdigest(), started),
    )

    response = upload(api_client, user)

    [invoice] = invoices_of(stack, user)
    if not reparsed:
        assert_error(response, 409, "upload_in_progress")
        assert invoice["status"] == "processing"
        return
    assert response.status_code == 201
    assert response.json()["invoice_id"] == str(stuck_id)
    assert response.json()["status"] == "parsed"
    # The retry is the upload now: the PDF is kept 30 days from it.
    assert datetime.fromisoformat(invoice["uploaded_at"]) == now
    assert datetime.fromisoformat(invoice["pdf_expires_at"]) == now + PDF_RETENTION


# --- connections ---------------------------------------------------------------------------


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_upload_holds_one_pooled_connection_at_a_time(
    stack: Stack, api_app: FastAPI, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    with single_connection_pool(stack, api_app):
        response = upload(api_client, user)
    assert response.status_code == 201


@pytest.mark.db
def test_no_pooled_connection_is_held_while_the_parse_runs(
    stack: Stack,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    parse_stub: ParseStub,
) -> None:
    """With a one-connection pool, the parse can only take a connection if the request has
    given its own back (the guards' and the claim's)."""
    user = uploader()
    checkouts: list[bool] = []

    def parse_with_checkout(pdf: bytes) -> ParseOutcome:
        with api_app.state.pool.connection(timeout=1) as conn:
            checkouts.append(conn.execute("select true").fetchone() == (True,))
        return parsed_outcome()

    parse_stub(parse_with_checkout)
    with single_connection_pool(stack, api_app):
        response = upload(api_client, user)

    assert response.status_code == 201
    assert checkouts == [True]


# --- faults --------------------------------------------------------------------------------


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
@pytest.mark.parametrize("point", ["after_put", *FAULT_POINTS])
def test_fault_at_each_step_leaves_no_partial_order(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    monkeypatch: pytest.MonkeyPatch,
    log_output: io.StringIO,
    point: str,
) -> None:
    user = uploader()
    fault_at(monkeypatch, point)

    response = upload(api_client, user)

    assert_error(response, 500, "internal_error")
    [invoice] = invoices_of(stack, user)
    assert (invoice["status"], invoice["error_code"], invoice["storage_path"]) == (
        "failed",
        "pdf_unprocessable",
        None,
    )
    for table in ("orders", "order_items", "order_charges", "invoice_snapshots"):
        assert count_for_user(stack, table, user) == 0
    assert stored_blobs(stack, user) == []
    logs = log_output.getvalue()
    assert "InjectedFault" in logs
    assert "secret dish name" not in logs

    monkeypatch.setattr(flow, "inject_fault", lambda _point: None)
    again = upload(api_client, user)
    assert again.status_code == 201
    assert again.json()["invoice_id"] == invoice["id"]
    assert again.json()["status"] == "parsed"


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_a_fault_after_the_commit_keeps_the_committed_upload(
    stack: Stack, api_client: TestClient, uploader: Uploader, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Once ingest committed, the order, snapshot and blob belong together: the recovery must
    not mark the row failed or delete the blob. A retry gets the stored result."""
    user = uploader()
    fault_at(monkeypatch, "after_commit")

    response = upload(api_client, user)

    assert_error(response, 500, "internal_error")
    [invoice] = invoices_of(stack, user)
    assert invoice["status"] == "parsed"
    assert stored_blobs(stack, user) == [invoice["storage_path"]]
    assert count_for_user(stack, "invoice_snapshots", user) == 1
    again = upload(api_client, user)
    assert again.status_code == 200
    assert again.json()["duplicate"] is True


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_a_failed_blob_delete_is_logged_and_the_row_still_failed(
    stack: Stack,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    monkeypatch: pytest.MonkeyPatch,
    log_output: io.StringIO,
) -> None:
    user = uploader()
    fault_at(monkeypatch, "after_put")
    store = store_of(api_app)

    def failing_delete(_path: str) -> None:
        raise StorageError("delete", 503, "SlowDown")

    monkeypatch.setattr(store, "delete", failing_delete)

    response = upload(api_client, user)

    assert_error(response, 500, "internal_error")
    [invoice] = invoices_of(stack, user)
    assert (invoice["status"], invoice["error_code"]) == ("failed", "pdf_unprocessable")
    records = [json.loads(line) for line in log_output.getvalue().splitlines()]
    [deleted] = [r for r in records if r["message"] == "invoice blob delete failed"]
    assert (deleted["operation"], deleted["status"]) == ("delete", 503)
    assert str(user.id) not in log_output.getvalue()


@pytest.mark.db
def test_a_failed_reparse_names_no_blob_and_never_touches_an_earlier_attempts(
    stack: Stack,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    monkeypatch: pytest.MonkeyPatch,
    parse_stub: ParseStub,
) -> None:
    """No PDF is named by a failed invoice (M2 design 7.9). The first attempt fails after its
    put and cannot delete its blob; the retry's parse fails. The failed row names no blob, and
    the retry leaves the first attempt's object alone (only its own path is ever deleted): no
    row names it, so the orphan sweep removes it."""
    user = uploader()
    parse_stub(lambda _pdf: parsed_outcome())
    fault_at(monkeypatch, "after_put")
    store = store_of(api_app)
    working_delete = store.delete

    def failing_delete(_path: str) -> None:
        raise StorageError("delete", 503, "SlowDown")

    monkeypatch.setattr(store, "delete", failing_delete)
    assert_error(upload(api_client, user), 500, "internal_error")
    [first_blob] = stored_blobs(stack, user)
    monkeypatch.setattr(store, "delete", working_delete)
    monkeypatch.setattr(flow, "inject_fault", lambda _point: None)
    parse_stub(lambda _pdf: ParseOutcome.failed(ErrorCode.NOT_SUPPORTED_INVOICE))

    retry = upload(api_client, user)

    assert retry.status_code == 201
    assert (retry.json()["status"], retry.json()["error_code"]) == (
        "failed",
        "not_supported_invoice",
    )
    [invoice] = invoices_of(stack, user)
    assert (invoice["status"], invoice["storage_path"]) == ("failed", None)
    assert stored_blobs(stack, user) == [first_blob]


@pytest.mark.db
def test_a_late_recovery_never_deletes_a_retrys_blob(
    stack: Stack,
    stack_settings: Settings,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    parse_stub: ParseStub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Attempt A's parse crashes before any put. Its recovery marks the row failed
    (`pdf_unprocessable`, retryable) and stalls there; retry B claims the row at once, puts its
    blob and stalls after the put; then A's recovery finishes. A put nothing, so it deletes
    nothing, and B's blob survives: B commits a row that names it and it opens."""
    user = uploader()
    a_marked, b_put, a_done = threading.Event(), threading.Event(), threading.Event()
    parses: list[str] = []

    def parse(_pdf: bytes) -> ParseOutcome:
        parses.append("A" if not parses else "B")
        if parses[-1] == "A":
            raise RuntimeError("the sandbox crashed")
        return parsed_outcome()

    real_mark_failed = flow.mark_failed

    def mark_then_stall(*args: Any) -> bool:
        marked = real_mark_failed(*args)
        if not a_marked.is_set():  # A's recovery: let B run between the mark and the delete
            a_marked.set()
            assert b_put.wait(LOCK_WAIT_SECONDS)
        return marked

    def stall_after_put(point: str) -> None:
        if point == "after_put":
            b_put.set()
            assert a_done.wait(LOCK_WAIT_SECONDS)

    parse_stub(parse)
    monkeypatch.setattr(flow, "mark_failed", mark_then_stall)
    monkeypatch.setattr(flow, "inject_fault", stall_after_put)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            a = executor.submit(upload, api_client, user)
            assert a_marked.wait(LOCK_WAIT_SECONDS)
            b = executor.submit(upload, api_client, user)
            a_response = a.result(timeout=LOCK_WAIT_SECONDS * 2)
            a_done.set()
            b_response = b.result(timeout=LOCK_WAIT_SECONDS * 2)
    finally:
        for event in (a_marked, b_put, a_done):
            event.set()

    assert_error(a_response, 500, "internal_error")
    assert b_response.status_code == 201
    assert b_response.json()["status"] == "parsed"
    [invoice] = invoices_of(stack, user)
    assert invoice["status"] == "parsed"
    assert stored_blobs(stack, user) == [invoice["storage_path"]]
    invoice_id = uuid.UUID(invoice["id"])
    with connect_as_api(stack) as conn:
        key = get_or_create_user_key(conn, stack_settings, user.id)
    pdf_aad = invoice_aad(InvoiceBlob.PDF, invoice_id, user.id, key.dek_id)
    blob = store_of(api_app).get(invoice["storage_path"])
    assert open_sealed(key.dek, blob, pdf_aad) == PARSED_PDF


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_when_the_row_cannot_be_marked_failed_the_blob_stays(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    monkeypatch: pytest.MonkeyPatch,
    log_output: io.StringIO,
) -> None:
    """If the database is unreachable during recovery, whether ingest committed is unknown, so
    the blob is kept (the orphan sweep removes it if no row names it) and the row stays
    `processing` until it is stale, when a retry parses it again."""
    user = uploader()
    fault_at(monkeypatch, "after_put")

    def unreachable(*_args: object) -> bool:
        raise psycopg.OperationalError("connection lost")

    monkeypatch.setattr(flow, "mark_failed", unreachable)

    response = upload(api_client, user)

    assert_error(response, 500, "internal_error")
    [invoice] = invoices_of(stack, user)
    assert invoice["status"] == "processing"
    assert len(stored_blobs(stack, user)) == 1
    assert "invoice recovery failed" in log_output.getvalue()


# --- the parse queue and in-flight uploads -------------------------------------------------


def default_thread_tokens(client: TestClient) -> float:
    """Worker threads borrowed from AnyIO's default limiter, which every sync route and
    dependency shares, read on the app's event loop."""
    assert client.portal is not None
    return client.portal.call(
        lambda: anyio.to_thread.current_default_thread_limiter().borrowed_tokens
    )


def limit_parses(app: FastAPI, settings: Settings, *, slots: int, waiting: int) -> AdmissionGate:
    """The running app with `slots` parse slots and `waiting` places in the parse queue; returns
    its new admission gate."""
    limited = settings.model_copy(
        update={"max_concurrent_parses": slots, "max_waiting_parses": waiting}
    )
    app.state.settings = limited
    app.state.parse_limiter.total_tokens = slots
    gate = app.state.upload_gate = flow.new_upload_gate(limited)
    return gate


def held_parse(release: threading.Event) -> Callable[[bytes], ParseOutcome]:
    """A parse that returns `PARSED_PDF`'s outcome once `release` is set."""

    def parse(_pdf: bytes) -> ParseOutcome:
        release.wait(LOCK_WAIT_SECONDS)
        return parsed_outcome()

    return parse


def test_a_parse_gets_the_time_the_settings_give(monkeypatch: pytest.MonkeyPatch) -> None:
    given: list[SandboxLimits] = []

    def parse(_pdf: bytes, limits: SandboxLimits) -> ParseOutcome:
        given.append(limits)
        return ParseOutcome.failed(ErrorCode.PDF_UNPROCESSABLE)

    monkeypatch.setattr(flow, "parse_pdf_sandboxed", parse)
    settings = Settings.placeholder().model_copy(update={"parse_timeout_seconds": 45})

    async def run() -> None:
        context = SimpleNamespace(settings=settings, parse_limiter=anyio.CapacityLimiter(1))
        await flow.parse_in_a_slot(cast(RequestContext, context), b"%PDF-", FileKind.PDF)

    anyio.run(run)
    assert given == [SandboxLimits(timeout_s=45)]


@pytest.mark.db
def test_waiting_uploads_hold_no_worker_thread_and_a_full_queue_is_refused(
    stack: Stack,
    stack_settings: Settings,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    parse_stub: ParseStub,
) -> None:
    """One parse slot, two waiting places. While the first parse is held, two more uploads
    wait without holding any worker thread (the API keeps answering), and a fourth is refused
    before it claims a row."""
    slow = stack_settings.model_copy(update={"parse_timeout_seconds": 20})
    limit_parses(api_app, slow, slots=1, waiting=2)
    limiter = api_app.state.parse_limiter
    release = threading.Event()
    parse_stub(held_parse(release))
    users = [uploader() for _ in range(4)]
    try:
        with ThreadPoolExecutor(max_workers=3) as executor:
            running = [executor.submit(upload, api_client, user) for user in users[:3]]
            wait_until(
                lambda: limiter.statistics().tasks_waiting == 2, "two uploads waited to parse"
            )

            assert default_thread_tokens(api_client) == 0
            health = api_client.get("/v1/health", headers={"X-App-Version": "1.0.0"})
            assert health.status_code == 200
            refused = upload(api_client, users[3])

            release.set()
            statuses = [future.result().status_code for future in running]
    finally:
        release.set()

    assert statuses == [201, 201, 201]
    assert_error(refused, 429, "rate_limited")
    assert refused.headers["Retry-After"] == "20"
    assert invoices_of(stack, users[3]) == []


@pytest.mark.db
def test_a_burst_cannot_overfill_the_parse_queue(
    stack: Stack,
    stack_settings: Settings,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    parse_stub: ParseStub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One parse slot and one waiting place, and five uploads at once. A barrier lets all five
    reach the claim before any of them claims or parses, so a bound read before the claim would
    let them all in: the place must be taken before that await. Two are admitted, three are
    refused with no row, and every place is given back."""
    gate = limit_parses(api_app, stack_settings, slots=1, waiting=1)
    release = threading.Event()
    parse_stub(held_parse(release))
    together = threading.Barrier(5, timeout=2)
    claim = vars(flow)["_claim_or_stored"]

    def claim_together(*args: Any) -> Any:  # Any: the wrapped private signature is not ours
        with contextlib.suppress(threading.BrokenBarrierError):
            together.wait()
        return claim(*args)

    monkeypatch.setattr(flow, "_claim_or_stored", claim_together)
    users = [uploader() for _ in range(5)]
    try:
        with ThreadPoolExecutor(max_workers=5) as executor:
            running = [executor.submit(upload, api_client, user) for user in users]
            wait_until(lambda: sum(f.done() for f in running) == 3, "three uploads were answered")
            release.set()
            responses = [future.result() for future in running]
    finally:
        release.set()

    assert sorted(response.status_code for response in responses) == [201, 201, 429, 429, 429]
    for user, response in zip(users, responses, strict=True):
        if response.status_code == 429:
            assert_error(response, 429, "rate_limited")
            assert invoices_of(stack, user) == []
    assert gate.inside == 0


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_every_answer_gives_its_admission_back(
    stack: Stack,
    stack_settings: Settings,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    monkeypatch: pytest.MonkeyPatch,
    clock: FakeClock,
) -> None:
    """With a single place, a leaked one would refuse every later upload: after a 201, a 200
    duplicate, a 409 and a 500 the place is free again each time."""
    gate = limit_parses(api_app, stack_settings, slots=1, waiting=0)
    user = uploader()
    admin_rows(
        stack,
        "insert into public.invoices (user_id, sha256, status, uploaded_at)"
        " values (%s, %s, 'processing', %s) returning id",
        (user.id, hashlib.sha256(other_bytes("held")).hexdigest(), frozen_now(clock)),
    )

    answers = [upload(api_client, user).status_code]
    answers.append(upload(api_client, user).status_code)
    answers.append(upload(api_client, user, other_bytes("held")).status_code)
    fault_at(monkeypatch, "after_put")
    answers.append(upload(api_client, user, other_bytes("fault")).status_code)
    monkeypatch.setattr(flow, "inject_fault", lambda _point: None)
    answers.append(upload(api_client, user, other_bytes("after")).status_code)

    assert answers == [201, 200, 409, 500, 201]
    assert gate.inside == 0


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_a_request_cancelled_while_it_claims_releases_the_claim_at_once(
    stack: Stack,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The client goes away while the claim runs. The claim still completes, and then the row
    is released at once (failed, so it may be parsed again) and the admission given back,
    instead of the row staying `processing` and in flight until it goes stale."""
    user = uploader()
    claiming, finish = threading.Event(), threading.Event()
    claim = vars(flow)["_claim_or_stored"]

    def slow_claim(*args: Any) -> Any:  # Any: the wrapped private signature is not ours
        claiming.set()
        finish.wait(LOCK_WAIT_SECONDS)
        return claim(*args)

    monkeypatch.setattr(flow, "_claim_or_stored", slow_claim)
    context = RequestContext.of(Request({"type": "http", "app": api_app}))
    caller = Caller(user_id=user.id, email=user.email, claims={}, issued_at=datetime.now(UTC))

    async def upload_then_go_away() -> None:
        with anyio.CancelScope() as request_scope:
            async with anyio.create_task_group() as tasks:
                tasks.start_soon(flow.upload_pdf, context, caller, PARSED_PDF)
                await anyio.to_thread.run_sync(claiming.wait, LOCK_WAIT_SECONDS)
                request_scope.cancel()
                finish.set()

    assert api_client.portal is not None
    api_client.portal.call(upload_then_go_away)

    [invoice] = invoices_of(stack, user)
    assert (invoice["status"], invoice["error_code"]) == ("failed", "pdf_unprocessable")
    assert context.admission.inside == 0


@pytest.mark.db
@pytest.mark.usefixtures("cached_parse")
def test_a_user_with_two_uploads_in_flight_is_refused(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
) -> None:
    """At most two uploads per user are processing at once, so one account cannot fill the
    shared parse queue. A finished file still gets its stored result; stale rows do not count."""
    user = uploader()
    finished = upload(api_client, user).json()
    now = frozen_now(clock)
    for tag in ("one", "two"):
        admin_rows(
            stack,
            "insert into public.invoices (user_id, sha256, status, uploaded_at)"
            " values (%s, %s, 'processing', %s) returning id",
            (user.id, hashlib.sha256(other_bytes(tag)).hexdigest(), now - timedelta(seconds=5)),
        )

    refused = upload(api_client, user, other_bytes("three"))
    duplicate = upload(api_client, user)

    assert_error(refused, 429, "rate_limited")
    assert refused.headers["Retry-After"] == str(stack_settings.parse_timeout_seconds)
    assert len(invoices_of(stack, user)) == 3
    assert duplicate.status_code == 200
    assert duplicate.json() == finished | {"duplicate": True}

    # Once those two are stale (their requests died), they no longer hold the user's places.
    clock.advance(timedelta(seconds=stack_settings.stale_processing_seconds))
    accepted = upload(api_client, user, other_bytes("three"))
    assert accepted.status_code == 201
    assert len(invoices_of(stack, user)) == 4


@pytest.mark.db
@pytest.mark.parametrize("a_stalls_at", ["parse", "after_put"])
def test_a_late_attempt_never_touches_a_row_claimed_again(
    stack: Stack,
    stack_settings: Settings,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    parse_stub: ParseStub,
    monkeypatch: pytest.MonkeyPatch,
    clock: FakeClock,
    a_stalls_at: str,
) -> None:
    """Attempt A claims the row and stalls (in its parse, or after its put). The clock passes
    the stale window and attempt B claims the row again and stalls after its own put. A then
    finishes while B still holds the row: A's put conflicts, or its ingest finds the row no
    longer its own, and its recovery must neither mark the row nor delete B's blob. B then
    completes."""
    user = uploader()
    frozen_now(clock)
    stall_at = {"A": a_stalls_at, "B": "after_put"}
    reached = {name: threading.Event() for name in stall_at}
    resume = {name: threading.Event() for name in stall_at}
    taken: set[str] = set()
    lock = threading.Lock()

    def stall(point: str) -> None:
        """The first call at each attempt's stall point is that attempt's (A runs first)."""
        with lock:
            name = next((n for n in ("A", "B") if n not in taken and stall_at[n] == point), None)
            if name is None:
                return
            taken.add(name)
        reached[name].set()
        assert resume[name].wait(LOCK_WAIT_SECONDS)

    def parse(_pdf: bytes) -> ParseOutcome:
        stall("parse")
        return parsed_outcome()

    parse_stub(parse)
    monkeypatch.setattr(flow, "inject_fault", stall)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            a = executor.submit(upload, api_client, user)
            assert reached["A"].wait(LOCK_WAIT_SECONDS)
            clock.advance(timedelta(seconds=stack_settings.stale_processing_seconds + 1))
            b = executor.submit(upload, api_client, user)
            assert reached["B"].wait(LOCK_WAIT_SECONDS)
            resume["A"].set()
            a_response = a.result()
            resume["B"].set()
            b_response = b.result()
    finally:
        for event in resume.values():
            event.set()

    assert_error(a_response, 500, "internal_error")
    assert b_response.status_code == 201
    assert b_response.json()["status"] == "parsed"
    [invoice] = invoices_of(stack, user)
    assert (invoice["id"], invoice["status"]) == (b_response.json()["invoice_id"], "parsed")
    invoice_id = uuid.UUID(invoice["id"])
    # B's blob, at B's own path; A's late recovery deleted only A's own object.
    assert stored_blobs(stack, user) == [invoice["storage_path"]]
    blob = store_of(api_app).get(invoice["storage_path"])
    with connect_as_api(stack) as conn:
        key = get_or_create_user_key(conn, stack_settings, user.id)
    pdf_aad = invoice_aad(InvoiceBlob.PDF, invoice_id, user.id, key.dek_id)
    assert open_sealed(key.dek, blob, pdf_aad) == PARSED_PDF
    assert count_for_user(stack, "invoice_snapshots", user) == 1
    assert count_for_user(stack, "orders", user) == 1
