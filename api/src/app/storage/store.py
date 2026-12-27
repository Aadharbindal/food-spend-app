"""The private ``invoices`` bucket, through the Supabase Storage HTTP API (M2 design 6, 7.3).

Only the API touches this bucket, with the service-role key (migration
``20261208120005_storage.sql`` gives clients no access at all). Objects are sealed invoice PDFs
(``app.crypto.envelope``) stored at ``{user_id}/{invoice_id}/{attempt}``
(``invoices.storage_path``): every upload attempt has a path of its own (see ``storage_path``).

The request, list and batch-delete plumbing, the behaviour of the Storage API it relies on, and
``StorageError`` are ``app.storage.bucket``'s (shared with the deletion ledger).
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Generator, Iterable, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import partial

import httpx
from pydantic import SecretStr

from app.config import SERVICE_HTTP_TIMEOUT, Settings, secret_key_headers
from app.crypto.envelope import SEAL_OVERHEAD_BYTES
from app.parsers.limits import MAX_PDF_BYTES
from app.storage.bucket import (
    NO_SUCH_KEY,
    PREFIX_PAGE_SIZE,
    UUID_NAME,
    BucketClient,
    ListedObject,
    StorageError,
)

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

# The attempt segment: the claim token in UTC to the microsecond (``_ATTEMPT_FORMAT``).
_ATTEMPT = r"[0-9]{8}T[0-9]{12}Z"
_ATTEMPT_FORMAT = "%Y%m%dT%H%M%S%fZ"
_STORAGE_PATH = re.compile(f"{UUID_NAME}/{UUID_NAME}/{_ATTEMPT}")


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


class InvoiceStore(BucketClient):
    """Puts, gets and deletes sealed invoice PDFs in the ``invoices`` bucket; every object name
    it sends must be a ``storage_path``.

    ``http`` is shared and owned by the caller (the app lifespan, a job context, or a test);
    each request carries the service-role key in its own headers, so the client holds no
    secret. ``page_size`` is the list page and the bulk-delete batch (``PREFIX_PAGE_SIZE``).
    """

    def __init__(
        self,
        base_url: str,
        service_role_key: SecretStr,
        http: httpx.Client,
        *,
        page_size: int = PREFIX_PAGE_SIZE,
    ) -> None:
        super().__init__(
            base_url,
            partial(secret_key_headers, service_role_key),
            http,
            bucket=BUCKET,
            name_pattern=_STORAGE_PATH,
            name_error="an object path must be built by storage_path()",
            page_size=page_size,
        )

    def put(self, path: str, data: bytes) -> None:
        """Stores ``data`` at ``path``. An existing object is never replaced: that fails with
        ``StorageError`` code ``KeyAlreadyExists``."""
        # The bucket allows only application/pdf (migration 20261208120005_storage.sql), and
        # Storage checks this declared type, never the bytes. The object is a sealed PDF, so it
        # is declared as the PDF it holds rather than widening the allow-list.
        self._put(path, data, "application/pdf", upsert=False)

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
        """Deletes the objects at these ``storage_path`` names, ``page_size`` per call, and
        answers how many Storage deleted (a name already gone is neither counted nor an
        error). A name of any other shape is refused (``ValueError``) before anything is
        deleted; a Storage failure raises ``StorageError``."""
        self._check_names(paths)
        return self._delete_in_batches(paths)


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
