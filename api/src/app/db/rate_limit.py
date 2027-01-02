"""Per-user rate limits, counted in Postgres by ``public.take_rate_limit`` (a fixed window).

Each call runs in its own short READ COMMITTED transaction (global constraints), committed before
it returns: a request refused or failed later still counts, even on the same connection. The SQL
function reads ``now()``, which is the transaction start, and under REPEATABLE READ or
SERIALIZABLE concurrent calls for one bucket would fail with 40001 instead of queueing on the
row lock.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from types import MappingProxyType
from typing import LiteralString, NamedTuple, cast

from psycopg import errors

from app.db.pool import Conn, read_committed_transaction

__all__ = ["BUCKETS", "RateLimit", "RateLimitDecision", "UserGone", "take_rate_limit"]


class RateLimit(NamedTuple):
    limit: int
    window: timedelta


# The named buckets (global constraints). Rejected uploads count too.
BUCKETS: MappingProxyType[str, RateLimit] = MappingProxyType(
    {
        # Heavy testers upload 100 or more invoices on day one; one parse per file is cheap.
        "upload": RateLimit(120, timedelta(hours=1)),
        "consent": RateLimit(10, timedelta(hours=1)),
        "feedback": RateLimit(30, timedelta(hours=1)),
        "pdf": RateLimit(60, timedelta(hours=1)),
        "correction": RateLimit(60, timedelta(hours=1)),
        "item_delete": RateLimit(60, timedelta(hours=1)),
        "export": RateLimit(5, timedelta(days=1)),
        "delete": RateLimit(3, timedelta(hours=1)),
        "inbound_address": RateLimit(10, timedelta(hours=1)),
        # The app asks every 10 seconds while its page waits for Gmail's link.
        "inbound_state": RateLimit(600, timedelta(hours=1)),
        # Order emails that came in by themselves, each try counted.
        "inbound_email": RateLimit(100, timedelta(days=1)),
    }
)


class UserGone(Exception):
    """The Auth user no longer exists (their account deletion finished), so no call of theirs
    can be counted: the count's row references ``auth.users`` (23503). Their access token may
    still verify until it expires; the API answers it 401, and ``DELETE /v1/me`` 204."""

    def __init__(self) -> None:
        super().__init__("the auth user no longer exists")


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    # When refused: whole seconds until the window ends (at least 1). 0 when allowed.
    retry_after_seconds: int


_TAKE: LiteralString = "select public.take_rate_limit(%s, %s, %s, %s)"
# Read in the same transaction as _TAKE, so now() is the instant the call was counted at. With
# no row (deleted meanwhile with its user) the full window is the safe answer.
_SECONDS_LEFT = """
select greatest(
  1,
  ceil(coalesce(
    (select extract(epoch from window_start + %(window)s - now())
       from public.rate_limits where user_id = %(user_id)s and bucket = %(bucket)s),
    %(window_seconds)s
  ))
)::integer
"""


def _scalar(
    conn: Conn, query: LiteralString, params: Sequence[object] | Mapping[str, object]
) -> object:
    """The single value of a one-row, one-column select (anything else raises ValueError)."""
    [(value,)] = conn.execute(query, params).fetchall()
    return value


def take_rate_limit(
    conn: Conn, user_id: uuid.UUID, bucket: str, limit: int, window: timedelta
) -> RateLimitDecision:
    """Counts one call for ``(user_id, bucket)``; allowed while within ``limit`` per ``window``.

    ``conn`` must be idle and in autocommit mode (a request's ``get_conn`` connection before the
    route writes): the count commits on its own and never joins the caller's transaction.
    Raises ``UserGone`` when the Auth user no longer exists."""
    with read_committed_transaction(conn):
        try:
            allowed = _scalar(conn, _TAKE, (user_id, bucket, limit, window)) is True
        except errors.ForeignKeyViolation:
            # The only foreign key the count's row has is its user's (rate_limits.user_id).
            raise UserGone from None
        if allowed:
            return RateLimitDecision(allowed=True, retry_after_seconds=0)
        seconds_left = _scalar(
            conn,
            _SECONDS_LEFT,
            {
                "user_id": user_id,
                "bucket": bucket,
                "window": window,
                "window_seconds": math.ceil(window.total_seconds()),
            },
        )
    return RateLimitDecision(allowed=False, retry_after_seconds=cast(int, seconds_left))
