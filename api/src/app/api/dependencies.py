"""FastAPI dependencies shared by the /v1 routers."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Header, Request, Response

from app.api.auth import current_caller
from app.api.errors import ApiErrorCode, error_for, rate_limited, unauthorized
from app.api.state import pool_of, settings_of
from app.config import parse_version
from app.db.pool import Conn
from app.db.rate_limit import BUCKETS, RateLimit, UserGone, take_rate_limit
from app.identity import Caller

__all__ = [
    "charge_rate_limit",
    "enforce_rate_limit",
    "get_conn",
    "no_store",
    "release_conn",
    "require_app_version",
]


def require_app_version(
    request: Request,
    x_app_version: Annotated[
        str | None, Header(description="The app's version, MAJOR.MINOR.PATCH.")
    ] = None,
) -> None:
    """426 ``app_update_required`` unless ``X-App-Version`` is at least ``MIN_APP_VERSION``.

    The header is optional in the schema so that a missing one gets 426, not 422.
    """
    version = parse_version(x_app_version or "")
    # Settings validation guarantees the minimum parses; the fallback only satisfies typing.
    minimum = parse_version(settings_of(request).min_app_version) or (0, 0, 0)
    if version is None or version < minimum:
        raise error_for(ApiErrorCode.APP_UPDATE_REQUIRED)


def charge_rate_limit(
    conn: Conn, user_id: uuid.UUID, bucket: str, rule: RateLimit | None = None
) -> None:
    """Counts one call of the user in ``bucket``; past the limit raises 429 ``rate_limited`` with
    ``Retry-After`` (seconds until the window ends). ``rule`` defaults to the bucket's entry in
    ``BUCKETS``. The count commits at once (``take_rate_limit``), so ``conn`` must be idle.
    Raises ``UserGone`` when the Auth user no longer exists (the caller decides the answer)."""
    rule = rule if rule is not None else BUCKETS[bucket]
    decision = take_rate_limit(conn, user_id, bucket, rule.limit, rule.window)
    if not decision.allowed:
        raise rate_limited(decision.retry_after_seconds)


def enforce_rate_limit(
    bucket: str, limit: int | None = None, window: timedelta | None = None
) -> Callable[..., None]:
    """A dependency that counts one call of the signed-in caller in ``bucket``; past the limit
    it answers 429 ``rate_limited`` with ``Retry-After`` (seconds until the window ends).

    ``limit`` and ``window`` default to the bucket's entry in ``BUCKETS`` (an unknown bucket
    fails here, when the route is declared); give both to use an ad-hoc bucket.

    It counts on the request's own connection (``get_conn``, cached per request) in a
    transaction that commits at once, so it can be declared before or after other dependencies
    that use that connection, and a route that fails afterwards still counts.

    A caller whose Auth user is gone (their account deletion finished; the token still verifies
    until it expires) gets 401 ``unauthorized``, as ``current_caller`` answers a tombstoned one.
    """
    if (limit is None) != (window is None):
        raise ValueError("give limit and window together, or neither")
    rule = BUCKETS[bucket] if limit is None or window is None else RateLimit(limit, window)

    def count_call(
        caller: Annotated[Caller, Depends(current_caller)],
        conn: Annotated[Conn, Depends(get_conn)],
    ) -> None:
        try:
            charge_rate_limit(conn, caller.user_id, bucket, rule)
        except UserGone:
            raise unauthorized() from None

    return count_call


def get_conn(
    request: Request, _caller: Annotated[Caller, Depends(current_caller)]
) -> Iterator[Conn]:
    """Dependency: one pooled connection for the signed-in caller's request, returned when the
    request ends, or earlier by ``release_conn``.

    It depends on ``current_caller`` so FastAPI always resolves the caller (and returns its
    short tombstone-check connection) before this one is taken, whatever order a route declares
    its parameters in: a request never holds two pooled connections at once.
    """
    with ExitStack() as lease:
        conn = lease.enter_context(pool_of(request).connection())
        request.state.conn_lease = lease
        yield conn


def release_conn(request: Request) -> None:
    """Returns the request's ``get_conn`` connection to the pool now, if it took one.

    For a long route whose dependencies (consent, rate limit) are the only users of that
    connection: it does not hold a pooled connection while it streams a body or waits on other
    work. The route must not use that connection afterwards (another request may hold it); it
    takes short connections of its own instead. Calling it again does nothing.
    """
    lease: ExitStack | None = getattr(request.state, "conn_lease", None)
    if lease is not None:
        lease.close()


def no_store(response: Response) -> None:
    """Dependency: the answer is personal data, so no cache (browser, proxy or app HTTP cache)
    may keep it: ``Cache-Control: no-store``. A route that returns its own ``Response`` sets the
    header on that response instead (FastAPI does not copy it there)."""
    response.headers["Cache-Control"] = "no-store"
