"""Supabase JWT verification: who is calling.

- Tokens are verified only against the JWKS that Supabase Auth publishes, with the algorithm of
  the matching key. Symmetric algorithms (HS256) and ``none`` are never accepted.
- ``aud`` and ``role`` must be ``authenticated``, ``iss`` must be the configured issuer, ``exp``
  is checked against our clock with zero leeway, ``sub`` must be a UUID and ``email`` is required.
- The JWKS is cached in memory. A token with an unknown ``kid`` refetches it at most once per
  ``JWKS_REFRESH_INTERVAL``, and the cache is refetched once it is ``JWKS_CACHE_TTL`` old, so a
  key Supabase removes stops verifying. Both limits follow the injected clock.

PyJWT's ``PyJWKClient`` is not used: its cooldown and cache lifetime run on ``time.monotonic``
(so a frozen clock cannot drive them) and its default timeout is 30 s.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Annotated, Any, cast

import httpx
import jwt
import psycopg
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.clock import Clock
from app.api.errors import ApiError, ApiErrorCode
from app.api.logging import request_id_var
from app.api.settings import Settings, settings_of
from app.db.security_events import record_security_event

__all__ = [
    "ALLOWED_ALGORITHMS",
    "IAT_FUTURE_SKEW",
    "JWKS_CACHE_TTL",
    "JWKS_REFRESH_INTERVAL",
    "Caller",
    "JwksUnavailableError",
    "JwksVerifier",
    "TokenRejectedError",
    "caller_from_claims",
    "check_time_claims",
    "current_caller",
    "jwks_url_for",
]

logger = logging.getLogger(__name__)

AUTHENTICATED = "authenticated"  # both the audience and the role of a signed-in user
# Asymmetric algorithms only: a JWKS key of any other kind (e.g. "oct"/HS256) is ignored.
ALLOWED_ALGORITHMS = frozenset(
    {"ES256", "ES384", "ES512", "RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "EdDSA"}
)
JWKS_REFRESH_INTERVAL = timedelta(seconds=60)
JWKS_CACHE_TTL = timedelta(minutes=10)
# Tolerated clock skew for a token issued "in the future" (iat ahead of our clock).
IAT_FUTURE_SKEW = timedelta(seconds=60)
JWKS_TIMEOUT_SECONDS = 5.0
DB_CONNECT_TIMEOUT_SECONDS = 5
AUTH_FAILED_EVENT = "auth_failed"
UNAUTHORIZED = 401


class TokenRejectedError(Exception):
    """The token is not acceptable. ``reason`` is a fixed label for logs, never returned."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class JwksUnavailableError(Exception):
    """The JWKS could not be fetched or held no usable key: a server problem, not the caller's."""


@dataclass(frozen=True)
class Caller:
    user_id: uuid.UUID
    # Kept out of repr so a Caller in a traceback or test failure never prints personal data.
    email: str = field(repr=False)
    claims: Mapping[str, object] = field(repr=False)
    issued_at: datetime


def jwks_url_for(supabase_url: str) -> str:
    """Supabase Auth serves its public keys here (from the project URL, not the issuer, so a
    custom issuer setting does not move it)."""
    return f"{supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"


def _numeric_date(claims: Mapping[str, object], name: str) -> float:
    value = claims.get(name)
    # bool is an int subclass; a JSON true is not a date.
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TokenRejectedError(f"bad_{name}")
    return float(value)


def check_time_claims(claims: Mapping[str, object], now: datetime) -> None:
    """``exp`` is required and must be in the future (zero leeway); ``iat`` is required and at
    most ``IAT_FUTURE_SKEW`` ahead of ``now`` (it dates the sign-in for recent-sign-in checks);
    ``nbf``, when present, must not be in the future."""
    timestamp = now.timestamp()
    if timestamp >= _numeric_date(claims, "exp"):
        raise TokenRejectedError("expired")
    if _numeric_date(claims, "iat") > timestamp + IAT_FUTURE_SKEW.total_seconds():
        raise TokenRejectedError("iat_in_future")
    if "nbf" in claims and timestamp < _numeric_date(claims, "nbf"):
        raise TokenRejectedError("not_yet_valid")


def caller_from_claims(claims: Mapping[str, object]) -> Caller:
    """The caller named by verified claims: ``sub`` must be a UUID and ``email`` a non-empty
    string."""
    subject, email = claims.get("sub"), claims.get("email")
    if not isinstance(subject, str):
        raise TokenRejectedError("bad_sub")
    try:
        user_id = uuid.UUID(subject)
    except ValueError:
        raise TokenRejectedError("bad_sub") from None
    if not isinstance(email, str) or not email:
        raise TokenRejectedError("bad_email")
    issued_at = datetime.fromtimestamp(_numeric_date(claims, "iat"), UTC)
    return Caller(user_id=user_id, email=email, claims=claims, issued_at=issued_at)


class JwksVerifier:
    """Verifies Supabase access tokens against a cached JWKS. Thread-safe."""

    def __init__(self, jwks_url: str, issuer: str, clock: Clock) -> None:
        self._jwks_url = jwks_url
        self._issuer = issuer
        self._clock = clock
        self._lock = threading.Lock()
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at: datetime | None = None
        self._last_fetch_failed = False
        self._fetch_count = 0

    @property
    def fetch_count(self) -> int:
        """How many times the JWKS was requested (tests check the refresh limit with it)."""
        return self._fetch_count

    def verify(self, token: str) -> Mapping[str, object]:
        """The token's claims, read-only. Raises ``TokenRejectedError`` for any bad token and
        ``JwksUnavailableError`` when the keys cannot be fetched."""
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise TokenRejectedError("malformed") from None
        kid = header.get("kid")
        if not isinstance(kid, str):
            raise TokenRejectedError("no_kid")
        key = self._key_for(kid)
        # The key decides the algorithm; a token naming another one (HS256, none) is refused.
        if header.get("alg") != key.algorithm_name:
            raise TokenRejectedError("algorithm_mismatch")
        try:
            claims = jwt.decode(
                token,
                key=key,
                algorithms=[key.algorithm_name],
                audience=AUTHENTICATED,
                issuer=self._issuer,
                # Time claims are checked below against our clock: PyJWT reads the system time.
                options={
                    "require": ["exp", "iat", "sub", "iss", "aud"],
                    # aud must be exactly the string, not a list that contains it.
                    "strict_aud": True,
                    "verify_exp": False,
                    "verify_iat": False,
                    "verify_nbf": False,
                },
            )
        except jwt.PyJWTError as error:
            raise TokenRejectedError(type(error).__name__) from None
        check_time_claims(claims, self._clock())
        if claims.get("role") != AUTHENTICATED:
            raise TokenRejectedError("bad_role")
        return MappingProxyType(claims)

    def _key_for(self, kid: str) -> jwt.PyJWK:
        # The fetch runs under the lock: requests wait for an in-flight fetch (at most the 5 s
        # timeout, at most once per refresh interval or TTL) rather than all fetching at once.
        # If that wait matters, fetch outside the lock behind a single-flight flag.
        with self._lock:
            now = self._clock()
            if self._needs_fetch(kid, now):
                self._fetch(now)
            key = self._keys.get(kid)
            last_fetch_failed = self._last_fetch_failed
        if key is None:
            # After a failed fetch an uncached kid may be valid: that is our outage (500), not
            # the caller's bad token (401 and an auth_failed event), until a fetch succeeds.
            if last_fetch_failed:
                raise JwksUnavailableError("last JWKS fetch failed")
            raise TokenRejectedError("unknown_kid")
        return key

    def _needs_fetch(self, kid: str, now: datetime) -> bool:
        """Fetch when nothing is cached, the cache is older than the TTL, or the kid is unknown
        and the last fetch was at least the refresh interval ago."""
        if self._fetched_at is None:
            return True
        age = now - self._fetched_at
        return age >= JWKS_CACHE_TTL or (kid not in self._keys and age >= JWKS_REFRESH_INTERVAL)

    def _fetch(self, now: datetime) -> None:
        """Replaces the cached keys. The attempt counts towards the refresh limit even when it
        fails, so an outage is not hammered by every request."""
        self._fetched_at = now
        self._fetch_count += 1
        self._last_fetch_failed = True  # until the new keys are in place
        try:
            response = httpx.get(self._jwks_url, timeout=JWKS_TIMEOUT_SECONDS)
            response.raise_for_status()
            jwk_set = jwt.PyJWKSet.from_dict(cast(dict[str, Any], response.json()))
        except (httpx.HTTPError, ValueError, AttributeError, jwt.PyJWTError) as error:
            # ValueError covers invalid JSON; AttributeError a JSON value that is not an object.
            raise JwksUnavailableError(type(error).__name__) from None
        keys = {
            key.key_id: key
            for key in jwk_set.keys
            if key.key_id
            and key.algorithm_name in ALLOWED_ALGORITHMS
            and key.public_key_use in ("sig", None)
        }
        if not keys:
            raise JwksUnavailableError("no usable signing key")
        self._keys = keys
        self._last_fetch_failed = False


_bearer = HTTPBearer(
    auto_error=False,
    scheme_name="SupabaseAccessToken",
    description="A Supabase Auth access token.",
)


def _is_tombstoned(conn: psycopg.Connection[Any], user_id: uuid.UUID) -> bool:
    """True if the user's profile is tombstoned. No profile yet is fine: consent creates it."""
    row = conn.execute(
        "select tombstoned_at is not null from public.profiles where id = %s", (user_id,)
    ).fetchone()
    return row is not None and bool(row[0])


def _caller(verifier: JwksVerifier, credentials: HTTPAuthorizationCredentials | None) -> Caller:
    if credentials is None:  # no header, or a scheme other than Bearer
        raise TokenRejectedError("no_bearer_token")
    return caller_from_claims(verifier.verify(credentials.credentials))


def _connect(settings: Settings) -> psycopg.Connection[Any]:
    # A short-lived connection until the app has a pool (M2b Task 3 replaces this).
    return psycopg.connect(
        settings.database_url.get_secret_value(),
        autocommit=True,
        connect_timeout=DB_CONNECT_TIMEOUT_SECONDS,
    )


def current_caller(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Caller:
    """The verified, non-tombstoned caller. Otherwise 401 ``unauthorized``, and the failure is
    recorded as an ``auth_failed`` security event (no subject: the token is not trusted)."""
    verifier = cast(JwksVerifier, request.app.state.jwks_verifier)
    with _connect(settings_of(request)) as conn:
        try:
            caller = _caller(verifier, credentials)
            if _is_tombstoned(conn, caller.user_id):
                raise TokenRejectedError("tombstoned")
        except TokenRejectedError as rejection:
            logger.info("auth rejected", extra={"fields": {"reason": rejection.reason}})
            record_security_event(conn, AUTH_FAILED_EVENT, request_id_var.get())
            raise ApiError(
                ApiErrorCode.UNAUTHORIZED, UNAUTHORIZED, {"WWW-Authenticate": "Bearer"}
            ) from None
    return caller
