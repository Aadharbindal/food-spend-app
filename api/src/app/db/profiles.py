"""The profile lock: the one place a user's ``profiles`` row is locked (M2 design 7.3).

The upload's claim and the ingest both take it first in their transactions, so:

- one user's claims and ingests run one after the other (two concurrent claims cannot both pass
  the in-flight count, and two ingests cannot deadlock on their ``last_active_at`` updates);
- an account deletion (``DELETE /v1/me``, M2c) that tombstones the profile under the same lock
  waits for them, and they refuse a profile tombstoned before them.

``FOR NO KEY UPDATE``, not ``FOR SHARE``: with ``FOR SHARE`` two ingests by one user would both
pass the check and then deadlock on their ``last_active_at`` updates. It still lets foreign-key
checks (``FOR KEY SHARE``) through, so inserting the user's rows never waits on it.
"""

from __future__ import annotations

import uuid
from typing import LiteralString

from app.db.pool import Conn, require_read_committed_transaction

__all__ = ["Tombstoned", "lock_live_profile"]


class Tombstoned(Exception):
    """The user's account is being deleted (or has no profile): nothing may be added to it."""

    def __init__(self) -> None:
        super().__init__("the user's profile is tombstoned or missing")


_LOCK_PROFILE: LiteralString = (
    "select tombstoned_at from public.profiles where id = %s for no key update"
)


def lock_live_profile(conn: Conn, user_id: uuid.UUID) -> None:
    """Locks the user's profile until the caller's READ COMMITTED transaction ends, and raises
    ``Tombstoned`` if the profile is tombstoned or missing (the caller rolls back).

    Outside a transaction the lock would end with its own statement, so that is refused."""
    require_read_committed_transaction(conn, "lock_live_profile")
    rows = conn.execute(_LOCK_PROFILE, (user_id,)).fetchall()
    if not rows or rows[0][0] is not None:
        raise Tombstoned
