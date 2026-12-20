"""Blob storage for invoice PDFs: the private ``invoices`` Supabase Storage bucket.

- ``store``: ``InvoiceStore`` (put, get, delete of sealed PDFs over the Storage HTTP API),
  ``storage_path`` and its inverse ``attempt_time``, ``is_storage_path``, the whole-bucket
  listing (``list_all``, ``ListedObject``), ``delete_blobs_best_effort`` (cleanup after a
  commit) and the bucket's size limits.
"""

from app.storage.store import (
    BUCKET,
    MAX_OBJECT_BYTES,
    MAX_PDF_BYTES,
    NO_SUCH_KEY,
    InvoiceStore,
    ListedObject,
    StorageError,
    attempt_time,
    delete_blobs_best_effort,
    is_storage_path,
    open_invoice_store,
    storage_path,
)

__all__ = [
    "BUCKET",
    "MAX_OBJECT_BYTES",
    "MAX_PDF_BYTES",
    "NO_SUCH_KEY",
    "InvoiceStore",
    "ListedObject",
    "StorageError",
    "attempt_time",
    "delete_blobs_best_effort",
    "is_storage_path",
    "open_invoice_store",
    "storage_path",
]
