"""Writes to ``public.security_events``: auth failures, exports, deletes, rejected PDFs and job
runs. The table is append-only for the API's role: it may insert and read, never update or
delete."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

__all__ = ["record_security_event"]

_INSERT = (
    "insert into public.security_events (event, request_id, subject_hash, details)"
    " values (%s, %s, %s, %s)"
)


# Any: the row factory of the caller's connection does not matter for an insert.
def record_security_event(
    pool_or_conn: ConnectionPool[Any] | Connection[Any],
    event: str,
    request_id: str,
    subject_hash: str | None = None,
    details: Mapping[str, object] | None = None,
) -> None:
    """Records one event. On a connection it joins the caller's transaction (and commits with
    it); from a pool it takes a connection and commits on its own.

    `details` (counts and ids, plus the merchant's old name for `merchant_name_cleared`; never
    customer personal data) is stored as a JSON object; the database refuses one larger than
    2 KB."""
    params = (event, request_id, subject_hash, None if details is None else Jsonb(dict(details)))
    if isinstance(pool_or_conn, ConnectionPool):
        with pool_or_conn.connection() as conn:
            conn.execute(_INSERT, params)
    else:
        pool_or_conn.execute(_INSERT, params)
