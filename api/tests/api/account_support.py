"""What an account holds, for the data-rights tests (`DELETE /v1/me`, the export, the IDOR sweep).

- `populate_every_table` gives a user one or more rows in every table of `EXPORT_REGISTRY`, so a
  test over the whole catalog means something.
- `registry_rows` reads a user's rows of every registry table as the superuser; the key column of
  each table comes from the catalog (`user_id`, or `id` for the one table without it).
- `assert_gone` and `assert_account_deleted` say that a deletion left nothing behind;
  `ledger_time` reads the deletion-ledger entry it wrote.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import Any, cast

import httpx
import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import sql
from tests.api.support import consent
from tests.db_harness import Stack, TestUser, admin_rows, auth_headers
from tests.upload_support import Uploader, stored_blobs, upload

from app.config import Settings
from app.db.export import EXPORT_REGISTRY
from app.identity import open_auth_admin, subject_hash, subject_hashes
from app.storage import DeletionLedger

ME_PATH = "/v1/me"
# The wire value, written out on purpose (not imported): stored events and their readers use it.
ACCOUNT_DELETED = "account_deleted"
# No deletion step has this name (`fail_after(NO_FAULT)` stops the injected fault).
NO_FAULT = ""
# The injected fault's message carries this: an error message must never reach the logs.
FAULT_MARKER = "secret-marker@example.com"

# The one registry table keyed by the user's id itself rather than a `user_id` column.
PROFILES = "profiles"
# The tables of `public` that have a `user_id` column.
_USER_ID_TABLES = """
select table_name from information_schema.columns
where table_schema = 'public' and column_name = 'user_id'
"""


def delete_me(client: TestClient, user: TestUser) -> httpx.Response:
    return client.delete(ME_PATH, headers=auth_headers(user))


def _user_key_column(table: str, with_user_id: set[str]) -> str:
    """The column that names the user in `table`: `id` for `profiles`, else `user_id`. Any other
    table without a `user_id` column fails the test rather than being counted on a column
    that may not name the user."""
    if table == PROFILES:
        return "id"
    if table not in with_user_id:
        pytest.fail(f"registry table {table} has no user_id column: say how to count its rows")
    return "user_id"


def registry_rows(stack: Stack, user: TestUser) -> dict[str, list[dict[str, Any]]]:
    """Table -> the user's rows of it (each as JSON, in a stable order), for every table of
    `EXPORT_REGISTRY` (excluded ones too), read as the superuser so RLS hides nothing."""
    with psycopg.connect(stack.postgres_url) as admin:
        with_user_id = {name for (name,) in admin.execute(_USER_ID_TABLES).fetchall()}
        rows: dict[str, list[dict[str, Any]]] = {}
        for table in EXPORT_REGISTRY:
            key = _user_key_column(table, with_user_id)
            query = sql.SQL(
                "select to_jsonb(t) from public.{table} t where t.{key} = %s"
                " order by to_jsonb(t)::text"
            ).format(table=sql.Identifier(table), key=sql.Identifier(key))
            rows[table] = [row for (row,) in admin.execute(query, (user.id,)).fetchall()]
    return rows


def account_state(
    stack: Stack, user: TestUser
) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """Everything the user holds, as the superuser sees it: their rows of every registry table
    and the names of their Storage blobs."""
    return registry_rows(stack, user), sorted(stored_blobs(stack, user))


def populated_user(client: TestClient, stack: Stack, uploader: Uploader) -> TestUser:
    """A consented user (from `uploader`) holding rows in every registry table."""
    user = uploader()
    populate_every_table(client, stack, user)
    return user


def populate_every_table(client: TestClient, stack: Stack, user: TestUser) -> None:
    """Gives `user` (a consented one, from `uploader`) one or more rows in every registry table:
    a consent through the API (`profiles`, `consent_events`, and a `consent_audit` row), an
    upload (the invoice and its snapshot, the key, the order with its items and charges, the
    merchant name report, the rate-limit counts), a feedback report that pins the PDF, a
    correction of the order, and, inserted as the superuser, an address for order emails and an
    `events` row (no endpoint writes those yet). The upload must parse: the test stubs the
    parse or uses the sandbox."""
    settings = cast(Settings, cast(FastAPI, client.app).state.settings)
    consent(client, settings, user)
    response = upload(client, user)
    assert response.status_code == 201
    invoice_id, order_id = response.json()["invoice_id"], response.json()["order_id"]
    feedback = {"invoice_id": invoice_id, "field_path": "items[0].name", "pin_pdf": True}
    assert client.post("/v1/feedback", json=feedback, headers=auth_headers(user)).status_code == 201
    correction = {"merchant_name_raw": "My Dosa Place"}
    patched = client.patch(f"/v1/orders/{order_id}", json=correction, headers=auth_headers(user))
    assert patched.status_code == 200
    admin_rows(
        stack,
        "insert into public.events (user_id, name) values (%s, 'app_opened') returning id",
        (user.id,),
    )
    admin_rows(
        stack,
        "insert into public.inbound_addresses (user_id, word_hash) values (%s, %s)"
        " returning user_id",
        (user.id, hashlib.sha256(user.id.bytes).hexdigest()),
    )
    empty = [table for table, rows in registry_rows(stack, user).items() if not rows]
    assert not empty, empty


def auth_email(settings: Settings, user: TestUser) -> str | None:
    """The email Auth holds for the user now; None once Auth no longer has them."""
    with open_auth_admin(settings) as admin:
        return admin.user_email(user.id)


def deleted_events(stack: Stack, settings: Settings, user: TestUser) -> int:
    """How many `account_deleted` events name the user's email (under the active key)."""
    return deleted_events_of(stack, settings, user.email)


def deleted_events_of(stack: Stack, settings: Settings, email: str) -> int:
    """How many `account_deleted` events name `email` (under the active key)."""
    _, subject = subject_hash(settings, email)
    [(count,)] = admin_rows(
        stack,
        "select count(*) from public.security_events where event = %s and subject_hash = %s",
        (ACCOUNT_DELETED, subject),
    )
    return count


def audit_marks(stack: Stack, settings: Settings, user: TestUser) -> list[bool]:
    """For each `consent_audit` row of the user's email: whether it is marked deleted."""
    return audit_marks_of(stack, settings, user.email)


def audit_marks_of(stack: Stack, settings: Settings, email: str) -> list[bool]:
    """For each `consent_audit` row of `email` (under any key of the ring): whether it is
    marked deleted."""
    rows = admin_rows(
        stack,
        "select account_deleted_at is not null from public.consent_audit"
        " where subject_hash = any(%s) order by created_at",
        (sorted(subject_hashes(settings, email)),),
    )
    return [marked for (marked,) in rows]


def ledger_time(ledger: DeletionLedger, user_id: uuid.UUID) -> datetime | None:
    """The deletion time the ledger holds for `user_id`; None when it has no entry for them.
    Reads that one entry only, never the whole shared bucket."""
    entry = ledger.entry(str(user_id))
    return None if entry is None else entry.deleted_at


def assert_gone(stack: Stack, settings: Settings, user: TestUser) -> None:
    """Everything the account held is gone: the Auth user, the Storage prefix, and the user's
    rows of every registry table (the cascade from the Auth user)."""
    assert auth_email(settings, user) is None
    assert stored_blobs(stack, user) == []
    leftovers = {table: len(rows) for table, rows in registry_rows(stack, user).items() if rows}
    assert not leftovers, leftovers


def assert_account_deleted(stack: Stack, settings: Settings, user: TestUser, email: str) -> None:
    """A finished deletion of a user who consented through the API (so has audit rows), whose
    email in Auth was `email` (read through the Auth admin API before the deletion): nothing
    is left, every consent_audit row of that email is marked, and one `account_deleted` event
    names it."""
    assert_gone(stack, settings, user)
    marks = audit_marks_of(stack, settings, email)
    assert marks
    assert all(marks), marks
    assert deleted_events_of(stack, settings, email) == 1
