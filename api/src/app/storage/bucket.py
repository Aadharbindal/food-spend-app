"""One private Supabase Storage bucket, through the Storage HTTP API: the request, put, list and
batch-delete plumbing that ``InvoiceStore`` (``invoices``) and ``SupabaseLedgerObjects``
(``deletion-ledger``) share.

Behaviour of the Storage API this module relies on, checked against the local stack (CLI 3.5.0):
- Errors come back as HTTP 400 (sometimes the real status) with a JSON body
  ``{"statusCode", "error", "message", "code"}``; ``code`` is a fixed identifier such as
  ``NoSuchKey``, ``KeyAlreadyExists``, ``EntityTooLarge`` or ``InvalidMimeType``.
- A bucket's MIME allow-list is checked against the declared ``content-type`` only; the bytes
  are never inspected.
- ``file_size_limit`` refuses any object larger than the limit (``EntityTooLarge``).
- ``POST /object/{bucket}/{name}`` stores an object; with ``x-upsert: true`` it replaces one
  already there, with ``x-upsert: false`` that fails (``KeyAlreadyExists``).
- ``POST /object/list-v2/{bucket}`` with ``{"prefix", "limit", "with_delimiter": false,
  "cursor"}`` lists every object under the prefix at every depth (no folder entries) as
  ``{"objects": [{"name", "created_at", ...}], "hasNext", "nextCursor"}``; the cursor is
  opaque, and ``created_at`` is an ISO 8601 UTC time such as ``2026-12-20T09:21:55.726Z``. The
  empty prefix lists the whole bucket.
- ``DELETE /object/{bucket}`` with ``{"prefixes": [names]}`` deletes those objects and answers
  the list of the ones it deleted (a name already gone is left out, not an error; an empty list
  of names is refused).

Nothing here puts the key, the URL, an object name or a response body into an exception, a log
line or a repr: ``StorageError`` carries only the operation, the HTTP status and Storage's
``code``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import batched
from typing import Final

import httpx
from pydantic import AwareDatetime, BaseModel, TypeAdapter, ValidationError

from app.config import body_string

__all__ = [
    "BAD_BODY",
    "KEY_ALREADY_EXISTS",
    "NO_SUCH_KEY",
    "PREFIX_PAGE_SIZE",
    "BucketClient",
    "Credential",
    "ListedObject",
    "UUID_NAME",
    "StorageError",
    "parsed_body",
    "parsed_json",
]

# Answers the headers that authenticate one request.
type Credential = Callable[[], dict[str, str]]

# Storage's "no object at this path" error code (GET and DELETE).
NO_SUCH_KEY: Final = "NoSuchKey"
# Storage's "an object is at this path already" error code (a put without upsert).
KEY_ALREADY_EXISTS: Final = "KeyAlreadyExists"
# The code a StorageError carries for an answer of an unexpected shape (not one of Storage's).
BAD_BODY: Final = "BadBody"
# Objects per list page and per bulk delete (Supabase documents 1000 as the most one bulk delete
# takes).
PREFIX_PAGE_SIZE: Final = 1000
# A lowercase UUID as ``str(uuid.UUID)`` writes it: the user id that starts every object name.
UUID_NAME: Final = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
# Storage error codes are short identifiers; anything else in that field is not repeated.
_STORAGE_CODE = re.compile(r"[A-Za-z]{1,64}")


@dataclass(frozen=True)
class ListedObject:
    """One object of a listing: its name, and when Storage created it (None if not given)."""

    name: str
    created_at: datetime | None


# The fields of a list-v2 page the listings read (the wire names; other fields ignored).
class _Listed(BaseModel):
    name: str
    # Aware, or the page is refused: a time with no zone cannot be compared with the clock's.
    created_at: AwareDatetime | None = None


class _ListPage(BaseModel):
    objects: list[_Listed]
    # Required: a page without it must fail the listing, never end it early.
    hasNext: bool  # noqa: N815 - Storage's field name
    nextCursor: str | None = None  # noqa: N815 - Storage's field name


_LIST_PAGE = TypeAdapter(_ListPage)
# A bulk delete answers one entry per object it deleted.
_DELETED = TypeAdapter(list[object])


class StorageError(Exception):
    """A Storage call failed. The message names the operation, the HTTP status (None when no
    response arrived) and Storage's error ``code``; never the key, URL, name or body."""

    def __init__(self, operation: str, status_code: int | None, code: str | None = None) -> None:
        self.status_code = status_code
        self.code = code
        if status_code is None:
            message = f"storage {operation} failed: no response"
        else:
            message = f"storage {operation} failed with HTTP {status_code}"
        super().__init__(f"{message} ({code})" if code else message)


def parsed_body[T](adapter: TypeAdapter[T], response: httpx.Response, operation: str) -> T:
    """The response body as ``adapter`` reads it (``parsed_json``)."""
    return parsed_json(adapter, response.content, operation, response.status_code)


def parsed_json[T](adapter: TypeAdapter[T], body: bytes, operation: str, status_code: int) -> T:
    """``body`` as ``adapter`` reads it. A body of another shape is a ``StorageError`` code
    ``BAD_BODY`` (the validation error is dropped: its text may quote object names)."""
    try:
        return adapter.validate_json(body)
    except ValidationError:
        raise StorageError(operation, status_code, BAD_BODY) from None


def _storage_code(response: httpx.Response) -> str | None:
    """Storage's error ``code`` from a JSON error body, if it is a plain identifier."""
    code = body_string(response, "code")
    return code if code is not None and _STORAGE_CODE.fullmatch(code) else None


class BucketClient:
    """The shared plumbing of one bucket's client. A subclass names its ``bucket``, the
    ``name_pattern`` every object name it sends must match in full (a name of another shape is
    refused with ``ValueError(name_error)`` before any request), and its public operations.

    ``http`` is shared and owned by the caller (the app lifespan, a job context, or a test);
    ``credential`` gives each request its own headers, so the client holds no secret.
    ``page_size`` is the list page and the bulk-delete batch (tests pass a small one to cross
    page boundaries with a few objects)."""

    def __init__(
        self,
        base_url: str,
        credential: Credential,
        http: httpx.Client,
        *,
        bucket: str,
        name_pattern: re.Pattern[str],
        name_error: str,
        page_size: int = PREFIX_PAGE_SIZE,
    ) -> None:
        if page_size < 1:
            raise ValueError("page_size must be at least 1")
        object_api = f"{base_url.rstrip('/')}/storage/v1/object"
        self._bucket = bucket
        self._objects_url = f"{object_api}/{bucket}"
        self._list_url = f"{object_api}/list-v2/{bucket}"
        self._credential = credential
        self._http = http
        self._name_pattern = name_pattern
        self._name_error = name_error
        self.page_size = page_size

    def __repr__(self) -> str:  # never the key or the URL
        return f"{type(self).__name__}(bucket={self._bucket!r})"

    def _check_names(self, names: Sequence[str]) -> None:
        """Refuses (``ValueError``) a batch holding a name of another shape, before any of them
        is sent."""
        if not all(self._name_pattern.fullmatch(name) for name in names):
            raise ValueError(self._name_error)

    def _put(self, name: str, data: bytes, content_type: str, *, upsert: bool) -> None:
        """Stores ``data`` at ``name``, declared as ``content_type`` (the bucket's MIME
        allow-list checks this declaration). Without ``upsert`` an existing object is never
        replaced: that fails with ``StorageError`` code ``KeyAlreadyExists``."""
        headers = {"content-type": content_type, "x-upsert": "true" if upsert else "false"}
        self._send("put", "POST", name, content=data, headers=headers)

    def _send(
        self,
        operation: str,
        method: str,
        name: str,
        *,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
        missing_ok: bool = False,
    ) -> httpx.Response:
        """``method`` on the object ``name`` (checked against ``name_pattern`` first)."""
        self._check_names([name])
        return self._request(
            operation,
            method,
            f"{self._objects_url}/{name}",
            content=content,
            headers=headers,
            missing_ok=missing_ok,
        )

    def _list_prefix(self, prefix: str) -> list[ListedObject]:
        """Every object under ``prefix`` (``""``: the whole bucket), following the list's
        cursor, ``page_size`` per page."""
        objects: list[ListedObject] = []
        body: dict[str, object] = {
            "prefix": prefix,
            "limit": self.page_size,
            "with_delimiter": False,
        }
        while True:
            response = self._request("list", "POST", self._list_url, json=body)
            page = parsed_body(_LIST_PAGE, response, "list")
            objects.extend(ListedObject(listed.name, listed.created_at) for listed in page.objects)
            if not page.hasNext:
                return objects
            if not page.nextCursor:  # more to list, but no way to ask for it
                raise StorageError("list", response.status_code, BAD_BODY)
            body["cursor"] = page.nextCursor

    def _delete_in_batches(self, names: Sequence[str]) -> int:
        """Deletes these objects, ``page_size`` per call (no call for no names), and answers how
        many Storage deleted (a name already gone is neither counted nor an error)."""
        batches = batched(names, self.page_size, strict=False)  # the last one may be shorter
        return sum(self._delete_batch(batch) for batch in batches)

    def _delete_batch(self, names: Sequence[str]) -> int:
        """Deletes these objects in one call; answers how many Storage deleted."""
        response = self._request("delete", "DELETE", self._objects_url, json={"prefixes": names})
        return len(parsed_body(_DELETED, response, "delete"))

    def _request(
        self,
        operation: str,
        method: str,
        url: str,
        *,
        content: bytes | None = None,
        json: object = None,
        headers: dict[str, str] | None = None,
        missing_ok: bool = False,
    ) -> httpx.Response:
        """The successful response, or (with ``missing_ok``) Storage's ``NoSuchKey`` answer.
        Any other failure raises ``StorageError`` naming only ``operation``, the status and
        Storage's code."""
        authentication = self._credential()
        try:
            response = self._http.request(
                method,
                url,
                content=content,
                json=json,
                headers={**authentication, **(headers or {})},
            )
        except httpx.HTTPError:
            # The transport error's text may name the URL; it is dropped, not chained.
            raise StorageError(operation, None) from None
        if response.is_success:
            return response
        code = _storage_code(response)
        if missing_ok and code == NO_SUCH_KEY:
            return response
        raise StorageError(operation, response.status_code, code)
