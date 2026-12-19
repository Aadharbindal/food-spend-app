"""Opening a held invoice PDF: its sealed blob from Storage, opened with the user's DEK.

Shared by ``GET /v1/invoices/{id}/pdf`` (M2c-1 spec 7.6) and the invoice deletion, which parses
the next source's PDF when it has no snapshot (spec 7.8). The caller has already decided the
PDF is held (``public.pdf_held_until``). Logs carry the error class or the Storage operation and
status only, never the path or the bytes.

``sealed_data_must_open`` is the one answer to the user's sealed data (a PDF, a snapshot or the
key itself) that does not open, for these two and the export: a 500 with one log line.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Generator
from contextlib import contextmanager

from app.api.errors import ApiError, ApiErrorCode, error_for
from app.crypto.envelope import DecryptError, InvoiceBlob
from app.crypto.keys import UserKey, UserKeyMissing, open_invoice_blob
from app.storage import NO_SUCH_KEY, InvoiceStore, StorageError

__all__ = ["open_held_pdf", "sealed_data_must_open"]

logger = logging.getLogger(__name__)


def open_held_pdf(
    store: InvoiceStore,
    key: UserKey | None,
    user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    path: str,
) -> bytes | None:
    """The PDF's bytes, or None when its blob is gone from Storage (logged). A held PDF that
    does not open (no user key, a key that does not unwrap it, a corrupted blob) is a 500
    (``sealed_data_must_open``); any other Storage error propagates."""
    with sealed_data_must_open():
        if key is None:  # a held PDF is sealed under the user's key: nothing can open it
            raise UserKeyMissing
        try:
            sealed = store.get(path)
        except StorageError as error:
            if error.code != NO_SUCH_KEY:
                raise
            fields = {"operation": "get", "status": error.status_code}
            logger.warning("held invoice pdf missing from storage", extra={"fields": fields})
            return None
        return open_invoice_blob(key, InvoiceBlob.PDF, invoice_id, user_id, sealed)


@contextmanager
def sealed_data_must_open() -> Generator[None]:
    """Turns the user's sealed data that does not open into 500 ``internal_error``: a stored
    key that does not unwrap or a blob that does not decrypt (``DecryptError``), or no key at
    all (``UserKeyMissing``). Only the error class is logged, never the data, path or key."""
    try:
        yield
    except (DecryptError, UserKeyMissing) as error:
        raise _cannot_open(type(error).__name__) from None


def _cannot_open(error_type: str) -> ApiError:
    fields = {"error_type": error_type}
    logger.error("sealed invoice data could not be opened", extra={"fields": fields})
    return error_for(ApiErrorCode.INTERNAL_ERROR)
