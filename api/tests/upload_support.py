"""Helpers shared by the upload tests (`tests/api`) and the real-sample upload test
(`tests/real`): the upload call, what it stored, what a user's token can read back, the fault
hooks (`fault_at`, `stall_upload_at`), and raw bucket access for objects of any name
(`put_blob`, `backdate_blob`, `delete_blob`, `blob_exists`, `blob_created_at`). The `uploader`
fixture that uses them is in `tests/conftest.py`."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from datetime import datetime
from functools import cache
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.db_harness import (
    HTTP_TIMEOUT_SECONDS,
    LOCK_WAIT_SECONDS,
    InjectedFault,
    Stack,
    TestUser,
    admin_rows,
    auth_headers,
)
from tests.fixtures.synth.build_all import FIXTURE_DIR

from app.api import upload as flow
from app.parsers.pipeline import ParseOutcome
from app.parsers.sandbox import parse_pdf_sandboxed
from app.storage import BUCKET, InvoiceStore

UPLOAD_PATH = "/v1/invoices"
# A parsed combined invoice (tests/fixtures/synth/specs.py).
PARSED_PDF = (FIXTURE_DIR / "zomato_single_item.pdf").read_bytes()
# A fake name that looks like personal data: the API must never store or log it.
FAKE_UPLOAD_FILE_NAME = "Ravi Kumar 9876543210.pdf"

type Uploader = Callable[[], TestUser]
# The `parse_stub` fixture: `parse_stub(fn)` makes the upload parse with `fn` instead of the
# sandbox.
type ParseStub = Callable[[Callable[[bytes], ParseOutcome]], None]


@cache
def parsed_outcome() -> ParseOutcome:
    """The real sandbox's outcome for `PARSED_PDF`, parsed once per session."""
    return parse_pdf_sandboxed(PARSED_PDF)


def upload(
    client: TestClient,
    user: TestUser,
    pdf: bytes = PARSED_PDF,
    content_type: str = "application/pdf",
    request_id: str | None = None,
) -> httpx.Response:
    return client.post(
        UPLOAD_PATH,
        files={"file": (FAKE_UPLOAD_FILE_NAME, pdf, content_type)},
        headers=auth_headers(user, request_id),
    )


def created(client: TestClient, user: TestUser, pdf: bytes = PARSED_PDF) -> dict[str, Any]:
    """The body of uploading `pdf` as `user`, which must make a new invoice (201)."""
    response = upload(client, user, pdf)
    assert response.status_code == 201
    return response.json()


def uploaded(client: TestClient, user: TestUser, pdf: bytes = PARSED_PDF) -> uuid.UUID:
    """The id of the invoice that uploading `pdf` as `user` made (a new one)."""
    return uuid.UUID(created(client, user, pdf)["invoice_id"])


def other_bytes(tag: str) -> bytes:
    """`PARSED_PDF` with a trailing comment: still a PDF, but another SHA-256 (another row)."""
    return PARSED_PDF + f"\n% {tag}\n".encode()


def store_of(app: FastAPI) -> InvoiceStore:
    """The running app's invoice store (tests patch its methods to inject Storage faults)."""
    return app.state.invoice_store


def stored_blobs(stack: Stack, user: TestUser) -> list[str]:
    rows = admin_rows(
        stack,
        "select name from storage.objects where bucket_id = %s and name like %s",
        (BUCKET, f"{user.id}/%"),
    )
    return [row[0] for row in rows]


def postgrest_rows(
    stack: Stack, user: TestUser, table: str, column: str, value: str
) -> list[dict[str, Any]]:
    """Rows of `table` whose `column` equals `value`, as the user's own token sees them through
    PostgREST (so row-level security applies)."""
    response = httpx.get(
        f"{stack.api_url}/rest/v1/{table}",
        params={column: f"eq.{value}", "select": "*"},
        headers={"apikey": stack.publishable_key, "Authorization": f"Bearer {user.token}"},
        timeout=HTTP_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()


def postgrest(stack: Stack, user: TestUser, table: str, row_id: str) -> list[dict[str, Any]]:
    """Rows of `table` with this id, as the user's own token sees them through PostgREST."""
    return postgrest_rows(stack, user, table, "id", row_id)


def fault_at(monkeypatch: pytest.MonkeyPatch, point: str) -> None:
    """The upload's fault hook raises `InjectedFault` at `point` and nowhere else."""

    def fault(name: str) -> None:
        if name == point:
            raise InjectedFault(f"secret dish name at {name}")

    monkeypatch.setattr(flow, "inject_fault", fault)


def stall_upload_at(
    monkeypatch: pytest.MonkeyPatch, point: str
) -> tuple[threading.Event, threading.Event]:
    """The upload's fault hook stops it at `point` until released: `(reached, release)`."""
    reached, release = threading.Event(), threading.Event()

    def stall(name: str) -> None:
        if name == point:
            reached.set()
            assert release.wait(LOCK_WAIT_SECONDS)

    monkeypatch.setattr(flow, "inject_fault", stall)
    return reached, release


def _service_role_headers(stack: Stack) -> dict[str, str]:
    return {"apikey": stack.service_role_key, "Authorization": f"Bearer {stack.service_role_key}"}


def put_blob(
    stack: Stack,
    name: str,
    data: bytes = b"FSA1 test blob",
    *,
    bucket: str = BUCKET,
    content_type: str = "application/pdf",
) -> None:
    """Puts `data` at `name` in `bucket` (the invoices bucket by default) as the service role,
    straight through the Storage API: any name, even one `storage_path` would never build
    (which `InvoiceStore` refuses), and any body (which the clients would never write)."""
    response = httpx.post(
        f"{stack.api_url}/storage/v1/object/{bucket}/{name}",
        content=data,
        headers={**_service_role_headers(stack), "content-type": content_type},
        timeout=HTTP_TIMEOUT_SECONDS,
    )
    response.raise_for_status()


def delete_blob(stack: Stack, name: str, *, bucket: str = BUCKET) -> None:
    """Deletes the object at `name` in `bucket` (any name; one already gone is not an error)."""
    response = httpx.request(
        "DELETE",
        f"{stack.api_url}/storage/v1/object/{bucket}",
        json={"prefixes": [name]},
        headers=_service_role_headers(stack),
        timeout=HTTP_TIMEOUT_SECONDS,
    )
    response.raise_for_status()


def blob_exists(stack: Stack, name: str) -> bool:
    """Whether the bucket holds an object at `name`."""
    rows = admin_rows(
        stack,
        "select 1 from storage.objects where bucket_id = %s and name = %s",
        (BUCKET, name),
    )
    return bool(rows)


def backdate_blob(stack: Stack, name: str, created_at: datetime) -> None:
    """Storage created the object at `created_at` (as if it had been put then)."""
    admin_rows(
        stack,
        "update storage.objects set created_at = %s where bucket_id = %s and name = %s"
        " returning id",
        (created_at, BUCKET, name),
    )


def blob_created_at(stack: Stack, name: str) -> datetime:
    """When Storage created the object at `name`."""
    [(created_at,)] = admin_rows(
        stack,
        "select created_at from storage.objects where bucket_id = %s and name = %s",
        (BUCKET, name),
    )
    return created_at
