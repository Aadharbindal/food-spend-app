"""One private Google Cloud Storage bucket, through its JSON API with the service account's own
token. The hosted deletion ledger lives here, outside the Supabase project, so a database restore
cannot rewind it.

Behaviour this module relies on, from Google's reference (read 27 Dec 2026):
- An upload with ``ifGenerationMatch=0`` succeeds only if no object has that name, else HTTP 412.
- A listing is a ``storage#objects`` page; ``nextPageToken`` is absent on the last one, and
  ``items`` may be absent.
- A missing object answers 404. Object names in a path are percent-encoded, slashes too.
- The metadata server answers ``{"access_token", "expires_in"}`` (seconds) and keeps a token until
  5 minutes before it expires.

As in ``bucket``, a ``StorageError`` names only the operation and the status, never an object, a
token or a body.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Final, Literal
from urllib.parse import quote

import httpx
from pydantic import BaseModel, TypeAdapter

from app.config.clock import Clock
from app.storage.bucket import StorageError, parsed_body

__all__ = ["GoogleBucket", "MetadataToken"]

_API: Final = "https://storage.googleapis.com"
_PAGE_SIZE: Final = 1000  # the most Google recommends
# Reachable only from inside Google Cloud; plain HTTP is the only way it is served.
_TOKEN_URL: Final = (
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"  # noqa: S105 - an address
)
_REFRESH_BEFORE: Final = timedelta(minutes=5)


class _Item(BaseModel):
    name: str


class _Page(BaseModel):
    # Required: an answer of another shape must fail the listing, never look like an empty bucket.
    kind: Literal["storage#objects"]
    items: list[_Item] = []
    nextPageToken: str | None = None  # noqa: N815 - Google's field name


class _Token(BaseModel):
    access_token: str
    expires_in: int


_PAGE = TypeAdapter(_Page)
_TOKEN = TypeAdapter(_Token)


def _request(
    http: httpx.Client,
    operation: str,
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    params: dict[str, str] | None = None,
    content: bytes | None = None,
    allowed: HTTPStatus | None = None,
) -> httpx.Response:
    """The successful response, or the one whose status is ``allowed``."""
    try:
        response = http.request(method, url, headers=headers, params=params, content=content)
    except httpx.HTTPError:
        # The transport error's text may name the URL; it is dropped, not chained.
        raise StorageError(operation, None) from None
    if response.is_success or response.status_code == allowed:
        return response
    raise StorageError(operation, response.status_code)


class MetadataToken:
    """The access token of the service account this runs as, from Google's metadata server. It is
    kept until 5 minutes before it expires. Safe to share between threads."""

    def __init__(self, http: httpx.Client, clock: Clock) -> None:
        self._http = http
        self._clock = clock
        self._lock = threading.Lock()
        self._token = ""
        self._refresh_at: datetime | None = None

    def __call__(self) -> str:
        with self._lock:
            now = self._clock()
            if self._refresh_at is None or now >= self._refresh_at:
                headers = {"Metadata-Flavor": "Google"}
                response = _request(self._http, "token", "GET", _TOKEN_URL, headers=headers)
                answer = parsed_body(_TOKEN, response, "token")
                self._token = answer.access_token
                self._refresh_at = now + timedelta(seconds=answer.expires_in) - _REFRESH_BEFORE
            return self._token


class GoogleBucket:
    """The objects of one bucket. ``http`` is owned by the caller; ``token`` answers the access
    token each request carries, so the client holds no secret."""

    def __init__(self, bucket: str, http: httpx.Client, token: Callable[[], str]) -> None:
        self._bucket = bucket
        self._objects = f"/storage/v1/b/{quote(bucket, safe='')}/o"
        self._http = http
        self._token = token

    def __repr__(self) -> str:  # never the token
        return f"{type(self).__name__}(bucket={self._bucket!r})"

    def put_new(self, name: str, body: bytes, content_type: str) -> bool:
        """Stores ``body`` at ``name`` unless an object is there already: False then, and that
        object stays as it is."""
        response = self._send(
            "put",
            "POST",
            f"/upload{self._objects}",
            params={"uploadType": "media", "name": name, "ifGenerationMatch": "0"},
            content=body,
            headers={"Content-Type": content_type},
            allowed=HTTPStatus.PRECONDITION_FAILED,
        )
        return response.is_success

    def names(self) -> list[str]:
        """The name of every object, page by page."""
        names: list[str] = []
        params = {
            "maxResults": str(_PAGE_SIZE),
            "fields": "kind,items(name),nextPageToken",
        }
        while True:
            response = self._send("list", "GET", self._objects, params=params)
            page = parsed_body(_PAGE, response, "list")
            names.extend(item.name for item in page.items)
            if not page.nextPageToken:
                return names
            params["pageToken"] = page.nextPageToken

    def read(self, name: str) -> bytes | None:
        """The object's bytes; None when there is no such object."""
        response = self._send(
            "get",
            "GET",
            f"/download{self._path_of(name)}",
            params={"alt": "media"},
            allowed=HTTPStatus.NOT_FOUND,
        )
        return response.content if response.is_success else None

    def remove(self, names: Sequence[str]) -> int:
        """Deletes these objects one by one, and answers how many were there."""
        return sum(self._remove(name) for name in names)

    def _remove(self, name: str) -> bool:
        path = self._path_of(name)
        return self._send("delete", "DELETE", path, allowed=HTTPStatus.NOT_FOUND).is_success

    def _path_of(self, name: str) -> str:
        return f"{self._objects}/{quote(name, safe='')}"

    def _send(
        self,
        operation: str,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
        allowed: HTTPStatus | None = None,
    ) -> httpx.Response:
        return _request(
            self._http,
            operation,
            method,
            f"{_API}{path}",
            headers={"Authorization": f"Bearer {self._token()}", **(headers or {})},
            params=params,
            content=content,
            allowed=allowed,
        )
