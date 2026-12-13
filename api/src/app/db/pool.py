"""The API's connection pool, the per-request connection and reads made as the caller.

- One pool per app, opened in the app lifespan, as the API's login role (a member of
  ``fsa_api``). Connections are in autocommit mode: a write that needs several statements opens
  ``conn.transaction()`` itself, and a single statement commits on its own.
- ``as_user`` runs a block as the ``authenticated`` role with the caller's verified claims, so
  RLS hides other users' rows even if a query forgets its ``user_id`` predicate (M2 design 7.3).
"""

from __future__ import annotations

import json
from collections.abc import Generator
from contextlib import contextmanager
from typing import TYPE_CHECKING, cast

from fastapi import Request
from psycopg import Connection, pq
from psycopg.rows import TupleRow
from psycopg_pool import ConnectionPool

from app.api.settings import Settings

if TYPE_CHECKING:  # only for annotations: app.api.auth imports this module
    from app.api.auth import Caller

__all__ = [
    "Conn",
    "Pool",
    "as_user",
    "open_pool",
    "pool_of",
    "read_committed_transaction",
    "require_idle_autocommit",
    "require_read_committed_transaction",
]

type Conn = Connection[TupleRow]
type Pool = ConnectionPool[Conn]

POOL_NAME = "fsa_api"
POOL_MIN_SIZE = 1
POOL_MAX_SIZE = 10
# How long a request waits for a free connection before PoolTimeout (a 500).
POOL_TIMEOUT_SECONDS = 10.0
CONNECT_TIMEOUT_SECONDS = 5


def open_pool(settings: Settings) -> Pool:
    """Opens the pool without waiting for its first connection: the app starts even while the
    database is briefly down, and requests wait up to ``POOL_TIMEOUT_SECONDS`` for one.

    Requests take their connection through ``app.api.dependencies.get_conn``."""
    pool: Pool = ConnectionPool(
        settings.database_url.get_secret_value(),
        kwargs={"autocommit": True, "connect_timeout": CONNECT_TIMEOUT_SECONDS},
        min_size=POOL_MIN_SIZE,
        max_size=POOL_MAX_SIZE,
        timeout=POOL_TIMEOUT_SECONDS,
        # Checks each connection before handing it out and replaces a dead one, so a database
        # restart or an idle-connection kill does not fail the next requests.
        check=ConnectionPool.check_connection,
        name=POOL_NAME,
        open=False,
    )
    pool.open()
    return pool


def pool_of(request: Request) -> Pool:
    """The pool of the running app (the lifespan in ``create_app`` stores it)."""
    return cast(Pool, request.app.state.pool)


def require_idle_autocommit(conn: Conn, user: str) -> None:
    """Raises unless ``conn`` is in autocommit mode and not inside a transaction (as pooled
    connections are between statements). ``conn.transaction()`` then opens a transaction of its
    own that commits or rolls back with its block, never joining someone else's."""
    if not conn.autocommit or conn.info.transaction_status != pq.TransactionStatus.IDLE:
        raise RuntimeError(f"{user} needs an idle connection in autocommit mode")


def require_read_committed_transaction(conn: Conn, user: str) -> None:
    """Raises unless ``conn`` is inside a READ COMMITTED transaction, for writes that join the
    caller's transaction and rely on each statement taking a fresh snapshot (for example a
    count made after waiting on a row lock must see what the lock holder committed)."""
    in_transaction = conn.info.transaction_status == pq.TransactionStatus.INTRANS
    if in_transaction:
        [(level,)] = conn.execute("select current_setting('transaction_isolation')").fetchall()
        if level == "read committed":
            return
    raise RuntimeError(f"{user} needs a READ COMMITTED transaction")


@contextmanager
def read_committed_transaction(conn: Conn) -> Generator[Conn]:
    """Runs the block in a transaction of its own at READ COMMITTED, committed when the block
    ends (rolled back if it raises), whatever the session's default isolation level.

    Each statement then takes a fresh snapshot, which the rate-limit count, the upload claim and
    the ingest rely on (a statement that waited on a row lock sees what the holder committed).
    The connection must be idle and in autocommit mode, so the transaction is never someone
    else's."""
    require_idle_autocommit(conn, "read_committed_transaction")
    with conn.transaction():
        # The first statement of the transaction: only then may the level still be set.
        conn.execute("set transaction isolation level read committed")
        yield conn


@contextmanager
def as_user(conn: Conn, caller: Caller) -> Generator[Conn]:
    """Runs the block in a transaction as ``authenticated``, with ``request.jwt.claims`` set to
    the caller's verified claims (what ``auth.uid()`` and the RLS policies read).

    Both are transaction-local (``set local`` / ``set_config(..., true)``), so they end with the
    block. The connection must be idle and in autocommit mode: inside an outer transaction they
    would outlive it.
    """
    require_idle_autocommit(conn, "as_user")
    with conn.transaction():
        conn.execute("set local role authenticated")
        conn.execute(
            "select set_config('request.jwt.claims', %s, true)", (json.dumps(dict(caller.claims)),)
        )
        yield conn
