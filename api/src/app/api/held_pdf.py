"""Opening a held invoice PDF: its sealed blob from Storage, opened with the user's DEK.

Shared by ``GET /v1/invoices/{id}/pdf`` (M2c-1 spec 7.6) and the invoice deletion, which parses
the next source's PDF when it has no snapshot (spec 7.8). The caller has already decided the
PDF is held (``public.pdf_held_until``). Logs carry the error class or the Storage operation and
status only, never the path or the bytes.
"""

from __future__ import annotations

import logging
import uuid

from app.api.errors import ApiError, ApiErrorCode, error_for
from app.crypto.envelope import DecryptError, InvoiceBlob, invoice_aad, open_sealed
from app.crypto.keys import UserKey
from app.storage import NO_SUCH_KEY, InvoiceStore, StorageError

__all__ = ["cannot_open", "open_held_pdf"]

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
    (``cannot_open``); any other Storage error propagates."""
    if key is None:  # a held PDF is sealed under the user's key: nothing can open it
        raise cannot_open("NoUserKey")
    try:
        sealed = store.get(path)
    except StorageError as error:
        if error.code != NO_SUCH_KEY:
            raise
        fields = {"operation": "get", "status": error.status_code}
        logger.warning("held invoice pdf missing from storage", extra={"fields": fields})
        return None
    aad = invoice_aad(InvoiceBlob.PDF, invoice_id, user_id, key.dek_id)
    try:
        return open_sealed(key.dek, sealed, aad)
    except DecryptError as error:
        raise cannot_open(type(error).__name__) from None


def cannot_open(error_type: str) -> ApiError:
    """500 for a sealed blob that does not open (wrong or missing key, corrupted blob); only
    the error class is logged."""
    logger.error("invoice pdf could not be opened", extra={"fields": {"error_type": error_type}})
    return error_for(ApiErrorCode.INTERNAL_ERROR)
