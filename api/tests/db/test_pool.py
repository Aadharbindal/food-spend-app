"""The connection pool and `as_user` against the real database, as the API's own login role."""

from __future__ import annotations

import os
import time
import uuid

import psycopg
import pytest
from psycopg import pq
from tests.db_harness import MakeUser, Stack

from app.api.settings import Settings
from app.db.pool import Pool, as_user, open_pool, read_committed_transaction

pytestmark = pytest.mark.db

API_LOGIN_ROLE = "fsa_api_local"


def _insert_invoice(pool: Pool, user_id: uuid.UUID) -> None:
    """One minimal invoice row, written as fsa_api (the API's write path)."""
    with pool.connection() as conn:
        conn.execute(
            "insert into public.invoices (user_id, sha256) values (%s, %s)",
            (user_id, os.urandom(32).hex()),
        )


def _role_and_claims(conn: psycopg.Connection[tuple[object, ...]]) -> tuple[object, ...] | None:
    return conn.execute(
        "select current_user, coalesce(current_setting('request.jwt.claims', true), '')"
    ).fetchone()


def test_pool_connections_are_autocommit(db_pool: Pool) -> None:
    with db_pool.connection() as conn:
        assert conn.autocommit
        assert _role_and_claims(conn) == (API_LOGIN_ROLE, "")


def test_as_user_sees_only_own_rows(db_pool: Pool, make_user: MakeUser) -> None:
    owner, other = make_user(), make_user()
    _insert_invoice(db_pool, owner.id)
    _insert_invoice(db_pool, other.id)

    with db_pool.connection() as conn, as_user(conn, owner.caller()) as user_conn:
        # No user_id predicate on purpose: RLS alone must hide the other user's row.
        rows = user_conn.execute("select user_id from public.invoices").fetchall()

    assert rows == [(owner.id,)]


def test_as_user_runs_as_authenticated_with_the_callers_claims(
    db_pool: Pool, make_user: MakeUser
) -> None:
    user = make_user()
    with db_pool.connection() as conn, as_user(conn, user.caller()) as user_conn:
        row = user_conn.execute("select current_user, auth.uid()").fetchone()
    assert row == ("authenticated", user.id)


def test_as_user_cannot_write(db_pool: Pool, make_user: MakeUser) -> None:
    user = make_user()
    with (
        db_pool.connection() as conn,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        as_user(conn, user.caller()) as user_conn,
    ):
        user_conn.execute(
            "insert into public.invoices (user_id, sha256) values (%s, %s)",
            (user.id, os.urandom(32).hex()),
        )


@pytest.mark.parametrize("fails", [False, True], ids=["after success", "after an error"])
def test_as_user_ends_with_its_transaction(db_pool: Pool, make_user: MakeUser, fails: bool) -> None:
    """The role and claims are transaction-local: the connection goes back to the pool as
    fsa_api, idle, with no claims, whether the block succeeded or raised."""
    user = make_user()
    with db_pool.connection() as conn:
        try:
            with as_user(conn, user.caller()):
                if fails:
                    raise LookupError("fault injected inside as_user")
        except LookupError:
            pass
        assert conn.info.transaction_status == pq.TransactionStatus.IDLE
        assert _role_and_claims(conn) == (API_LOGIN_ROLE, "")


def test_as_user_refuses_a_connection_inside_a_transaction(
    db_pool: Pool, make_user: MakeUser
) -> None:
    """Inside an outer transaction `set local` would outlive the block, so it is refused."""
    user = make_user()
    with db_pool.connection() as conn, conn.transaction():
        with pytest.raises(RuntimeError, match="idle connection"), as_user(conn, user.caller()):
            pass  # never runs: as_user refuses before the body
        assert _role_and_claims(conn) == (API_LOGIN_ROLE, "")


def _terminate_backend(stack: Stack, pid: int) -> None:
    """Kills one server process as the superuser and waits until it is gone."""
    with psycopg.connect(stack.postgres_url, autocommit=True) as admin:
        admin.execute("select pg_terminate_backend(%s)", (pid,))
        for _ in range(100):
            row = admin.execute(
                "select count(*) from pg_stat_activity where pid = %s", (pid,)
            ).fetchone()
            if row == (0,):
                return
            time.sleep(0.05)
    raise AssertionError("the terminated backend did not exit")


def test_pool_replaces_a_connection_the_server_closed(
    stack: Stack, stack_settings: Settings
) -> None:
    """After a database restart or an idle kill, the next checkout still works: the pool
    checks a connection before handing it out and replaces a dead one."""
    with open_pool(stack_settings) as pool:
        with pool.connection() as conn:
            row = conn.execute("select pg_backend_pid()").fetchone()
        assert row is not None
        _terminate_backend(stack, int(row[0]))

        with pool.connection() as conn:
            assert conn.execute("select 1").fetchone() == (1,)


def _isolation(conn: psycopg.Connection[tuple[object, ...]]) -> object:
    row = conn.execute("select current_setting('transaction_isolation')").fetchone()
    assert row is not None
    return row[0]


def test_read_committed_transaction_pins_the_level_whatever_the_session_default(
    db_pool: Pool,
) -> None:
    with db_pool.connection() as conn:
        conn.execute("set default_transaction_isolation = 'serializable'")
        try:
            with read_committed_transaction(conn):
                assert conn.info.transaction_status == pq.TransactionStatus.INTRANS
                assert _isolation(conn) == "read committed"
            assert conn.info.transaction_status == pq.TransactionStatus.IDLE
        finally:
            conn.execute("reset default_transaction_isolation")


def test_read_committed_transaction_refuses_a_connection_inside_a_transaction(
    db_pool: Pool,
) -> None:
    """Joining the caller's transaction would set its level too late, or commit with it."""
    with (
        db_pool.connection() as conn,
        conn.transaction(),
        pytest.raises(RuntimeError, match="idle connection"),
        read_committed_transaction(conn),
    ):
        pass  # never runs: refused before the body
