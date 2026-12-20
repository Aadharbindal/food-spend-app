"""Supabase Auth's admin HTTP API, with the service-role key: the account's email and the
account's deletion.

The export names the account by the email Auth holds now (M2c-1 spec 7.2), not the one in a
token that may predate a change. ``DELETE /v1/me`` deletes the Auth user last (spec 7.3 step 5);
the ``on delete cascade`` foreign keys then remove every row of every user table.

Nothing here puts the key, the URL, a user id, an email or a response body into an exception, a
log line or a repr: ``AuthAdminError`` carries only the operation and the HTTP status.
"""

from __future__ import annotations

import uuid
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http import HTTPStatus

import httpx
from pydantic import SecretStr

from app.config import SERVICE_HTTP_TIMEOUT, Settings, body_string, service_role_headers

__all__ = ["AuthAdminClient", "AuthAdminError", "AuthUser", "open_auth_admin"]

_GET_USER = "get user"
_DELETE_USER = "delete user"


class AuthAdminError(Exception):
    """An Auth admin call failed. The message names the operation and the HTTP status (None when
    no response arrived); never the key, URL, user id or body."""

    def __init__(self, operation: str, status_code: int | None) -> None:
        self.operation = operation
        self.status_code = status_code
        if status_code is None:
            message = f"auth admin {operation} failed: no response"
        else:
            message = f"auth admin {operation} failed with HTTP {status_code}"
        super().__init__(message)


@dataclass(frozen=True)
class AuthUser:
    """A user Auth has, as far as this app reads one: their email (None for a user without
    one). The email is kept out of the repr, so a logged object never shows it."""

    email: str | None = field(repr=False)


class AuthAdminClient:
    """Reads and deletes users through the Auth admin API.

    ``http`` is shared and owned by the caller (the app lifespan, or a test); each request
    carries the service-role key in its own headers, so the client holds no secret.
    """

    def __init__(self, base_url: str, service_role_key: SecretStr, http: httpx.Client) -> None:
        self._users_url = f"{base_url.rstrip('/')}/auth/v1/admin/users"
        self._key = service_role_key
        self._http = http

    def __repr__(self) -> str:  # never the key or the URL
        return "AuthAdminClient()"

    def find_user(self, user_id: uuid.UUID) -> AuthUser | None:
        """The user, or None when Auth has no such user (404). Any other failure raises
        ``AuthAdminError``."""
        response = self._send(_GET_USER, "GET", user_id)
        if response is None:
            return None
        return AuthUser(body_string(response, "email") or None)

    def user_email(self, user_id: uuid.UUID) -> str | None:
        """The user's email in Auth, or None when Auth has no such user (404) or the user has no
        email. Any other failure raises ``AuthAdminError``."""
        # A user record without an email (none of ours: sign-in is by email) counts as no
        # user with one; the export then refuses, as for a missing user.
        user = self.find_user(user_id)
        return None if user is None else user.email

    def delete_user(self, user_id: uuid.UUID) -> None:
        """Deletes the user. Idempotent: a user Auth no longer has (404) counts as deleted, so a
        retried account deletion finishes. Any other failure raises ``AuthAdminError``."""
        self._send(_DELETE_USER, "DELETE", user_id)

    def _send(self, operation: str, method: str, user_id: uuid.UUID) -> httpx.Response | None:
        """The successful response to ``method`` on the user, or None when Auth has no such user
        (404). Any other failure raises ``AuthAdminError`` naming only ``operation`` and the
        status."""
        try:
            response = self._http.request(
                method, f"{self._users_url}/{user_id}", headers=service_role_headers(self._key)
            )
        except httpx.HTTPError:
            # The transport error's text may name the URL; it is dropped, not chained.
            raise AuthAdminError(operation, None) from None
        if response.status_code == HTTPStatus.NOT_FOUND:
            return None
        if not response.is_success:
            raise AuthAdminError(operation, response.status_code)
        return response


@contextmanager
def open_auth_admin(settings: Settings) -> Generator[AuthAdminClient]:
    """An ``AuthAdminClient`` for ``settings`` on an HTTP client of its own, closed with the
    block. The app lifespan opens one per app, like the invoice store."""
    with httpx.Client(timeout=SERVICE_HTTP_TIMEOUT) as http:
        yield AuthAdminClient(str(settings.supabase_url), settings.supabase_service_role_key, http)
