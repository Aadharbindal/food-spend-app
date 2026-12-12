"""`take_rate_limit` against the real database, as the API's own login role."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import quote

import psycopg
import pytest
from pydantic import SecretStr
from tests.db_harness import Stack, TestUser

from app.api.settings import Settings
from app.db.pool import Pool, open_pool
from app.db.rate_limit import BUCKETS, RateLimit, take_rate_limit

pytestmark = pytest.mark.db

MakeUser = Callable[..., TestUser]
HOUR = timedelta(hours=1)
THREADS = 20


def _bucket() -> str:
    return f"test-{uuid.uuid4().hex}"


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
    pool = open_pool(stack_settings.model_copy(update={"database_url": SecretStr(url)}))
    try:
        yield pool
    finally:
        pool.close()


def test_buckets() -> None:
    assert {"upload": RateLimit(30, HOUR), "consent": RateLimit(10, HOUR)} == BUCKETS


def test_rate_limit_allows_limit_then_refuses(db_pool: Pool, make_user: MakeUser) -> None:
    user, bucket = make_user(), _bucket()
    decisions = [take_rate_limit(db_pool, user.id, bucket, 3, HOUR) for _ in range(4)]
    assert [decision.allowed for decision in decisions] == [True, True, True, False]


def test_buckets_and_users_are_counted_apart(db_pool: Pool, make_user: MakeUser) -> None:
    first, second, bucket = make_user(), make_user(), _bucket()
    assert take_rate_limit(db_pool, first.id, bucket, 1, HOUR).allowed
    assert not take_rate_limit(db_pool, first.id, bucket, 1, HOUR).allowed
    assert take_rate_limit(db_pool, first.id, _bucket(), 1, HOUR).allowed
    assert take_rate_limit(db_pool, second.id, bucket, 1, HOUR).allowed


@pytest.mark.parametrize("pool_name", ["db_pool", "serializable_pool"])
def test_rate_limit_concurrent_calls_are_exact(
    request: pytest.FixtureRequest, make_user: MakeUser, pool_name: str
) -> None:
    pool: Pool = request.getfixturevalue(pool_name)
    user, bucket = make_user(), _bucket()

    def take(_: int) -> bool:
        return take_rate_limit(pool, user.id, bucket, 5, HOUR).allowed

    with ThreadPoolExecutor(max_workers=THREADS) as executor:
        allowed = list(executor.map(take, range(THREADS)))

    assert allowed.count(True) == 5


def test_retry_after_counts_down_to_the_window_end(
    stack: Stack, db_pool: Pool, make_user: MakeUser
) -> None:
    user, bucket = make_user(), _bucket()
    first = take_rate_limit(db_pool, user.id, bucket, 1, HOUR)
    assert first.allowed
    assert first.retry_after_seconds == 0

    _move_window_back(stack, user, bucket, HOUR - timedelta(seconds=30))  # 30 s left
    refused = take_rate_limit(db_pool, user.id, bucket, 1, HOUR)

    assert not refused.allowed
    assert 29 <= refused.retry_after_seconds <= 30


def test_a_new_window_opens_after_the_last_one_ends(
    stack: Stack, db_pool: Pool, make_user: MakeUser
) -> None:
    user, bucket = make_user(), _bucket()
    assert take_rate_limit(db_pool, user.id, bucket, 1, HOUR).allowed
    assert not take_rate_limit(db_pool, user.id, bucket, 1, HOUR).allowed

    _move_window_back(stack, user, bucket, HOUR)

    assert take_rate_limit(db_pool, user.id, bucket, 1, HOUR).allowed
