"""Reading a held invoice PDF: its sealed blob from Storage, opened with the user's DEK.

Shared by the API (``GET /v1/invoices/{id}/pdf`` and the invoice deletion, through
``app.api.held_pdf``, which turns a blob that does not open into a 500) and the ``reparse`` job.
The caller has already decided the PDF is held (``public.pdf_held_until``). Logs carry the
Storage operation and status only, never the path or the bytes.
"""

from __future__ import annotations

import logging
import uuid

from app.crypto.envelope import InvoiceBlob
from app.crypto.keys import UserKey, UserKeyMissing, open_invoice_blob
from app.storage.bucket import NO_SUCH_KEY, StorageError
from app.storage.store import InvoiceStore

__all__ = ["read_held_pdf"]

logger = logging.getLogger(__name__)


def read_held_pdf(
    store: InvoiceStore,
    key: UserKey | None,
    user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    path: str,
) -> bytes | None:
    """The PDF's bytes, or None when its blob is gone from Storage (logged). A held PDF that
    does not open raises: ``UserKeyMissing`` with no user key (a held PDF is sealed under it),
    ``DecryptError`` for a key that does not unwrap it or a corrupted blob. Any other Storage
    error propagates."""
    if key is None:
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
