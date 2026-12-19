"""The profile lock: the one place a user's ``profiles`` row is locked (M2 design 7.3).

The upload's claim and the ingest both take it first in their transactions, so:

- one user's claims and ingests run one after the other (two concurrent claims cannot both pass
  the in-flight count, and two ingests cannot deadlock on their ``last_active_at`` updates);
- an account deletion (``DELETE /v1/me``, M2c-1 spec 7.3) that tombstones the profile under the
  same lock (``lock_profile``, which reports a tombstone instead of refusing it) waits for them,
  and they refuse a profile tombstoned before them.

``FOR NO KEY UPDATE``, not ``FOR SHARE``: with ``FOR SHARE`` two ingests by one user would both
pass the check and then deadlock on their ``last_active_at`` updates. It still lets foreign-key
checks (``FOR KEY SHARE``) through, so inserting the user's rows never waits on it.
"""

from __future__ import annotations

import uuid
from typing import Literal, LiteralString

from app.db.pool import Conn, require_read_committed_transaction

__all__ = ["ProfileState", "Tombstoned", "lock_live_profile", "lock_profile"]


# "missing": the user has no profile (never consented, or the deletion already removed it).
type ProfileState = Literal["live", "tombstoned", "missing"]


class Tombstoned(Exception):
    """The user's account is being deleted (or has no profile): nothing may be added to it."""

    def __init__(self) -> None:
        super().__init__("the user's profile is tombstoned or missing")


_LOCK_PROFILE: LiteralString = (
    "select tombstoned_at from public.profiles where id = %s for no key update"
)


def lock_profile(conn: Conn, user_id: uuid.UUID) -> ProfileState:
    """Locks the user's profile, if there is one, until the caller's READ COMMITTED transaction
    ends, and says what state it is in. Only the account deletion uses it directly: it must go
    on with a tombstoned or missing profile.

    Outside a transaction the lock would end with its own statement, so that is refused."""
    require_read_committed_transaction(conn, "lock_profile")
    rows = conn.execute(_LOCK_PROFILE, (user_id,)).fetchall()
    if not rows:
        return "missing"
    return "live" if rows[0][0] is None else "tombstoned"


def lock_live_profile(conn: Conn, user_id: uuid.UUID) -> None:
    """``lock_profile``, raising ``Tombstoned`` if the profile is tombstoned or missing (the
    caller rolls back)."""
    if lock_profile(conn, user_id) != "live":
        raise Tombstoned
