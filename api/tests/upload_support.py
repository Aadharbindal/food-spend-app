"""Helpers shared by the upload tests (`tests/api`) and the real-sample upload test
(`tests/real`): the upload call, what it stored, what a user's token can read back, and the
fault hook. The `uploader` fixture that uses them is in `tests/conftest.py`."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from functools import cache
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.db_harness import (
    HTTP_TIMEOUT_SECONDS,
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
