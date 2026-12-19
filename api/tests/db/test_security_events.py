"""record_security_event against the real database, as the API's own login role."""

from __future__ import annotations

import uuid

import psycopg
import pytest
from psycopg_pool import ConnectionPool
from tests.db_harness import Stack, admin_rows

from app.db.security_events import record_security_event

pytestmark = pytest.mark.db


def _events(stack: Stack, request_id: str) -> list[tuple[str, str | None]]:
    with psycopg.connect(stack.postgres_url) as conn:
        return conn.execute(
            "select event, subject_hash from public.security_events where request_id = %s",
            (request_id,),
        ).fetchall()


def test_records_on_a_connection(stack: Stack) -> None:
    request_id = str(uuid.uuid4())
    subject = "a" * 64
    with psycopg.connect(stack.api_database_url) as conn:
        record_security_event(conn, "auth_failed", request_id, subject_hash=subject)
    assert _events(stack, request_id) == [("auth_failed", subject)]


def test_joins_the_callers_transaction(stack: Stack) -> None:
    request_id = str(uuid.uuid4())
    with psycopg.connect(stack.api_database_url) as conn:
        record_security_event(conn, "auth_failed", request_id)
        conn.rollback()
    assert _events(stack, request_id) == []


def test_records_from_a_pool(stack: Stack) -> None:
    request_id = str(uuid.uuid4())
    with ConnectionPool(stack.api_database_url, min_size=1, max_size=1) as pool:
        record_security_event(pool, "auth_failed", request_id)
    assert _events(stack, request_id) == [("auth_failed", None)]


def test_record_security_event_stores_details(stack: Stack) -> None:
    request_id = str(uuid.uuid4())
    details = {"command": "x", "counts": {"a": 1}}
    with psycopg.connect(stack.api_database_url) as conn:
        record_security_event(conn, "job_run", request_id, details=details)
    rows = admin_rows(
        stack, "select details from public.security_events where request_id = %s", (request_id,)
    )
    assert rows == [(details,)]


def test_records_no_details_by_default(stack: Stack) -> None:
    request_id = str(uuid.uuid4())
    with psycopg.connect(stack.api_database_url) as conn:
        record_security_event(conn, "auth_failed", request_id)
    rows = admin_rows(
        stack, "select details from public.security_events where request_id = %s", (request_id,)
    )
    assert rows == [(None,)]
