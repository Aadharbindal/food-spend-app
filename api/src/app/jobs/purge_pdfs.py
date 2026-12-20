"""``fsa-jobs purge-pdfs``: delete each invoice PDF once it is no longer held (spec 6.1): its
30-day retention and any feedback pin have ended (``public.pdf_held_until``, the one rule). The
SQL is in ``app.db.retention``.

Candidates are listed in pages of ``--batch-size``, by invoice id. Each one is then purged on
its own:

1. In a short READ COMMITTED transaction, ``purge_pdf`` takes the profile lock, checks the PDF
   is still stored and not held, and marks the row (``pdf_deleted_at``, ``storage_path`` null).
   The transaction commits and the connection goes back to the pool.
2. Then the blob is deleted from Storage. If that fails, the row stays purged (nothing names
   the blob any more, and nothing can serve it) and ``sweep-orphans`` removes the blob later.

Marking first means a failure can only leave an unnamed blob behind, never a row that names a
deleted blob or a PDF kept past its time without a record of it.

Counts, one per candidate:

- ``purged``: the row is marked and the blob deleted;
- ``held_again``: a pin made after the listing holds it again, or it is already gone (another
  run purged it, or the invoice was deleted);
- ``skipped_tombstoned``: the account is being deleted; ``finish-deletions`` owns its PDFs, and
  nothing is written;
- ``failed``: an error, most often the Storage delete after the row was marked;
- ``would_purge``: on a dry run, each candidate (no lock taken, nothing written).

``failed`` is declared a change as well as a failure: a failed blob delete comes after the row
change committed, and that run must still write its ``job_run`` event.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Iterator
from datetime import datetime
from typing import Final

from app.db import retention
from app.db.pool import read_committed_transaction
from app.db.profiles import Tombstoned
from app.jobs.purges import PURGED, WOULD_PURGE
from app.jobs.runner import FAILED, Job, JobContext, for_each_item
from app.storage import InvoiceStore

__all__ = ["HELD_AGAIN", "PURGE_PDFS", "SKIPPED_TOMBSTONED", "purge_pdfs"]

HELD_AGAIN: Final = "held_again"
SKIPPED_TOMBSTONED: Final = "skipped_tombstoned"

# One candidate: (invoice_id, user_id).
type Candidate = tuple[uuid.UUID, uuid.UUID]


def purge_pdfs(context: JobContext, counts: Counter[str]) -> None:
    """Purges every PDF no longer held at the run's clock, page by page; on a dry run counts
    them (``would_purge``)."""
    now = context.clock()
    store = context.require_store()
    for page in _candidate_pages(context, now):
        if context.dry_run:
            counts[WOULD_PURGE] += len(page)
        else:
            for_each_item(page, lambda item: _purge_one(context, store, now, item), counts)


def _candidate_pages(context: JobContext, now: datetime) -> Iterator[list[Candidate]]:
    """The candidates in pages of ``batch_size``, by invoice id. Each page is read on a pooled
    connection that goes back to the pool before the page is handled."""
    after: uuid.UUID | None = None
    while True:
        with context.pool.connection() as conn:
            page = retention.pdfs_to_purge(conn, now, context.batch_size, after=after)
        if page:
            yield page
        if len(page) < context.batch_size:
            return
        after = page[-1][0]


def _purge_one(context: JobContext, store: InvoiceStore, now: datetime, item: Candidate) -> str:
    """Marks one candidate's row in a transaction of its own, then, once that has committed and
    the connection is back in the pool, deletes its blob. Returns the item's count name; a
    ``StorageError`` from the delete propagates (``for_each_item`` counts it ``failed``)."""
    invoice_id, user_id = item
    try:
        with context.pool.connection() as conn, read_committed_transaction(conn):
            path = retention.purge_pdf(conn, user_id, invoice_id, now)
    except Tombstoned:
        return SKIPPED_TOMBSTONED
    if path is None:
        return HELD_AGAIN
    store.delete(path)
    return PURGED


PURGE_PDFS: Final = Job(
    "purge-pdfs", purge_pdfs, changes=frozenset({PURGED, FAILED}), uses_store=True
)
