"""Blob storage: private Supabase Storage buckets, through the Storage HTTP API.

- ``bucket``: ``BucketClient``, the request, put, list and batch-delete plumbing every bucket's
  client shares, ``StorageError`` and ``ListedObject``.
- ``store``: ``InvoiceStore`` (put, get, delete of sealed PDFs in ``invoices``),
  ``storage_path`` and its inverse ``attempt_time``, ``is_storage_path``, the whole-bucket
  listing (``list_all``), ``delete_blobs_best_effort`` (cleanup after a commit) and the bucket's
  size limits.
- ``ledger``: ``DeletionLedger``, one entry per deleted account, kept in the vault when hosted
  and in the local stack's ``deletion-ledger`` bucket otherwise.
- ``vault``: ``VaultSession``, the sign-in to the vault, a second Supabase project.
- ``google``: ``GoogleBucket`` and ``MetadataToken``, the Google Cloud Storage client.
"""

from app.storage.bucket import NO_SUCH_KEY, ListedObject, StorageError
from app.storage.ledger import (
    LEDGER_BUCKET,
    DeletionLedger,
    LedgerEntry,
    SupabaseLedgerObjects,
    entry_user_id,
    open_deletion_ledger,
)
from app.storage.store import (
    BUCKET,
    MAX_OBJECT_BYTES,
    MAX_PDF_BYTES,
    InvoiceStore,
    attempt_time,
    delete_blobs_best_effort,
    is_storage_path,
    open_invoice_store,
    storage_path,
)

__all__ = [
    "BUCKET",
    "LEDGER_BUCKET",
    "MAX_OBJECT_BYTES",
    "MAX_PDF_BYTES",
    "NO_SUCH_KEY",
    "DeletionLedger",
    "InvoiceStore",
    "LedgerEntry",
    "ListedObject",
    "StorageError",
    "SupabaseLedgerObjects",
    "attempt_time",
    "delete_blobs_best_effort",
    "entry_user_id",
    "is_storage_path",
    "open_deletion_ledger",
    "open_invoice_store",
    "storage_path",
]
