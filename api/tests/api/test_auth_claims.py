"""Claim checks and JWKS behaviour that need no local stack."""

from __future__ import annotations

import base64
import json
import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from tests.fake_clock import FakeClock

from app.api.auth import (
    IAT_FUTURE_SKEW,
    RECENT_SIGN_IN,
    JwksUnavailableError,
    JwksVerifier,
    TokenRejectedError,
    caller_from_claims,
    check_recent_sign_in,
    check_time_claims,
    jwks_url_for,
)
from app.api.errors import ApiError, ApiErrorCode

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
TS = NOW.timestamp()


def _unsigned(header: dict[str, str]) -> str:
    """A token with this header, empty claims and no signature (never verifiable)."""
    encoded = base64.urlsafe_b64encode(json.dumps(header).encode()).rstrip(b"=").decode()
    return f"{encoded}.e30."


KID_K_TOKEN = _unsigned({"alg": "ES256", "kid": "k"})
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
    with pytest.raises(JwksUnavailableError):
        verifier.verify(KID_K_TOKEN)
    assert verifier.fetch_count == 1


def test_failed_fetch_keeps_unknown_kids_a_server_error_for_the_refresh_window() -> None:
    clock = FakeClock()
    clock.freeze(NOW)
    verifier = JwksVerifier("http://127.0.0.1:1/jwks", "iss", clock=clock)

    with pytest.raises(JwksUnavailableError):
        verifier.verify(KID_K_TOKEN)
    clock.advance(timedelta(seconds=10))
    with pytest.raises(JwksUnavailableError):  # not TokenRejectedError("unknown_kid")
        verifier.verify(KID_K_TOKEN)
    assert verifier.fetch_count == 1


@pytest.mark.parametrize(
    ("iat_offset", "accepted"),
    [(IAT_FUTURE_SKEW.total_seconds(), True), (IAT_FUTURE_SKEW.total_seconds() + 1, False)],
)
def test_iat_far_in_the_future_is_rejected(iat_offset: float, accepted: bool) -> None:
    claims = {**GOOD, "iat": TS + iat_offset, "exp": TS + 3600}
    if accepted:
        check_time_claims(claims, NOW)
        return
    with pytest.raises(TokenRejectedError) as raised:
        check_time_claims(claims, NOW)
    assert raised.value.reason == "iat_in_future"


def test_caller_repr_hides_email_and_claims() -> None:
    caller = caller_from_claims(GOOD)
    assert "a@example.com" not in repr(caller)
    assert "claims" not in repr(caller)


# --- recent sign-in (DELETE /v1/me) ----------------------------------------------------------


def _signed_in(*seconds_ago: float) -> list[dict[str, object]]:
    """An ``amr`` claim with one password sign-in this many seconds before ``NOW`` per entry."""
    return [{"method": "password", "timestamp": TS - ago} for ago in seconds_ago]


def test_recent_sign_in_accepts_amr_within_5_minutes() -> None:
    """The newest entry decides: an old sign-in next to a fresh one is fine."""
    assert timedelta(minutes=5) == RECENT_SIGN_IN
    check_recent_sign_in({**GOOD, "amr": _signed_in(3600, 300)}, NOW)
    check_recent_sign_in({**GOOD, "amr": _signed_in(0)}, NOW)


@pytest.mark.parametrize(
    "claims",
    [
        {**GOOD, "amr": _signed_in(301)},
        # A refreshed token has a fresh iat but keeps the sign-in's amr timestamp.
        {**GOOD, "iat": TS, "amr": _signed_in(301)},
        GOOD,  # no amr
        {**GOOD, "amr": []},
        {**GOOD, "amr": "x"},
        {**GOOD, "amr": [{"method": "password", "timestamp": True}]},
        {**GOOD, "amr": [{"method": "password"}]},
        {**GOOD, "amr": [{"method": "password", "timestamp": "1"}]},
        {**GOOD, "amr": ["password"]},
        # Every entry must carry a timestamp, not only the newest.
        {**GOOD, "amr": [*_signed_in(0), {"method": "otp"}]},
        {**GOOD, "amr": _signed_in(-(IAT_FUTURE_SKEW.total_seconds() + 1))},
    ],
    ids=[
        "301 s old",
        "fresh iat, old amr",
        "no amr",
        "empty amr",
        "amr not a list",
        "boolean timestamp",
        "no timestamp",
        "string timestamp",
        "entry not an object",
        "one entry without timestamp",
        "61 s in the future",
    ],
)
def test_recent_sign_in_refusals(claims: dict[str, object]) -> None:
    with pytest.raises(ApiError) as raised:
        check_recent_sign_in(claims, NOW)
    assert raised.value.code is ApiErrorCode.REAUTH_REQUIRED
    assert raised.value.status == 403


def test_recent_sign_in_accepts_a_timestamp_up_to_the_skew_ahead() -> None:
    check_recent_sign_in({**GOOD, "amr": _signed_in(-IAT_FUTURE_SKEW.total_seconds())}, NOW)


# --- signature-level checks with a JWKS served from this test --------------------------------


@pytest.fixture
def local_jwks() -> Iterator[tuple[str, ec.EllipticCurvePrivateKey]]:
    """A JWKS holding one test key, served on 127.0.0.1 for the length of the test. Used only
    for claims the local Auth cannot be made to issue (e.g. a list `aud`)."""
    key = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(ECAlgorithm.to_jwk(key.public_key()))
    body = json.dumps({"keys": [{**jwk, "kid": "test", "alg": "ES256", "use": "sig"}]}).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:  # quiet
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/jwks", key
    finally:
        server.shutdown()
        server.server_close()


def test_list_aud_is_rejected(local_jwks: tuple[str, ec.EllipticCurvePrivateKey]) -> None:
    url, key = local_jwks
    clock = FakeClock()
    clock.freeze(NOW)
    verifier = JwksVerifier(url, "iss", clock=clock)
    claims = {**GOOD, "iss": "iss", "role": "authenticated"}

    good = jwt.encode({**claims, "aud": "authenticated"}, key, "ES256", headers={"kid": "test"})
    assert verifier.verify(good)["aud"] == "authenticated"
    listed = jwt.encode(
        {**claims, "aud": ["authenticated", "other"]}, key, "ES256", headers={"kid": "test"}
    )
    with pytest.raises(TokenRejectedError):
        verifier.verify(listed)
