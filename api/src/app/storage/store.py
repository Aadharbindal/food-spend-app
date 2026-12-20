"""The private ``invoices`` bucket, through the Supabase Storage HTTP API (M2 design 6, 7.3).

Only the API touches this bucket, with the service-role key (migration
``20261208120005_storage.sql`` gives clients no access at all). Objects are sealed invoice PDFs
(``app.crypto.envelope``) stored at ``{user_id}/{invoice_id}/{attempt}``
(``invoices.storage_path``): every upload attempt has a path of its own (see ``storage_path``).

Behaviour of the Storage API this module relies on, checked against the local stack (CLI 3.5.0):
- Errors come back as HTTP 400 (sometimes the real status) with a JSON body
  ``{"statusCode", "error", "message", "code"}``; ``code`` is a fixed identifier such as
  ``NoSuchKey``, ``KeyAlreadyExists``, ``EntityTooLarge`` or ``InvalidMimeType``.
- The bucket's MIME allow-list is checked against the declared ``content-type`` only; the bytes
  are never inspected.
- ``file_size_limit`` refuses any object larger than the limit (``EntityTooLarge``).
- ``POST /object/list-v2/{bucket}`` with ``{"prefix", "limit", "with_delimiter": false,
  "cursor"}`` lists every object under the prefix at every depth (no folder entries) as
  ``{"objects": [{"name", "created_at", ...}], "hasNext", "nextCursor"}``; the cursor is
  opaque, and ``created_at`` is an ISO 8601 UTC time such as ``2026-12-20T09:21:55.726Z``. The
  empty prefix lists the whole bucket.
- ``DELETE /object/{bucket}`` with ``{"prefixes": [names]}`` deletes those objects and answers
  the list of the ones it deleted (a name already gone is left out, not an error; an empty list
  of names is refused).

Nothing here puts the key, the URL, an object path or a response body into an exception, a log
line or a repr: ``StorageError`` carries only the operation, the HTTP status and Storage's
``code``.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Generator, Iterable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import batched

import httpx
from pydantic import AwareDatetime, BaseModel, SecretStr, TypeAdapter, ValidationError

from app.config import SERVICE_HTTP_TIMEOUT, Settings, body_string, service_role_headers
from app.crypto.envelope import SEAL_OVERHEAD_BYTES
from app.parsers.limits import MAX_PDF_BYTES

__all__ = [
    "BUCKET",
    "MAX_OBJECT_BYTES",
    "MAX_PDF_BYTES",
    "NO_SUCH_KEY",
    "PREFIX_PAGE_SIZE",
    "InvoiceStore",
    "ListedObject",
    "StorageError",
    "attempt_time",
    "delete_blobs_best_effort",
    "is_storage_path",
    "open_invoice_store",
    "storage_path",
]

logger = logging.getLogger(__name__)

BUCKET = "invoices"
# The largest object the bucket takes: a PDF at the cap (MAX_PDF_BYTES, re-exported from
# app.parsers.limits) once sealed. Must equal the bucket's file_size_limit (migration
# 20261213120000_invoices_bucket_sealed_size.sql); a db test compares the two.
MAX_OBJECT_BYTES = MAX_PDF_BYTES + SEAL_OVERHEAD_BYTES

# Storage's "no object at this path" error code (GET and DELETE).
NO_SUCH_KEY = "NoSuchKey"
# Objects per list page and per bulk delete when a user's prefix is deleted (Supabase documents
# 1000 as the most one bulk delete takes).
PREFIX_PAGE_SIZE = 1000
# Storage error codes are short identifiers; anything else in that field is not repeated.
_STORAGE_CODE = re.compile(r"[A-Za-z]{1,64}")
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
# The attempt segment: the claim token in UTC to the microsecond (``_ATTEMPT_FORMAT``).
_ATTEMPT = r"[0-9]{8}T[0-9]{12}Z"
_ATTEMPT_FORMAT = "%Y%m%dT%H%M%S%fZ"
_STORAGE_PATH = re.compile(f"{_UUID}/{_UUID}/{_ATTEMPT}")


def storage_path(user_id: uuid.UUID, invoice_id: uuid.UUID, claimed_at: datetime) -> str:
    """The object path of the PDF one upload attempt stores:
    ``{user_id}/{invoice_id}/{attempt}``, the attempt being its claim token (the
    ``uploaded_at`` it claimed the row at) in UTC to the microsecond, e.g.
    ``20261214T093015123456Z``.

    A re-claim moves the token, so no two attempts at an invoice share an object: an attempt's
    late cleanup can never delete a retry's blob. Postgres keeps ``uploaded_at`` to the
    microsecond, so the row's token always gives back the same path. The migration
    ``20261214120000_invoice_storage_path_per_attempt.sql`` pins the same shape in SQL."""
    if claimed_at.tzinfo is None:
        raise ValueError("a claim token must be timezone-aware")
    attempt = claimed_at.astimezone(UTC).strftime(_ATTEMPT_FORMAT)
    return f"{user_id}/{invoice_id}/{attempt}"


def is_storage_path(name: str) -> bool:
    """Whether ``name`` has the shape ``storage_path`` builds (``{uuid}/{uuid}/{attempt}``)."""
    return _STORAGE_PATH.fullmatch(name) is not None


def attempt_time(name: str) -> datetime | None:
    """The claim token in a ``storage_path`` name, as a UTC time: the inverse of its attempt
    segment. None for a name of any other shape, and for one whose attempt segment is no real
    time (the shape allows month 13, say)."""
    if not is_storage_path(name):
        return None
    attempt = name.rsplit("/", 1)[1]
    try:
        return datetime.strptime(attempt, _ATTEMPT_FORMAT).replace(tzinfo=UTC)
    except ValueError:
        return None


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
# The code a StorageError carries for an answer of an unexpected shape (not one of Storage's).
_BAD_BODY = "BadBody"


class StorageError(Exception):
    """A Storage call failed. The message names the operation, the HTTP status (None when no
    response arrived) and Storage's error ``code``; never the key, URL, path or body."""

    def __init__(self, operation: str, status_code: int | None, code: str | None = None) -> None:
        self.status_code = status_code
        self.code = code
        if status_code is None:
            message = f"storage {operation} failed: no response"
        else:
            message = f"storage {operation} failed with HTTP {status_code}"
        super().__init__(f"{message} ({code})" if code else message)


def _storage_code(response: httpx.Response) -> str | None:
    """Storage's error ``code`` from a JSON error body, if it is a plain identifier."""
    code = body_string(response, "code")
    return code if code is not None and _STORAGE_CODE.fullmatch(code) else None


class InvoiceStore:
    """Puts, gets and deletes sealed invoice PDFs in the ``invoices`` bucket.

    ``http`` is shared and owned by the caller (the app lifespan, or a test); each request
    carries the service-role key in its own headers, so the client holds no secret.
    """

    def __init__(self, base_url: str, service_role_key: SecretStr, http: httpx.Client) -> None:
        object_api = f"{base_url.rstrip('/')}/storage/v1/object"
        self._objects_url = f"{object_api}/{BUCKET}"
        self._list_url = f"{object_api}/list-v2/{BUCKET}"
        self._key = service_role_key
        self._http = http

    def __repr__(self) -> str:  # never the key or the URL
        return f"InvoiceStore(bucket={BUCKET!r})"

    def put(self, path: str, data: bytes) -> None:
        """Stores ``data`` at ``path``. An existing object is never replaced: that fails with
        ``StorageError`` code ``KeyAlreadyExists``."""
        self._send(
            "put",
            "POST",
            path,
            content=data,
            # The bucket allows only application/pdf (migration 20261208120005_storage.sql),
            # and Storage checks this declared type, never the bytes. The object is a sealed
            # PDF, so it is declared as the PDF it holds rather than widening the allow-list.
            headers={"content-type": "application/pdf", "x-upsert": "false"},
        )

    def get(self, path: str) -> bytes:
        """The object at ``path``; a missing one raises ``StorageError`` code ``NoSuchKey``."""
        return self._send("get", "GET", path).content

    def delete(self, path: str) -> None:
        """Deletes the object at ``path``. Idempotent: an object that is already gone is not an
        error (only Storage's ``NoSuchKey`` counts as gone; every other failure raises)."""
        self._send("delete", "DELETE", path, missing_ok=True)

    def delete_user_prefix(self, user_id: uuid.UUID) -> int:
        """Deletes every object under ``{user_id}/``, at every depth, and answers how many it
        deleted. Idempotent: with nothing left it deletes nothing and answers 0.

        The whole prefix is listed first (page by page), then deleted in batches, so deleting
        never shifts a page still to be read. A listed name outside the prefix is refused
        (``ValueError``) before anything is deleted."""
        names = [listed.name for listed in self._list_prefix(f"{user_id}/")]
        return self._delete_in_batches(_names_under_prefix(names, user_id))

    def list_all(self) -> list[ListedObject]:
        """Every object in the bucket, at every depth, whatever the shape of its name."""
        return self._list_prefix("")

    def delete_paths(self, paths: Sequence[str]) -> int:
        """Deletes the objects at these ``storage_path`` names, ``PREFIX_PAGE_SIZE`` per call,
        and answers how many Storage deleted (a name already gone is neither counted nor an
        error). A name of any other shape is refused (``ValueError``) before anything is
        deleted; a Storage failure raises ``StorageError``."""
        if not all(is_storage_path(path) for path in paths):
            raise ValueError("an object path must be built by storage_path()")
        return self._delete_in_batches(paths)

    def _list_prefix(self, prefix: str) -> list[ListedObject]:
        """Every object under ``prefix``, following the list's cursor."""
        objects: list[ListedObject] = []
        body: dict[str, object] = {
            "prefix": prefix,
            "limit": PREFIX_PAGE_SIZE,
            "with_delimiter": False,
        }
        while True:
            response = self._request("list", "POST", self._list_url, json=body)
            page = _parsed(_LIST_PAGE, response, "list")
            objects.extend(ListedObject(listed.name, listed.created_at) for listed in page.objects)
            if not page.hasNext:
                return objects
            if not page.nextCursor:  # more to list, but no way to ask for it
                raise StorageError("list", response.status_code, _BAD_BODY)
            body["cursor"] = page.nextCursor

    def _delete_in_batches(self, names: Sequence[str]) -> int:
        """Deletes these objects, ``PREFIX_PAGE_SIZE`` per call (no call for no names), and
        answers how many Storage deleted."""
        batches = batched(names, PREFIX_PAGE_SIZE, strict=False)  # the last one may be shorter
        return sum(self._delete_batch(batch) for batch in batches)

    def _delete_batch(self, names: Sequence[str]) -> int:
        """Deletes these objects in one call; answers how many Storage deleted."""
        response = self._request("delete", "DELETE", self._objects_url, json={"prefixes": names})
        return len(_parsed(_DELETED, response, "delete"))

    def _send(
        self,
        operation: str,
        method: str,
        path: str,
        *,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
        missing_ok: bool = False,
    ) -> httpx.Response:
        if not is_storage_path(path):
            raise ValueError("an object path must be built by storage_path()")
        return self._request(
            operation,
            method,
            f"{self._objects_url}/{path}",
            content=content,
            headers=headers,
            missing_ok=missing_ok,
        )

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
        try:
            response = self._http.request(
                method,
                url,
                content=content,
                json=json,
                headers={**service_role_headers(self._key), **(headers or {})},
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


def _parsed[T](adapter: TypeAdapter[T], response: httpx.Response, operation: str) -> T:
    """The response body as ``adapter`` reads it. A body of another shape is a ``StorageError``
    (the validation error is dropped: its text may quote object names)."""
    try:
        return adapter.validate_json(response.content)
    except ValidationError:
        raise StorageError(operation, response.status_code, _BAD_BODY) from None


def _names_under_prefix(names: list[str], user_id: uuid.UUID) -> list[str]:
    """``names``, after checking every one is under ``{user_id}/``: a prefix delete must never
    reach another user's objects, whatever the listing answered."""
    prefix = f"{user_id}/"
    if any(not name.startswith(prefix) for name in names):
        raise ValueError("Storage listed an object outside the user's prefix")
    return names


@contextmanager
def open_invoice_store(settings: Settings) -> Generator[InvoiceStore]:
    """An ``InvoiceStore`` for ``settings`` on an HTTP client of its own, closed with the block.
    The app lifespan opens one per app, like the database pool."""
    with httpx.Client(timeout=SERVICE_HTTP_TIMEOUT) as http:
        yield InvoiceStore(str(settings.supabase_url), settings.supabase_service_role_key, http)


def delete_blobs_best_effort(store: InvoiceStore, paths: Iterable[str]) -> int:
    """Deletes the blob at each path, for a caller whose rows no longer name them (committed
    already), and answers how many it left behind. A Storage failure is logged (operation,
    status and code only; never the path) and the rest are still tried: a blob left behind is
    the orphan sweep's."""
    left = 0
    for path in paths:
        try:
            store.delete(path)
        except StorageError as error:
            left += 1
            fields = {"operation": "delete", "status": error.status_code, "code": error.code}
            logger.warning("invoice blob delete failed", extra={"fields": fields})
    return left
