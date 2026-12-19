"""The database dependencies in a running app: `get_conn` and `enforce_rate_limit`."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from tests.db_harness import (
    STACK_APP_VERSION,
    MakeUser,
    Stack,
    auth_headers,
    single_connection_pool,
)

from app.api.auth import current_caller
from app.api.dependencies import enforce_rate_limit, get_conn, release_conn
from app.api.state import pool_of
from app.db.pool import Conn
from app.identity import Caller

LIMITED_PATH = "/probe/limited"
HOUR = timedelta(hours=1)


def _limited_route(
    app: FastAPI, bucket: str, limit: int | None = None, window: timedelta | None = None
) -> None:
    """A test-only route behind `enforce_rate_limit(bucket, limit, window)`."""

    @app.get(LIMITED_PATH, dependencies=[Depends(enforce_rate_limit(bucket, limit, window))])
    def limited() -> dict[str, bool]:
        return {"ok": True}


@pytest.mark.db
def test_get_conn_is_a_pool_connection_as_the_api_role(
    api_app: FastAPI, api_client: TestClient, make_user: MakeUser
) -> None:
    @api_app.get("/probe/conn")
    def probe(conn: Annotated[Conn, Depends(get_conn)]) -> str:
        row = conn.execute("select current_user").fetchone()
        return str(row[0] if row else None)

    response = api_client.get("/probe/conn", headers=auth_headers(make_user()))

    assert response.json() == "fsa_api_local"


@pytest.mark.db
def test_get_conn_needs_a_signed_in_caller(api_app: FastAPI, api_client: TestClient) -> None:
    @api_app.get("/probe/conn")
    def probe(conn: Annotated[Conn, Depends(get_conn)]) -> None:  # never runs
        raise AssertionError("reached the route without a caller")

    response = api_client.get("/probe/conn", headers={"X-App-Version": STACK_APP_VERSION})

    assert response.status_code == 401


@pytest.mark.db
def test_a_request_holds_one_pooled_connection_at_a_time(
    stack: Stack, api_app: FastAPI, api_client: TestClient, make_user: MakeUser
) -> None:
    """`get_conn` is declared before `current_caller` here on purpose. With a one-connection
    pool, taking the request's connection before the caller's tombstone check would wait for
    a second connection and time out (500)."""

    @api_app.get("/probe/one-connection")
    def probe(
        conn: Annotated[Conn, Depends(get_conn)],
        caller: Annotated[Caller, Depends(current_caller)],
    ) -> str:
        return str(caller.user_id)

    user = make_user()
    with single_connection_pool(stack, api_app):
        response = api_client.get("/probe/one-connection", headers=auth_headers(user))

    assert response.status_code == 200
    assert response.json() == str(user.id)


@pytest.mark.db
def test_release_conn_returns_the_request_connection_early(
    stack: Stack, api_app: FastAPI, api_client: TestClient, make_user: MakeUser
) -> None:
    """After `release_conn` the one connection of a one-connection pool is free again inside
    the same request; releasing twice, and the request's own end, do nothing more."""

    @api_app.get("/probe/release", dependencies=[Depends(get_conn)])
    def probe(request: Request) -> bool:
        release_conn(request)
        release_conn(request)
        with pool_of(request).connection(timeout=1) as conn:
            return conn.execute("select true").fetchone() == (True,)

    with single_connection_pool(stack, api_app):
        response = api_client.get("/probe/release", headers=auth_headers(make_user()))

    assert response.json() is True


@pytest.mark.db
def test_release_conn_without_a_request_connection_does_nothing(
    api_app: FastAPI, api_client: TestClient
) -> None:
    @api_app.get("/probe/release-none")
    def probe(request: Request) -> bool:
        release_conn(request)
        return True

    response = api_client.get("/probe/release-none", headers={"X-App-Version": STACK_APP_VERSION})

    assert response.json() is True


@pytest.mark.db
def test_rate_limited_request_gets_429_with_retry_after(
    api_app: FastAPI, api_client: TestClient, make_user: MakeUser
) -> None:
    user = make_user()
    _limited_route(api_app, f"test-{uuid.uuid4().hex}", 1, HOUR)
    assert api_client.get(LIMITED_PATH, headers=auth_headers(user)).status_code == 200

    request_id = str(uuid.uuid4())
    response = api_client.get(LIMITED_PATH, headers=auth_headers(user, request_id))

    assert response.status_code == 429
    assert response.json() == {
        "error": {
            "code": "rate_limited",
            "message": "Too many requests. Try again later.",
            "request_id": request_id,
        }
    }
    assert response.headers["X-Request-ID"] == request_id
    assert 3590 <= int(response.headers["Retry-After"]) <= 3600


@pytest.mark.db
def test_named_bucket_uses_its_limit(
    api_app: FastAPI, api_client: TestClient, make_user: MakeUser
) -> None:
    user = make_user()
    _limited_route(api_app, "consent")  # 10 per hour

    statuses = [
        api_client.get(LIMITED_PATH, headers=auth_headers(user)).status_code for _ in range(11)
    ]

    assert statuses == [200] * 10 + [429]


@pytest.mark.db
def test_a_failed_route_still_counts_against_the_limit(
    stack: Stack, api_app: FastAPI, api_client: TestClient, make_user: MakeUser
) -> None:
    """The rate limit runs on the request's connection but commits on its own: a route whose
    write transaction on that connection fails does not roll the count back. One connection
    in the pool, so the route really reuses the rate limit's connection."""

    @api_app.get(
        "/probe/limited-write",
        dependencies=[Depends(enforce_rate_limit(f"test-{uuid.uuid4().hex}", 1, HOUR))],
    )
    def limited_write(conn: Annotated[Conn, Depends(get_conn)]) -> None:
        with conn.transaction():
            conn.execute("select 1")
            raise LookupError("fault injected inside the route's transaction")

    user = make_user()
    with single_connection_pool(stack, api_app):
        statuses = [
            api_client.get("/probe/limited-write", headers=auth_headers(user)).status_code
            for _ in range(2)
        ]

    assert statuses == [500, 429]


@pytest.mark.db
def test_rate_limit_needs_a_signed_in_caller(api_app: FastAPI, api_client: TestClient) -> None:
    _limited_route(api_app, "upload")
    response = api_client.get(LIMITED_PATH, headers={"X-App-Version": STACK_APP_VERSION})
    assert response.status_code == 401


def test_unknown_bucket_is_refused_at_startup() -> None:
    with pytest.raises(KeyError):
        enforce_rate_limit("no-such-bucket")


@pytest.mark.parametrize(
    ("limit", "window"), [(5, None), (None, timedelta(hours=1))], ids=["limit only", "window only"]
)
def test_limit_and_window_go_together(limit: int | None, window: timedelta | None) -> None:
    with pytest.raises(ValueError, match="together"):
        enforce_rate_limit("upload", limit, window)
