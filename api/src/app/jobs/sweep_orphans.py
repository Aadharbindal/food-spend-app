"""``fsa-jobs sweep-orphans``: delete the invoice bucket's blobs that no invoice row names, without
ever touching an upload still in flight (spec 6.5).

Orphans come from upload attempts that failed after their put and could not delete their blob,
from best-effort deletes that failed after a commit (``purge-pdfs``, invoice and order deletes),
and from puts that landed after an account's prefix delete.

The whole bucket is listed (``InvoiceStore.list_all``) and handled in batches of
``--batch-size`` objects. For each batch, one query on a pooled connection (returned before
Storage is called again) finds which names an ``invoices.storage_path`` holds. An object is
deleted only when both hold:

- **no row names it**; and
- **it is older than ``stale_processing_seconds``** at the run's clock. Its age is measured
  from the later of its attempt time (the last path segment, ``attempt_time``) and Storage's
  ``created_at``, whichever exist. The attempt time comes from the API host's clock and the
  run's from the database's; taking the later one means a lagging host clock can only make a
  blob look younger, never older. Between its put and its ingest commit an in-flight upload's
  blob is named by no row: this age, the same window after which a claim is stale, is the only
  thing that spares it. Never use a shorter one. Ingest enforces the other half: it refuses
  (``ClaimLost``) a claim older than that window by the database clock, so a blob this job
  deleted is never named by an ingest that commits later.

A name that is not the ``storage_path`` shape is never deleted, however old: nothing this app
writes has it, so it is reported, not guessed at. The batch's orphans go to Storage in batch
deletes (``InvoiceStore.delete_paths``) of at most the store's ``page_size`` names each, one
call per chunk, so each call's result is counted on its own whatever ``--batch-size`` is.

Counts, one per listed object:

- ``deleted``: Storage deleted it (one another run deleted first is not counted);
- ``kept_named``: an invoice row names it;
- ``kept_young``: no row names it, but it is not older than ``stale_processing_seconds`` (or its
  age is unknown);
- ``skipped_unknown_shape``: its name is not the ``storage_path`` shape;
- ``failed``: the Storage delete call it was part of failed; the blob stays for the next run;
- ``would_delete``: on a dry run, each object a real run would try to delete.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Sequence
from datetime import datetime, timedelta
from itertools import batched
from typing import Final, LiteralString

from app.config.logging import error_fields
from app.jobs.runner import FAILED, Job, JobContext
from app.storage import InvoiceStore, ListedObject, attempt_time, is_storage_path

__all__ = [
    "DELETED",
    "KEPT_NAMED",
    "KEPT_YOUNG",
    "SKIPPED_UNKNOWN_SHAPE",
    "SWEEP_ORPHANS",
    "WOULD_DELETE",
    "sweep_orphans",
]

logger = logging.getLogger(__name__)

DELETED: Final = "deleted"
KEPT_NAMED: Final = "kept_named"
KEPT_YOUNG: Final = "kept_young"
SKIPPED_UNKNOWN_SHAPE: Final = "skipped_unknown_shape"
WOULD_DELETE: Final = "would_delete"
# The verdict for an object to delete; it is counted as DELETED, FAILED or WOULD_DELETE.
_ORPHAN: Final = "orphan"

_NAMED: LiteralString = (
    "select storage_path from public.invoices where storage_path = any(%s::text[])"
)


def sweep_orphans(context: JobContext, counts: Counter[str]) -> None:
    """Deletes every blob of the bucket that no row names and that is older than
    ``stale_processing_seconds`` at the run's clock, batch by batch; on a dry run only counts
    them (``would_delete``)."""
    stale_before = context.clock() - timedelta(seconds=context.settings.stale_processing_seconds)
    store = context.require_store()
    for batch in batched(store.list_all(), context.batch_size, strict=False):
        named = _named(context, [listed.name for listed in batch if is_storage_path(listed.name)])
        orphans: list[str] = []
        for listed in batch:
            verdict = _verdict(listed, named, stale_before)
            if verdict == _ORPHAN:
                orphans.append(listed.name)
            else:
                counts[verdict] += 1
        if context.dry_run:
            counts[WOULD_DELETE] += len(orphans)
        elif orphans:
            _delete(store, orphans, counts)


def _named(context: JobContext, names: list[str]) -> set[str]:
    """Which of ``names`` an invoice row's ``storage_path`` holds (one query)."""
    if not names:
        return set()
    with context.pool.connection() as conn:
        rows = conn.execute(_NAMED, (names,)).fetchall()
    return {path for (path,) in rows}


def _verdict(listed: ListedObject, named: set[str], stale_before: datetime) -> str:
    """``_ORPHAN`` for an object to delete; otherwise the count name of why it is kept."""
    if not is_storage_path(listed.name):
        return SKIPPED_UNKNOWN_SHAPE
    if listed.name in named:
        return KEPT_NAMED
    # The later of the two times that exist: either alone can only make the blob look younger.
    times = [t for t in (attempt_time(listed.name), listed.created_at) if t is not None]
    born = max(times, default=None)
    if born is None or born >= stale_before:
        return KEPT_YOUNG
    return _ORPHAN


def _delete(store: InvoiceStore, orphans: Sequence[str], counts: Counter[str]) -> None:
    """Deletes one batch's orphans, at most ``store.page_size`` per Storage call, so each call
    is counted on its own: if a call fails, only its names count ``failed`` (the error logged by
    class, never a path), and the sweep goes on with the next call."""
    for chunk in batched(orphans, store.page_size, strict=False):
        try:
            counts[DELETED] += store.delete_paths(chunk)
        except Exception as error:  # counted and logged by class; the next run tries again
            counts[FAILED] += len(chunk)
            logger.warning("orphan blob delete failed", extra={"fields": error_fields(error)})


SWEEP_ORPHANS: Final = Job(
    "sweep-orphans", sweep_orphans, changes=frozenset({DELETED}), uses_store=True
)
