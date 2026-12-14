"""Writes to ``public.security_events``: auth failures, exports, deletes and rejected PDFs."""

from __future__ import annotations

from typing import Any

from psycopg import Connection
from psycopg_pool import ConnectionPool

__all__ = ["record_security_event"]

_INSERT = "insert into public.security_events (event, request_id, subject_hash) values (%s, %s, %s)"


# Any: the row factory of the caller's connection does not matter for an insert.
def record_security_event(
    pool_or_conn: ConnectionPool[Any] | Connection[Any],
    event: str,
    request_id: str,
    subject_hash: str | None = None,
) -> None:
    """Records one event. On a connection it joins the caller's transaction (and commits with
    it); from a pool it takes a connection and commits on its own."""
    params = (event, request_id, subject_hash)
    if isinstance(pool_or_conn, ConnectionPool):
        with pool_or_conn.connection() as conn:
            conn.execute(_INSERT, params)
    else:
        pool_or_conn.execute(_INSERT, params)
