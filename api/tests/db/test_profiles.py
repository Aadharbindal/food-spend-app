"""`lock_profile` and `lock_live_profile`: the profile lock that serialises one user's claims
and ingests and refuses an account being deleted, against the real database as the API role."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import psycopg
import pytest
from psycopg import errors
from tests.db_harness import MakeUser, Stack, admin_rows, give_consent

from app.config import Settings
from app.db.pool import Pool, read_committed_transaction
from app.db.profiles import Tombstoned, lock_live_profile, lock_profile

pytestmark = pytest.mark.db


def _try_lock(stack: Stack, user_id: uuid.UUID, mode: str) -> bool:
    """True if another session can take the profile row in ``mode`` right now."""
    with psycopg.connect(stack.postgres_url) as other:
        try:
            other.execute(
                f"select 1 from public.profiles where id = %s for {mode} nowait",  # noqa: S608 - fixed modes
                (user_id,),
            )
        except errors.LockNotAvailable:
            return False
    return True


def test_a_live_profile_is_locked_until_the_transaction_ends(
    db_pool: Pool, stack: Stack, stack_settings: Settings, make_user: MakeUser
) -> None:
    """FOR NO KEY UPDATE: a second claim or ingest (or FOR SHARE) waits, but a foreign-key
    check (FOR KEY SHARE, e.g. a new invoice row of the user) does not."""
    user = make_user()
    give_consent(stack, stack_settings, user)
    with db_pool.connection() as conn:
        with read_committed_transaction(conn):
            lock_live_profile(conn, user.id)
            assert not _try_lock(stack, user.id, "no key update")
            assert not _try_lock(stack, user.id, "share")
            assert _try_lock(stack, user.id, "key share")
        assert _try_lock(stack, user.id, "no key update")


@pytest.mark.parametrize("profile", ["tombstoned", "missing"])
def test_a_tombstoned_or_missing_profile_is_refused(
    db_pool: Pool, stack: Stack, make_user: MakeUser, profile: str
) -> None:
    user = make_user()
    if profile == "tombstoned":
        admin_rows(
            stack,
            "insert into public.profiles (id, tombstoned_at) values (%s, now()) returning id",
            (user.id,),
        )
    with (
        db_pool.connection() as conn,
        read_committed_transaction(conn),
        pytest.raises(Tombstoned),
    ):
        lock_live_profile(conn, user.id)


def test_the_lock_is_refused_outside_a_transaction(db_pool: Pool, make_user: MakeUser) -> None:
    """Outside a transaction the lock would end with its own statement: it would lock nothing."""
    user = make_user()
    with db_pool.connection() as conn, pytest.raises(RuntimeError, match="READ COMMITTED"):
        lock_live_profile(conn, user.id)


@pytest.mark.parametrize("profile", ["live", "tombstoned", "missing"])
def test_lock_profile_states(
    db_pool: Pool, stack: Stack, make_user: MakeUser, profile: str
) -> None:
    """The account deletion's lock: it reports the state instead of refusing, and still locks
    a profile that exists (tombstoned or not) until the transaction ends."""
    user = make_user()
    if profile != "missing":
        admin_rows(
            stack,
            "insert into public.profiles (id, tombstoned_at) values (%s, %s) returning id",
            (user.id, None if profile == "live" else datetime.now(UTC)),
        )
    with db_pool.connection() as conn, read_committed_transaction(conn):
        assert lock_profile(conn, user.id) == profile
        assert _try_lock(stack, user.id, "no key update") == (profile == "missing")


def test_lock_profile_is_refused_outside_a_transaction(db_pool: Pool, make_user: MakeUser) -> None:
    user = make_user()
    with db_pool.connection() as conn, pytest.raises(RuntimeError, match="READ COMMITTED"):
        lock_profile(conn, user.id)
