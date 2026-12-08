"""Claim checks and JWKS failures that need no signed token (no stack required)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from tests.fake_clock import FakeClock

from app.api.auth import (
    JwksUnavailableError,
    JwksVerifier,
    TokenRejectedError,
    caller_from_claims,
    check_time_claims,
    jwks_url_for,
)

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
TS = NOW.timestamp()
GOOD = {"sub": str(uuid.uuid4()), "email": "a@example.com", "iat": TS - 10, "exp": TS + 10}


def test_good_claims_make_a_caller() -> None:
    check_time_claims(GOOD, NOW)
    caller = caller_from_claims(GOOD)
    assert caller.user_id == uuid.UUID(str(GOOD["sub"]))
    assert caller.issued_at == NOW - timedelta(seconds=10)


@pytest.mark.parametrize(
    ("update", "reason"),
    [
        ({"exp": TS}, "expired"),  # zero leeway: exp == now is expired
        ({"exp": "soon"}, "bad_exp"),
        ({"exp": True}, "bad_exp"),
        ({"iat": None}, "bad_iat"),
        ({"nbf": TS + 1}, "not_yet_valid"),
        ({"nbf": "x"}, "bad_nbf"),
    ],
)
def test_bad_time_claims_are_rejected(update: dict[str, object], reason: str) -> None:
    with pytest.raises(TokenRejectedError) as raised:
        check_time_claims({**GOOD, **update}, NOW)
    assert raised.value.reason == reason


def test_past_nbf_is_accepted() -> None:
    check_time_claims({**GOOD, "nbf": TS - 1}, NOW)


@pytest.mark.parametrize(
    ("update", "reason"),
    [
        ({"sub": 5}, "bad_sub"),
        ({"sub": "not-a-uuid"}, "bad_sub"),
        ({"email": None}, "bad_email"),
        ({"email": ""}, "bad_email"),
    ],
)
def test_bad_identity_claims_are_rejected(update: dict[str, object], reason: str) -> None:
    with pytest.raises(TokenRejectedError) as raised:
        caller_from_claims({**GOOD, **update})
    assert raised.value.reason == reason


def test_jwks_url_is_under_the_project_url() -> None:
    assert jwks_url_for("http://h:1/") == "http://h:1/auth/v1/.well-known/jwks.json"


@pytest.mark.parametrize(
    ("token", "reason"),
    [
        ("not-a-jwt", "malformed"),
        # header {"alg":"ES256"} with no kid
        ("eyJhbGciOiJFUzI1NiJ9.e30.", "no_kid"),
    ],
)
def test_unparseable_tokens_are_rejected_before_any_fetch(token: str, reason: str) -> None:
    verifier = JwksVerifier("http://127.0.0.1:1/jwks", "iss", clock=FakeClock())
    with pytest.raises(TokenRejectedError) as raised:
        verifier.verify(token)
    assert raised.value.reason == reason
    assert verifier.fetch_count == 0


def test_unreachable_jwks_is_a_server_error() -> None:
    verifier = JwksVerifier("http://127.0.0.1:1/jwks", "iss", clock=FakeClock())
    # header {"alg":"ES256","kid":"k"}
    with pytest.raises(JwksUnavailableError):
        verifier.verify("eyJhbGciOiJFUzI1NiIsImtpZCI6ImsifQ.e30.")
    assert verifier.fetch_count == 1
