"""FastAPI dependencies shared by the /v1 routers."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import ExitStack
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Header, Request

from app.api.auth import Caller, current_caller
from app.api.errors import ApiError, ApiErrorCode
from app.api.settings import settings_of
from app.api.version import parse_version
from app.db.pool import Conn, pool_of
from app.db.rate_limit import BUCKETS, RateLimit, take_rate_limit

__all__ = ["enforce_rate_limit", "get_conn", "release_conn", "require_app_version"]

UPGRADE_REQUIRED = 426
TOO_MANY_REQUESTS = 429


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
        raise ApiError(ApiErrorCode.APP_UPDATE_REQUIRED, UPGRADE_REQUIRED)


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
    """
    if (limit is None) != (window is None):
        raise ValueError("give limit and window together, or neither")
    rule = BUCKETS[bucket] if limit is None or window is None else RateLimit(limit, window)

    def rate_limited(
        caller: Annotated[Caller, Depends(current_caller)],
        conn: Annotated[Conn, Depends(get_conn)],
    ) -> None:
        decision = take_rate_limit(conn, caller.user_id, bucket, rule.limit, rule.window)
        if not decision.allowed:
            retry_after = {"Retry-After": str(decision.retry_after_seconds)}
            raise ApiError(ApiErrorCode.RATE_LIMITED, TOO_MANY_REQUESTS, retry_after)

    return rate_limited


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
