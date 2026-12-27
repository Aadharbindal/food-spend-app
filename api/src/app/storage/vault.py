"""Signing in to the vault: the second Supabase project, which holds what a restore of the main
one must not rewind (the deletion ledger) or lose (the encrypted backups).

No program gets the vault's secret key, which skips every rule. Each signs in as a user of its
own, and that project's storage policies (``supabase/hosted/vault.sql``) say what the user may do:
the API, for one, can add a ledger entry and nothing else.
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta
from typing import Final

import httpx
from pydantic import BaseModel, Field, TypeAdapter

from app.config import VaultSettings
from app.config.clock import Clock
from app.storage.bucket import StorageError, parsed_body

__all__ = ["VaultSession"]

_SIGN_IN: Final = "sign-in"
# A token this close to its end could end on the way to Storage.
_MARGIN: Final = timedelta(minutes=1)


# The fields of Auth's answer that are read (the wire names; other fields ignored).
class _Token(BaseModel):
    access_token: str = Field(min_length=1)
    expires_in: int


_TOKEN = TypeAdapter(_Token)


class VaultSession:
    """The ``Credential`` of one vault user. It signs in at the first request, keeps the token in
    memory and signs in again before it ends. Safe to share between request threads.

    ``http`` is shared and owned by the caller."""

    def __init__(self, settings: VaultSettings, http: httpx.Client, clock: Clock) -> None:
        self._settings = settings
        self._http = http
        self._clock = clock
        self._lock = threading.Lock()
        self._token = ""
        self._use_until: datetime | None = None

    def __repr__(self) -> str:  # never the user, a key or the URL
        return "VaultSession()"

    def headers(self) -> dict[str, str]:
        """The headers of one request as this user. A failed sign-in raises ``StorageError``."""
        with self._lock:
            now = self._clock()
            if self._use_until is None or now >= self._use_until:
                token = self._sign_in()
                self._token = token.access_token
                self._use_until = now + timedelta(seconds=token.expires_in) - _MARGIN
            return {**self._api_key(), "Authorization": f"Bearer {self._token}"}

    def _api_key(self) -> dict[str, str]:
        return {"apikey": self._settings.publishable_key.get_secret_value()}

    def _sign_in(self) -> _Token:
        settings = self._settings
        try:
            response = self._http.post(
                f"{str(settings.url).rstrip('/')}/auth/v1/token",
                params={"grant_type": "password"},
                json={"email": settings.email, "password": settings.password.get_secret_value()},
                headers=self._api_key(),
            )
        except httpx.HTTPError:
            # The transport error's text may name the URL; it is dropped, not chained.
            raise StorageError(_SIGN_IN, None) from None
        if not response.is_success:  # the body may quote the email
            raise StorageError(_SIGN_IN, response.status_code)
        return parsed_body(_TOKEN, response, _SIGN_IN)
