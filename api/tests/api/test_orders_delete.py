"""`DELETE /v1/orders/{id}`: the user deletes one of their orders (M2c-1 spec 7.7).

Orders are real uploads, so their sealed blobs are in the local Storage bucket. The clock and the
Storage fault hook are the only fakes.
"""

from __future__ import annotations

import io
import json
import uuid
from datetime import timedelta

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.api.support import assert_error, security_event_subjects
from tests.db_harness import MakeUser, Stack, TestUser, admin_rows, auth_headers, tombstone
from tests.order_support import count_for_user
from tests.upload_support import Uploader, created, other_bytes, store_of, stored_blobs

from app.db.rate_limit import BUCKETS
from app.storage import StorageError

pytestmark = pytest.mark.db

# The wire value, written out on purpose (not imported): stored security events and their
# readers use the name, so renaming it must fail these tests.
ORDER_DELETED_EVENT = "order_deleted"

# Every table that holds a part of an order: all of it goes with the order.
ORDER_TABLES = (
    "orders",
    "order_items",
    "order_charges",
    "order_corrections",
    "invoices",
    "invoice_snapshots",
    "parse_feedback",
)


def delete_order(client: TestClient, user: TestUser, order_id: uuid.UUID | str) -> httpx.Response:
    return client.delete(f"/v1/orders/{order_id}", headers=auth_headers(user))


def uploaded_order(client: TestClient, user: TestUser, tag: str = "first") -> uuid.UUID:
    """The order a new upload as `user` made (each `tag` is another file of the same order)."""
    return uuid.UUID(created(client, user, other_bytes(tag))["order_id"])


def rows_of(stack: Stack, user: TestUser) -> dict[str, int]:
    return {table: count_for_user(stack, table, user) for table in ORDER_TABLES}


# --- the golden path -----------------------------------------------------------------------


def test_delete_order_removes_order_invoices_children_snapshots_and_blobs(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    """The order has two invoices (two blobs), a pinned feedback report and a correction."""
    user = uploader()
    order_id = uploaded_order(api_client, user, "first")
    assert uploaded_order(api_client, user, "second") == order_id
    [(invoice_id,), _] = admin_rows(
        stack, "select id from public.invoices where order_id = %s", (order_id,)
    )
    feedback = api_client.post(
        "/v1/feedback",
        json={"invoice_id": str(invoice_id), "pin_pdf": True},
        headers=auth_headers(user),
    )
    assert feedback.status_code == 201
    correction = api_client.patch(
        f"/v1/orders/{order_id}", json={"merchant_name_raw": "Mine"}, headers=auth_headers(user)
    )
    assert correction.status_code == 200
    assert all(rows_of(stack, user).values())
    assert len(stored_blobs(stack, user)) == 2

    r = delete_order(api_client, user, order_id)

    assert r.status_code == 204
    assert r.content == b""
    assert r.headers["cache-control"] == "no-store"
    assert rows_of(stack, user) == dict.fromkeys(ORDER_TABLES, 0)
    assert stored_blobs(stack, user) == []
    [subject] = security_event_subjects(stack, ORDER_DELETED_EVENT, r)
    assert subject is not None


def test_upload_after_delete_creates_a_new_order(
    api_client: TestClient, uploader: Uploader
) -> None:
    """Deletion is not a block list: the same file again is a new upload, not a duplicate."""
    user = uploader()
    order_id = uploaded_order(api_client, user)
    assert delete_order(api_client, user, order_id).status_code == 204

    again = created(api_client, user, other_bytes("first"))

    assert again["duplicate"] is False
    assert uuid.UUID(again["order_id"]) != order_id


# --- refusals ------------------------------------------------------------------------------


def test_delete_another_users_order_is_404_and_changes_nothing(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    owner, stranger = uploader(), uploader()
    order_id = uploaded_order(api_client, owner)
    before = rows_of(stack, owner), stored_blobs(stack, owner)

    foreign = delete_order(api_client, stranger, order_id)
    missing = delete_order(api_client, owner, uuid.uuid4())

    assert_error(foreign, 404, "not_found")
    assert_error(missing, 404, "not_found")
    assert foreign.json()["error"]["message"] == missing.json()["error"]["message"]
    assert (rows_of(stack, owner), stored_blobs(stack, owner)) == before
    assert security_event_subjects(stack, ORDER_DELETED_EVENT, foreign) == []


def test_delete_order_requires_consent(
    stack: Stack, api_client: TestClient, uploader: Uploader, make_user: MakeUser
) -> None:
    user = uploader()
    order_id = uploaded_order(api_client, user)
    admin_rows(
        stack,
        "update public.profiles set consent_version = 'an older notice' where id = %s returning id",
        (user.id,),
    )

    assert_error(delete_order(api_client, user, order_id), 403, "consent_required")
    assert_error(delete_order(api_client, make_user(), uuid.uuid4()), 403, "consent_required")
    assert count_for_user(stack, "orders", user) == 1


def test_delete_order_by_a_tombstoned_user_is_401(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    order_id = uploaded_order(api_client, user)
    tombstone(stack, user)

    assert_error(delete_order(api_client, user, order_id), 401, "unauthorized")
    assert count_for_user(stack, "orders", user) == 1


def test_delete_order_rate_limited_after_60(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    assert BUCKETS["item_delete"] == (60, timedelta(hours=1))
    user = uploader()
    order_id = uploaded_order(api_client, user)
    # 60 deletes already counted in the current window (faked through the row).
    admin_rows(
        stack,
        "insert into public.rate_limits (user_id, bucket, window_start, count)"
        " values (%s, 'item_delete', now(), 60) returning count",
        (user.id,),
    )

    assert_error(delete_order(api_client, user, order_id), 429, "rate_limited")
    assert count_for_user(stack, "orders", user) == 1


# --- Storage failures ----------------------------------------------------------------------


def test_blob_delete_failure_still_answers_204(
    stack: Stack,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    monkeypatch: pytest.MonkeyPatch,
    log_output: io.StringIO,
) -> None:
    """The order is gone once the transaction commits; a blob Storage refuses to delete is
    logged (no path) and left to the orphan sweep."""
    user = uploader()
    order_id = uploaded_order(api_client, user)
    [blob] = stored_blobs(stack, user)

    def failing_delete(_path: str) -> None:
        raise StorageError("delete", 503)

    monkeypatch.setattr(store_of(api_app), "delete", failing_delete)

    r = delete_order(api_client, user, order_id)

    assert r.status_code == 204
    assert count_for_user(stack, "orders", user) == 0
    assert stored_blobs(stack, user) == [blob]
    records = [json.loads(line) for line in log_output.getvalue().splitlines()]
    [failed] = [rec for rec in records if rec["message"] == "invoice blob delete failed"]
    assert (failed["operation"], failed["status"]) == ("delete", 503)
    assert str(user.id) not in log_output.getvalue()
    assert blob not in log_output.getvalue()
