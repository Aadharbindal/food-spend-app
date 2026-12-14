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

Nothing here puts the key, the URL, an object path or a response body into an exception, a log
line or a repr: ``StorageError`` carries only the operation, the HTTP status and Storage's
``code``.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import cast

import httpx
from pydantic import SecretStr

from app.config import SERVICE_HTTP_TIMEOUT, Settings
from app.crypto.envelope import SEAL_OVERHEAD_BYTES
from app.parsers.limits import MAX_PDF_BYTES

__all__ = [
    "BUCKET",
    "MAX_OBJECT_BYTES",
    "MAX_PDF_BYTES",
    "NO_SUCH_KEY",
    "InvoiceStore",
    "StorageError",
    "delete_blobs_best_effort",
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
    try:
        body: object = response.json()
    except ValueError:
        return None
    code = cast(dict[str, object], body).get("code") if isinstance(body, dict) else None
    return code if isinstance(code, str) and _STORAGE_CODE.fullmatch(code) else None


class InvoiceStore:
    """Puts, gets and deletes sealed invoice PDFs in the ``invoices`` bucket.

    ``http`` is shared and owned by the caller (the app lifespan, or a test); each request
    carries the service-role key in its own headers, so the client holds no secret.
    """

    def __init__(self, base_url: str, service_role_key: SecretStr, http: httpx.Client) -> None:
        self._objects_url = f"{base_url.rstrip('/')}/storage/v1/object/{BUCKET}"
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
        if not _STORAGE_PATH.fullmatch(path):
            raise ValueError("an object path must be built by storage_path()")
        key = self._key.get_secret_value()
        try:
            response = self._http.request(
                method,
                f"{self._objects_url}/{path}",
                content=content,
                headers={"apikey": key, "Authorization": f"Bearer {key}", **(headers or {})},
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


@contextmanager
def open_invoice_store(settings: Settings) -> Generator[InvoiceStore]:
    """An ``InvoiceStore`` for ``settings`` on an HTTP client of its own, closed with the block.
    The app lifespan opens one per app, like the database pool."""
    with httpx.Client(timeout=SERVICE_HTTP_TIMEOUT) as http:
        yield InvoiceStore(str(settings.supabase_url), settings.supabase_service_role_key, http)


def delete_blobs_best_effort(store: InvoiceStore, paths: Iterable[str]) -> None:
    """Deletes the blob at each path, for a caller whose rows no longer name them (committed
    already). A Storage failure is logged (operation, status and code only; never the path) and
    the rest are still tried: a blob left behind is the orphan sweep's."""
    for path in paths:
        try:
            store.delete(path)
        except StorageError as error:
            fields = {"operation": "delete", "status": error.status_code, "code": error.code}
            logger.warning("invoice blob delete failed", extra={"fields": fields})
