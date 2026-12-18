"""The account's email from Supabase Auth, through its admin HTTP API with the service-role key.

The export names the account by the email Auth holds now (M2c-1 spec 7.2), not the one in a
token that may predate a change. Nothing here puts the key, the URL, a user id, an email or a
response body into an exception, a log line or a repr: ``AuthAdminError`` carries only the
operation and the HTTP status.
"""

from __future__ import annotations

import uuid
from collections.abc import Generator
from contextlib import contextmanager
from http import HTTPStatus

import httpx
from pydantic import SecretStr

from app.config import SERVICE_HTTP_TIMEOUT, Settings, body_string, service_role_headers

__all__ = ["AuthAdminClient", "AuthAdminError", "open_auth_admin"]

_GET_USER = "get user"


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


class AuthAdminClient:
    """Reads users from the Auth admin API.

    ``http`` is shared and owned by the caller (the app lifespan, or a test); each request
    carries the service-role key in its own headers, so the client holds no secret.
    """

    def __init__(self, base_url: str, service_role_key: SecretStr, http: httpx.Client) -> None:
        self._users_url = f"{base_url.rstrip('/')}/auth/v1/admin/users"
        self._key = service_role_key
        self._http = http

    def __repr__(self) -> str:  # never the key or the URL
        return "AuthAdminClient()"

    def user_email(self, user_id: uuid.UUID) -> str | None:
        """The user's email in Auth, or None when Auth has no such user (404) or the user has no
        email. Any other failure raises ``AuthAdminError``."""
        try:
            response = self._http.get(
                f"{self._users_url}/{user_id}", headers=service_role_headers(self._key)
            )
        except httpx.HTTPError:
            # The transport error's text may name the URL; it is dropped, not chained.
            raise AuthAdminError(_GET_USER, None) from None
        if response.status_code == HTTPStatus.NOT_FOUND:
            return None
        if not response.is_success:
            raise AuthAdminError(_GET_USER, response.status_code)
        # A user record without an email (none of ours: sign-in is by email) counts as no
        # user with one; the export then refuses, as for a missing user.
        return body_string(response, "email") or None


@contextmanager
def open_auth_admin(settings: Settings) -> Generator[AuthAdminClient]:
    """An ``AuthAdminClient`` for ``settings`` on an HTTP client of its own, closed with the
    block. The app lifespan opens one per app, like the invoice store."""
    with httpx.Client(timeout=SERVICE_HTTP_TIMEOUT) as http:
        yield AuthAdminClient(str(settings.supabase_url), settings.supabase_service_role_key, http)
