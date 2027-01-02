"""`take_rate_limit` against the real database, as the API's own login role."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import quote

import psycopg
import pytest
from psycopg import pq
from pydantic import SecretStr
from tests.db_harness import MakeUser, Stack, TestUser

from app.config import Settings
from app.db.pool import Pool, open_pool
from app.db.rate_limit import (
    BUCKETS,
    RateLimit,
    RateLimitDecision,
    UserGone,
    take_rate_limit,
)

pytestmark = pytest.mark.db

HOUR = timedelta(hours=1)
THREADS = 20


def _bucket() -> str:
    return f"test-{uuid.uuid4().hex}"


def _take(pool: Pool, user: TestUser, bucket: str, limit: int) -> RateLimitDecision:
    """One rate-limit call on a connection of its own from `pool`."""
    with pool.connection() as conn:
        return take_rate_limit(conn, user.id, bucket, limit, HOUR)


def _count(stack: Stack, user: TestUser, bucket: str) -> int | None:
    """The committed count of `(user, bucket)`, read on another connection."""
    with psycopg.connect(stack.postgres_url) as conn:
        row = conn.execute(
            "select count from public.rate_limits where user_id = %s and bucket = %s",
            (user.id, bucket),
        ).fetchone()
    return None if row is None else int(row[0])


def _move_window_back(stack: Stack, user: TestUser, bucket: str, by: timedelta) -> None:
    """Fakes elapsed time: the window opened `by` ago (written as the superuser)."""
    with psycopg.connect(stack.postgres_url) as conn:
        conn.execute(
            "update public.rate_limits set window_start = now() - %s"
            " where user_id = %s and bucket = %s",
            (by, user.id, bucket),
        )


@pytest.fixture(scope="module")
def serializable_pool(stack_settings: Settings) -> Iterator[Pool]:
    """A pool whose sessions default to SERIALIZABLE. Under it, concurrent calls for one bucket
    fail with 40001 unless take_rate_limit sets READ COMMITTED for its own transaction."""
    options = quote("-c default_transaction_isolation=serializable")
    url = f"{stack_settings.database_url.get_secret_value()}?options={options}"
    with open_pool(stack_settings.model_copy(update={"database_url": SecretStr(url)})) as pool:
        yield pool


def test_buckets() -> None:
    assert {
        "upload": RateLimit(120, HOUR),
        "consent": RateLimit(10, HOUR),
        "feedback": RateLimit(30, HOUR),
        "pdf": RateLimit(60, HOUR),
        "correction": RateLimit(60, HOUR),
        "item_delete": RateLimit(60, HOUR),
        "inbound_address": RateLimit(10, HOUR),
        "inbound_state": RateLimit(600, HOUR),
        "inbound_email": RateLimit(100, timedelta(days=1)),
        "export": RateLimit(5, timedelta(days=1)),
        "delete": RateLimit(3, HOUR),
    } == BUCKETS


def test_upload_bucket_allows_120_per_hour() -> None:
    # Heavy testers bring 100 or more invoices on day one; the per-user limit still stops abuse.
    assert BUCKETS["upload"] == RateLimit(120, timedelta(hours=1))


def test_rate_limit_allows_limit_then_refuses(db_pool: Pool, make_user: MakeUser) -> None:
    user, bucket = make_user(), _bucket()
    decisions = [_take(db_pool, user, bucket, 3) for _ in range(4)]
    assert [decision.allowed for decision in decisions] == [True, True, True, False]


def test_buckets_and_users_are_counted_apart(db_pool: Pool, make_user: MakeUser) -> None:
    first, second, bucket = make_user(), make_user(), _bucket()
    assert _take(db_pool, first, bucket, 1).allowed
    assert not _take(db_pool, first, bucket, 1).allowed
    assert _take(db_pool, first, _bucket(), 1).allowed
    assert _take(db_pool, second, bucket, 1).allowed


@pytest.mark.parametrize("pool_name", ["db_pool", "serializable_pool"])
def test_rate_limit_concurrent_calls_are_exact(
    request: pytest.FixtureRequest, make_user: MakeUser, pool_name: str
) -> None:
    pool: Pool = request.getfixturevalue(pool_name)
    user, bucket = make_user(), _bucket()

    def take(_: int) -> bool:
        return _take(pool, user, bucket, 5).allowed

    with ThreadPoolExecutor(max_workers=THREADS) as executor:
        allowed = list(executor.map(take, range(THREADS)))

    assert allowed.count(True) == 5


def test_retry_after_counts_down_to_the_window_end(
    stack: Stack, db_pool: Pool, make_user: MakeUser
) -> None:
    user, bucket = make_user(), _bucket()
    first = _take(db_pool, user, bucket, 1)
    assert first.allowed
    assert first.retry_after_seconds == 0

    _move_window_back(stack, user, bucket, HOUR - timedelta(seconds=30))  # 30 s left
    refused = _take(db_pool, user, bucket, 1)

    assert not refused.allowed
    assert 29 <= refused.retry_after_seconds <= 30


def test_a_new_window_opens_after_the_last_one_ends(
    stack: Stack, db_pool: Pool, make_user: MakeUser
) -> None:
    user, bucket = make_user(), _bucket()
    assert _take(db_pool, user, bucket, 1).allowed
    assert not _take(db_pool, user, bucket, 1).allowed

    _move_window_back(stack, user, bucket, HOUR)

    assert _take(db_pool, user, bucket, 1).allowed


def test_a_call_commits_on_its_own(stack: Stack, db_pool: Pool, make_user: MakeUser) -> None:
    """The count is committed before take_rate_limit returns, and the connection is left idle,
    so a later failure on the same connection cannot undo it."""
    user, bucket = make_user(), _bucket()
    with db_pool.connection() as conn:
        take_rate_limit(conn, user.id, bucket, 3, HOUR)
        assert conn.info.transaction_status == pq.TransactionStatus.IDLE
        assert _count(stack, user, bucket) == 1


def test_rate_limit_refuses_a_connection_inside_a_transaction(
    stack: Stack, db_pool: Pool, make_user: MakeUser
) -> None:
    """Joined to the caller's transaction, the count would roll back with it."""
    user, bucket = make_user(), _bucket()
    with (
        db_pool.connection() as conn,
        conn.transaction(),
        pytest.raises(RuntimeError, match="idle connection"),
    ):
        take_rate_limit(conn, user.id, bucket, 3, HOUR)
    assert _count(stack, user, bucket) is None


def test_rate_limit_refuses_a_connection_outside_autocommit(
    stack: Stack, make_user: MakeUser
) -> None:
    user, bucket = make_user(), _bucket()
    with (
        psycopg.connect(stack.api_database_url) as conn,
        pytest.raises(RuntimeError, match="idle connection in autocommit mode"),
    ):
        take_rate_limit(conn, user.id, bucket, 3, HOUR)
    assert _count(stack, user, bucket) is None


def test_a_user_gone_from_auth_raises_user_gone(db_pool: Pool) -> None:
    """The count's row references the Auth user (23503 once it is deleted): a typed error the
    API answers with 401, and the connection is left idle for the request's next use."""
    with db_pool.connection() as conn:
        with pytest.raises(UserGone):
            take_rate_limit(conn, uuid.uuid4(), _bucket(), 3, HOUR)
        assert conn.info.transaction_status == pq.TransactionStatus.IDLE
