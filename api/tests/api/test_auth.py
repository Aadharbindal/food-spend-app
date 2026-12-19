"""JWT verification against the local Supabase stack's JWKS (real tokens from local Auth)."""

from __future__ import annotations

import base64
import json
import uuid
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from tests.db_harness import MakeUser, Stack, TestUser
from tests.fake_clock import FakeClock

from app.api.app import create_app
from app.api.auth import (
    JWKS_CACHE_TTL,
    JWKS_REFRESH_INTERVAL,
    JwksUnavailableError,
    JwksVerifier,
    TokenRejectedError,
    current_caller,
)
from app.config import Settings
from app.db.pool import Pool
from app.identity import Caller

pytestmark = pytest.mark.db

PROBE_PATH = "/probe/caller"


# --- token helpers -------------------------------------------------------------------------


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64_json(value: dict[str, Any]) -> str:
    return _b64(json.dumps(value).encode())


def _segment(token: str, index: int) -> dict[str, Any]:
    raw = token.split(".")[index]
    return json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))


def _header(token: str) -> dict[str, Any]:
    return _segment(token, 0)


def _claims(token: str) -> dict[str, Any]:
    return _segment(token, 1)


def _foreign_key_token(claims: dict[str, Any], kid: str) -> str:
    """Correct claims signed ES256 by a key the stack's JWKS does not hold."""
    key = ec.generate_private_key(ec.SECP256R1())
    return jwt.encode(claims, key, algorithm="ES256", headers={"kid": kid})


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# --- app with a probe route ----------------------------------------------------------------


@dataclass
class Probe:
    app: FastAPI
    client: TestClient
    callers: list[Caller] = field(default_factory=lambda: [])

    def get(self, headers: dict[str, str], request_id: str | None = None) -> Any:
        request_id = request_id or str(uuid.uuid4())
        return self.client.get(PROBE_PATH, headers={**headers, "X-Request-ID": request_id})

    @property
    def verifier(self) -> JwksVerifier:
        verifier: JwksVerifier = self.app.state.jwks_verifier
        return verifier


MakeProbe = Callable[[Settings, FakeClock], Probe]


@pytest.fixture
def make_probe() -> Iterator[MakeProbe]:
    """`make_probe(settings, clock)`: the real app plus one route that needs a caller and
    records it. The client runs the app's lifespan (its pool) until the test ends."""
    with ExitStack() as clients:

        def make(settings: Settings, clock: FakeClock) -> Probe:
            app = create_app(settings, clock=clock)
            probe = Probe(app=app, client=clients.enter_context(TestClient(app)))

            @app.get(PROBE_PATH)
            def caller_probe(
                caller: Annotated[Caller, Depends(current_caller)],
            ) -> dict[str, str]:
                probe.callers.append(caller)
                return {"user_id": str(caller.user_id)}

            return probe

        yield make


def _auth_failed_events(stack: Stack, request_id: str) -> int:
    with psycopg.connect(stack.postgres_url) as conn:
        row = conn.execute(
            "select count(*) from public.security_events"
            " where event = 'auth_failed' and request_id = %s and subject_hash is null",
            (request_id,),
        ).fetchone()
    assert row is not None
    return int(row[0])


def _pool_checkouts(probe: Probe) -> int:
    """How many connections the app's pool has handed out so far."""
    pool: Pool = probe.app.state.pool
    return pool.get_stats().get("requests_num", 0)


def _assert_rejected(
    probe: Probe, stack: Stack, headers: dict[str, str], *, checkouts: int = 1
) -> None:
    """401 with one auth_failed event. The token is judged before any database work, so a bad
    token costs one pool checkout (the event); a verified but tombstoned caller costs two."""
    request_id = str(uuid.uuid4())
    checkouts_before = _pool_checkouts(probe)
    response = probe.get(headers, request_id)
    assert _pool_checkouts(probe) - checkouts_before == checkouts
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
    assert response.json()["error"]["request_id"] == request_id
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert _auth_failed_events(stack, request_id) == 1
    assert probe.callers == []


# --- tests ---------------------------------------------------------------------------------


def test_valid_token_yields_caller(
    stack: Stack,
    stack_settings: Settings,
    clock: FakeClock,
    make_user: MakeUser,
    make_probe: MakeProbe,
) -> None:
    user = make_user()
    probe = make_probe(stack_settings, clock)
    request_id = str(uuid.uuid4())

    response = probe.get(_bearer(user.token), request_id)

    assert response.status_code == 200
    assert response.json() == {"user_id": str(user.id)}
    [caller] = probe.callers
    claims = _claims(user.token)
    assert caller.user_id == user.id
    assert caller.email == user.email
    assert caller.issued_at == datetime.fromtimestamp(claims["iat"], UTC)
    assert dict(caller.claims) == claims
    assert _auth_failed_events(stack, request_id) == 0


@dataclass(frozen=True)
class Context:
    stack: Stack
    user: TestUser
    probe: Probe
    clock: FakeClock
    make_user: MakeUser


def _expired_by_one_second(ctx: Context) -> dict[str, str]:
    exp = datetime.fromtimestamp(_claims(ctx.user.token)["exp"], UTC)
    ctx.clock.freeze(exp + timedelta(seconds=1))
    return _bearer(ctx.user.token)


def _hs256_with_legacy_secret(ctx: Context) -> dict[str, str]:
    # Same claims and kid as a real token: only the algorithm and key differ.
    token = jwt.encode(
        _claims(ctx.user.token),
        ctx.stack.legacy_jwt_secret,
        algorithm="HS256",
        headers={"kid": _header(ctx.user.token)["kid"]},
    )
    return _bearer(token)


def _alg_none(ctx: Context) -> dict[str, str]:
    header = {"alg": "none", "typ": "JWT", "kid": _header(ctx.user.token)["kid"]}
    return _bearer(f"{_b64_json(header)}.{_b64_json(_claims(ctx.user.token))}.")


def _unknown_kid_after_refresh(ctx: Context) -> dict[str, str]:
    # Warm the JWKS cache with a valid request, then wait out the refresh limit, so the unknown
    # kid makes the verifier refetch the JWKS (which still does not hold it).
    assert ctx.probe.get(_bearer(ctx.user.token)).status_code == 200
    ctx.probe.callers.clear()
    ctx.clock.advance(JWKS_REFRESH_INTERVAL + timedelta(seconds=1))
    return _bearer(_foreign_key_token(_claims(ctx.user.token), kid=f"unknown-{uuid.uuid4()}"))


def _tampered_payload(ctx: Context) -> dict[str, str]:
    header, _, signature = ctx.user.token.split(".")
    claims = {**_claims(ctx.user.token), "sub": str(uuid.uuid4())}
    return _bearer(f"{header}.{_b64_json(claims)}.{signature}")


@dataclass(frozen=True)
class RejectionCase:
    headers: Callable[[Context], dict[str, str]]
    settings_update: dict[str, Any] = field(default_factory=lambda: {})
    user_overrides: dict[str, str] = field(default_factory=lambda: {})


REJECTIONS: dict[str, RejectionCase] = {
    "no header": RejectionCase(lambda ctx: {}),
    "basic scheme": RejectionCase(lambda ctx: {"Authorization": "Basic x"}),
    "bearer without a jwt": RejectionCase(lambda ctx: _bearer("not-a-jwt")),
    "expired by 1 s": RejectionCase(_expired_by_one_second),
    "wrong aud": RejectionCase(
        lambda ctx: _bearer(ctx.user.token), user_overrides={"aud": "other"}
    ),
    "wrong role": RejectionCase(
        lambda ctx: _bearer(ctx.user.token), user_overrides={"role": "anon"}
    ),
    "wrong iss": RejectionCase(
        lambda ctx: _bearer(ctx.user.token),
        settings_update={"jwt_issuer": "https://issuer.invalid/auth/v1"},
    ),
    "hs256 legacy secret": RejectionCase(_hs256_with_legacy_secret),
    "alg none": RejectionCase(_alg_none),
    "unknown kid": RejectionCase(_unknown_kid_after_refresh),
    "tampered payload": RejectionCase(_tampered_payload),
}


@pytest.mark.parametrize("case", REJECTIONS.values(), ids=REJECTIONS.keys())
def test_token_rejections(
    case: RejectionCase,
    stack: Stack,
    stack_settings: Settings,
    clock: FakeClock,
    make_user: MakeUser,
    make_probe: MakeProbe,
) -> None:
    user = make_user(**case.user_overrides)
    probe = make_probe(stack_settings.model_copy(update=case.settings_update), clock)
    ctx = Context(stack=stack, user=user, probe=probe, clock=clock, make_user=make_user)

    headers = case.headers(ctx)

    _assert_rejected(probe, stack, headers)


def test_unknown_kid_refetches_the_jwks(
    stack: Stack,
    stack_settings: Settings,
    clock: FakeClock,
    make_user: MakeUser,
    make_probe: MakeProbe,
) -> None:
    user = make_user()
    probe = make_probe(stack_settings, clock)
    ctx = Context(stack=stack, user=user, probe=probe, clock=clock, make_user=make_user)

    headers = _unknown_kid_after_refresh(ctx)
    _assert_rejected(probe, stack, headers)

    assert probe.verifier.fetch_count == 2  # the warm-up fetch and the refresh


def test_tombstoned_user_is_rejected(
    stack: Stack,
    stack_settings: Settings,
    clock: FakeClock,
    make_user: MakeUser,
    make_probe: MakeProbe,
) -> None:
    user = make_user()
    with psycopg.connect(stack.postgres_url) as conn:
        conn.execute(
            "insert into public.profiles (id, tombstoned_at) values (%s, now())", (user.id,)
        )
    probe = make_probe(stack_settings, clock)

    _assert_rejected(probe, stack, _bearer(user.token), checkouts=2)


def test_profile_without_tombstone_is_accepted(
    stack: Stack,
    stack_settings: Settings,
    clock: FakeClock,
    make_user: MakeUser,
    make_probe: MakeProbe,
) -> None:
    user = make_user()
    with psycopg.connect(stack.postgres_url) as conn:
        conn.execute("insert into public.profiles (id) values (%s)", (user.id,))
    probe = make_probe(stack_settings, clock)

    assert probe.get(_bearer(user.token)).status_code == 200


def test_jwks_refresh_is_rate_limited(stack: Stack, clock: FakeClock, make_user: MakeUser) -> None:
    claims = _claims(make_user().token)
    verifier = JwksVerifier(stack.jwks_url, stack.jwt_issuer, clock=clock)

    with pytest.raises(TokenRejectedError):
        verifier.verify(_foreign_key_token(claims, kid="unknown-a"))
    clock.advance(timedelta(seconds=30))
    with pytest.raises(TokenRejectedError):
        verifier.verify(_foreign_key_token(claims, kid="unknown-b"))
    assert verifier.fetch_count == 1  # two unknown kids within 60 s: one fetch

    clock.advance(JWKS_REFRESH_INTERVAL - timedelta(seconds=30))
    with pytest.raises(TokenRejectedError):
        verifier.verify(_foreign_key_token(claims, kid="unknown-c"))
    assert verifier.fetch_count == 2  # 60 s after the last fetch, a refresh is allowed again


def test_jwks_cache_expires(stack: Stack, clock: FakeClock, make_user: MakeUser) -> None:
    token = make_user().token
    verifier = JwksVerifier(stack.jwks_url, stack.jwt_issuer, clock=clock)

    verifier.verify(token)
    clock.advance(JWKS_CACHE_TTL - timedelta(seconds=1))
    verifier.verify(token)
    assert verifier.fetch_count == 1
    clock.advance(timedelta(seconds=1))
    verifier.verify(token)
    assert verifier.fetch_count == 2


@pytest.mark.parametrize("path", ["/auth/v1/health", "/auth/v1/no-such-path"])
def test_endpoint_without_keys_is_a_server_error(
    stack: Stack, clock: FakeClock, make_user: MakeUser, path: str
) -> None:
    verifier = JwksVerifier(f"{stack.api_url}{path}", stack.jwt_issuer, clock=clock)
    with pytest.raises(JwksUnavailableError):
        verifier.verify(make_user().token)


def test_jwks_outage_is_a_500_not_a_401(
    stack: Stack,
    stack_settings: Settings,
    clock: FakeClock,
    make_user: MakeUser,
    make_probe: MakeProbe,
) -> None:
    user = make_user()
    probe = make_probe(stack_settings, clock)
    probe.app.state.jwks_verifier = JwksVerifier("http://127.0.0.1:1/jwks", "iss", clock)
    request_id = str(uuid.uuid4())
    checkouts_before = _pool_checkouts(probe)

    response = probe.get(_bearer(user.token), request_id)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert _auth_failed_events(stack, request_id) == 0
    # The token could not be judged, so the database was never touched.
    assert _pool_checkouts(probe) == checkouts_before
