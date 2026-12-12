"""The database dependencies in a running app: `get_conn` and `enforce_rate_limit`."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Annotated

import psycopg
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from tests.conftest import STACK_APP_VERSION
from tests.db_harness import TestUser

from app.api.dependencies import enforce_rate_limit
from app.db.pool import get_conn

MakeUser = Callable[..., TestUser]
LIMITED_PATH = "/probe/limited"


def _headers(user: TestUser, request_id: str | None = None) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {user.token}",
        "X-App-Version": STACK_APP_VERSION,
        "X-Request-ID": request_id or str(uuid.uuid4()),
    }


def _limited_route(
    app: FastAPI, bucket: str, limit: int | None = None, window: timedelta | None = None
) -> None:
    """A test-only route behind `enforce_rate_limit(bucket, limit, window)`."""

    @app.get(LIMITED_PATH, dependencies=[Depends(enforce_rate_limit(bucket, limit, window))])
    def limited() -> dict[str, bool]:
        return {"ok": True}


@pytest.mark.db
def test_get_conn_is_a_pool_connection_as_the_api_role(
    api_app: FastAPI, api_client: TestClient
) -> None:
    @api_app.get("/probe/conn")
    def probe(conn: Annotated[psycopg.Connection[tuple[object, ...]], Depends(get_conn)]) -> str:
        row = conn.execute("select current_user").fetchone()
        return str(row[0] if row else None)

    response = api_client.get("/probe/conn")

    assert response.json() == "fsa_api_local"


@pytest.mark.db
def test_rate_limited_request_gets_429_with_retry_after(
    api_app: FastAPI, api_client: TestClient, make_user: MakeUser
) -> None:
    user = make_user()
    _limited_route(api_app, f"test-{uuid.uuid4().hex}", 1, timedelta(hours=1))
    assert api_client.get(LIMITED_PATH, headers=_headers(user)).status_code == 200

    request_id = str(uuid.uuid4())
    response = api_client.get(LIMITED_PATH, headers=_headers(user, request_id))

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

    statuses = [api_client.get(LIMITED_PATH, headers=_headers(user)).status_code for _ in range(11)]

    assert statuses == [200] * 10 + [429]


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
