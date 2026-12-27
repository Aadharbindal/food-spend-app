"""Refused tokens are limited per client address: past 20 a minute the API answers 429 and writes
no more `auth_failed` events. A valid token is never limited."""

import uuid
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from tests.api.support import assert_error
from tests.db_harness import MakeUser, Stack, admin_rows, auth_headers
from tests.fake_clock import FakeClock, frozen_now

from app.api.auth import TokenRejectedError, refused
from app.api.auth_failures import AuthFailures, client_address

A, B, C = "192.0.2.1", "192.0.2.2", "192.0.2.3"


def _request(connecting_ip: str | None, peer: str = "10.0.0.1") -> Request:
    """As Render passes it on: `X-Forwarded-For` holds what the client sent, then the client, then
    two proxies whose addresses change (seen on a free service, 2026-12-27)."""
    headers = [(b"x-forwarded-for", b"203.0.113.7,192.0.2.9, 198.51.100.4, 10.0.0.2")]
    if connecting_ip is not None:
        headers.append((b"cf-connecting-ip", connecting_ip.encode()))
    return Request({"type": "http", "headers": headers, "client": (peer, 1234)})


def _refused_times(failures: AuthFailures, address: str, times: int) -> list[int | None]:
    return [failures.refuse(address) for _ in range(times)]


def test_a_failure_past_the_limit_answers_the_seconds_left(clock: FakeClock) -> None:
    frozen_now(clock)
    failures = AuthFailures(clock, limit=2)
    assert _refused_times(failures, A, 2) == [None, None]
    clock.advance(timedelta(seconds=15))
    assert failures.refuse(A) == 45
    assert failures.refuse(B) is None


def test_the_window_ends(clock: FakeClock) -> None:
    frozen_now(clock)
    failures = AuthFailures(clock, limit=1)
    assert _refused_times(failures, A, 2) == [None, 60]
    clock.advance(timedelta(seconds=60))
    assert failures.refuse(A) is None


def test_no_more_than_max_addresses_are_kept(clock: FakeClock) -> None:
    frozen_now(clock)
    failures = AuthFailures(clock, limit=1, max_addresses=2)
    for address in (A, B, C):
        assert failures.refuse(address) is None
    assert failures.refuse(C) == 60
    assert failures.refuse(A) is None  # the oldest was dropped to make room


def test_the_address_is_the_one_the_front_end_saw() -> None:
    """Not an entry of `X-Forwarded-For`: a client writes its start, and it ends in a proxy that
    many callers share."""
    assert client_address(_request(A), "hosted") == A


def test_only_a_hosted_deployment_reads_the_header() -> None:
    assert client_address(_request("1.1.1.1", peer=B), "local") == B
    assert client_address(_request(None, peer=B), "hosted") == B


def test_ipv6_neighbours_count_as_one() -> None:
    first = client_address(_request("2001:db8:1:2::1"), "hosted")
    assert client_address(_request("2001:db8:1:2:ffff::9"), "hosted") == first
    assert client_address(_request("2001:db8:1:3::1"), "hosted") != first


def test_an_unreadable_address_still_counts_somewhere() -> None:
    assert client_address(_request("x" * 5000), "hosted") == "unknown"


def test_an_expired_token_is_401_from_a_limited_address_too(clock: FakeClock) -> None:
    """The app renews its session on a 401 only, so a 429 would lock out a real user who shares
    an address with an attacker."""
    frozen_now(clock)
    failures = AuthFailures(clock, limit=0)
    state = SimpleNamespace(auth_failures=failures, settings=SimpleNamespace(deployment="local"))
    # No pool: nothing may be written.
    request = Request(
        {
            "type": "http",
            "headers": [],
            "client": (A, 1),
            "app": SimpleNamespace(state=state),
        }
    )
    assert refused(request, TokenRejectedError("expired")).status == 401
    assert refused(request, TokenRejectedError("malformed")).status == 429


@pytest.mark.db
def test_the_21st_refused_token_is_429_and_writes_no_event(
    stack: Stack, api_app: FastAPI, api_client: TestClient, clock: FakeClock, make_user: MakeUser
) -> None:
    user = make_user()
    frozen_now(clock)
    request_ids = [f"refused-{uuid.uuid4()}" for _ in range(21)]

    def ask(request_id: str, headers: dict[str, str]) -> Any:
        return api_client.get("/v1/me/export", headers={**headers, "X-Request-ID": request_id})

    bad = {**auth_headers(user), "Authorization": "Bearer nonsense"}
    answers = [ask(request_id, bad) for request_id in request_ids]

    for answer in answers[:20]:
        assert_error(answer, 401, "unauthorized")
    assert_error(answers[20], 429, "rate_limited")
    assert answers[20].headers["Retry-After"] == "60"
    sent = [answer.headers["X-Request-ID"] for answer in answers]
    [(events,)] = admin_rows(
        stack,
        "select count(*) from public.security_events"
        " where event = 'auth_failed' and request_id = any(%s)",
        (sent,),
    )
    assert events == 20

    # The same address with a valid token: no consent yet, so 403, never 401 or 429.
    assert_error(ask("valid", auth_headers(user)), 403, "consent_required")
    clock.advance(timedelta(minutes=1))
    assert_error(ask("later", bad), 401, "unauthorized")
