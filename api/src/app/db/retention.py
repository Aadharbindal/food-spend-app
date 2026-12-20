"""Retention purges (M2c-2 spec 6.1 to 6.4): invoice PDFs once no longer held, failed upload
rows after 90 days, security events after a year, consent_audit rows 3 years after their last
event.

- An invoice PDF is purged once ``public.pdf_held_until`` (migration
  ``20261214130000_feedback_pin_time.sql``, the one definition of "held") is null: its 30-day
  retention and any feedback pin have ended. ``pdfs_to_purge`` lists the candidates;
  ``purge_pdf`` marks one row (``pdf_deleted_at``, ``storage_path`` null) under the profile lock
  after checking again, and the caller deletes the blob once that has committed
  (``app.jobs.purge_pdfs``).

- Failed rows are deleted here, in batches: the jobs' role inherits the API's DELETE on
  ``invoices``. A failed row never has a stored PDF (M2 design 7.9), so there is no blob to
  remove; a stray one is ``sweep-orphans``' job. A dry run counts on the same predicate.
- Security events and consent_audit rows are deleted only by a SECURITY DEFINER function the
  jobs' role alone may execute: ``public.purge_security_events(p_now)``
  (``*_retention_purges.sql``) and ``public.purge_consent_audit(p_now)``
  (``*_consent_audit_purge.sql``). The age is fixed in each function and measured from
  ``least(p_now, now())``, so a caller can only keep more. The rule lives only there: a dry run
  calls the function and rolls it back (``app.jobs.purges``).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final, LiteralString

from app.db.pool import Conn
from app.db.profiles import lock_live_profile

__all__ = [
    "FAILED_INVOICE_AGE",
    "PdfKept",
    "PurgedPdf",
    "count_failed_invoices_to_purge",
    "pdfs_to_purge",
    "purge_consent_audit",
    "purge_failed_invoices",
    "purge_pdf",
    "purge_security_events",
]

# A failed upload row older than this is deleted.
FAILED_INVOICE_AGE: Final = timedelta(days=90)

# A SQL predicate on public.invoices: failed rows uploaded before ``cutoff``. A retry of the same
# file re-claims its failed row (``processing``, a new ``uploaded_at``), so the delete repeats it
# on the outer statement: a row claimed while the batch waits is no longer a match.
_EXPIRED_FAILED: LiteralString = "status = 'failed' and uploaded_at < %(cutoff)s"

# S608: _EXPIRED_FAILED is a fixed SQL fragment (a LiteralString constant); every value is a
# bound parameter.
_DELETE_FAILED_BATCH: LiteralString = (
    "delete from public.invoices where "  # noqa: S608
    + _EXPIRED_FAILED
    + " and id in (select id from public.invoices where "
    + _EXPIRED_FAILED
    + " order by uploaded_at limit %(limit)s)"
)
_COUNT_FAILED: LiteralString = "select count(*) from public.invoices where " + _EXPIRED_FAILED  # noqa: S608

# An invoice whose PDF is still stored but no longer held at %(now)s. `pdf_held_until` is also
# null for a PDF that is already gone, hence the first two predicates.
_KEPT_PDF: LiteralString = "storage_path is not null and pdf_deleted_at is null"
_PURGEABLE_PDF: LiteralString = (
    _KEPT_PDF + " and public.pdf_held_until(id, user_id, %(now)s) is null"
)
# Keyset paging by id: a candidate the job skips (held again, tombstoned, failed) stays a
# candidate, so paging by offset or "until none are left" would see it again.
_PDFS_TO_PURGE: LiteralString = (
    "select id, user_id from public.invoices where "  # noqa: S608
    + _PURGEABLE_PDF
    + " and id > %(after)s order by id limit %(limit)s"
)
# FOR NO KEY UPDATE, like the feedback pin's own lock on the invoice: the path read here is the
# one the update below replaces (RETURNING would give the new, null path).
_LOCK_KEPT_PDF: LiteralString = (
    "select storage_path from public.invoices"  # noqa: S608
    " where id = %(invoice_id)s and user_id = %(user_id)s and " + _KEPT_PDF + " for no key update"
)
_HELD_UNTIL: LiteralString = "select public.pdf_held_until(%(invoice_id)s, %(user_id)s, %(now)s)"
_MARK_PDF_DELETED: LiteralString = (
    "update public.invoices set pdf_deleted_at = %(now)s, storage_path = null"
    " where id = %(invoice_id)s and user_id = %(user_id)s"
)
# Below every UUID: the first page starts here.
_FIRST_PAGE: Final = uuid.UUID(int=0)

_PURGE_SECURITY_EVENTS: LiteralString = "select public.purge_security_events(%(now)s)"
_PURGE_CONSENT_AUDIT: LiteralString = "select public.purge_consent_audit(%(now)s)"


@dataclass(frozen=True)
class PurgedPdf:
    """``purge_pdf`` marked the row: the blob path it named, for the caller to delete."""

    path: str


class PdfKept(StrEnum):
    """Why ``purge_pdf`` changed nothing (the values are the job's count names)."""

    # A feedback pin made after the listing holds the PDF again.
    HELD_AGAIN = "held_again"
    # Purged by another run, or the invoice deleted, after the listing.
    ALREADY_GONE = "already_gone"


def pdfs_to_purge(
    conn: Conn, now: datetime, limit: int, *, after: uuid.UUID | None = None
) -> list[tuple[uuid.UUID, uuid.UUID]]:
    """Up to ``limit`` ``(invoice_id, user_id)`` pairs whose PDF is still stored but no longer
    held at ``now``, in id order, from after the invoice id ``after`` (the last one of the
    previous page; None for the first page)."""
    params = {"now": now, "limit": limit, "after": after or _FIRST_PAGE}
    return [(invoice_id, user_id) for invoice_id, user_id in conn.execute(_PDFS_TO_PURGE, params)]


def purge_pdf(
    conn: Conn, user_id: uuid.UUID, invoice_id: uuid.UUID, now: datetime
) -> PurgedPdf | PdfKept:
    """Marks the invoice's PDF deleted as of ``now`` (``pdf_deleted_at``, ``storage_path`` null)
    and returns the blob path it named (``PurgedPdf``), for the caller to delete once this
    commits. Runs in the
    caller's READ COMMITTED transaction (``read_committed_transaction``).

    It takes the profile lock first, the lock a feedback pin and an account deletion take, so a
    pin committed while it waited is seen by the check after it. ``Tombstoned`` if the account
    is being deleted (the caller rolls back; the deletion owns the PDF). ``PdfKept``, changing
    nothing, when the PDF is held again or already gone (purged, or the invoice deleted)."""
    lock_live_profile(conn, user_id)
    params = {"invoice_id": invoice_id, "user_id": user_id, "now": now}
    row = conn.execute(_LOCK_KEPT_PDF, params).fetchone()
    if row is None:
        return PdfKept.ALREADY_GONE
    [(held_until,)] = conn.execute(_HELD_UNTIL, params).fetchall()
    if held_until is not None:
        return PdfKept.HELD_AGAIN
    conn.execute(_MARK_PDF_DELETED, params)
    return PurgedPdf(row[0])


def purge_failed_invoices(conn: Conn, now: datetime, limit: int) -> int:
    """Deletes up to ``limit`` failed rows uploaded more than 90 days before ``now``, oldest
    first, and returns how many."""
    params = {"cutoff": now - FAILED_INVOICE_AGE, "limit": limit}
    return conn.execute(_DELETE_FAILED_BATCH, params).rowcount


def count_failed_invoices_to_purge(conn: Conn, now: datetime) -> int:
    """How many rows ``purge_failed_invoices`` would delete in all."""
    [(count,)] = conn.execute(_COUNT_FAILED, {"cutoff": now - FAILED_INVOICE_AGE}).fetchall()
    return count


def purge_security_events(conn: Conn, now: datetime) -> int:
    """Deletes the security events more than a year old (as of ``now``, or the database's
    ``now()`` if earlier) and returns how many. ``InsufficientPrivilege`` unless the login is a
    member of ``fsa_jobs``."""
    return _call_purge(conn, _PURGE_SECURITY_EVENTS, now)


def purge_consent_audit(conn: Conn, now: datetime) -> int:
    """Deletes the consent_audit rows whose last event (granted, withdrawn or account deleted)
    is more than 3 years old (as of ``now``, or the database's ``now()`` if earlier) and returns
    how many. ``InsufficientPrivilege`` unless the login is a member of ``fsa_jobs``."""
    return _call_purge(conn, _PURGE_CONSENT_AUDIT, now)


def _call_purge(conn: Conn, call: LiteralString, now: datetime) -> int:
    """Calls a purge function (``call`` binds ``now``) and returns the count it reports."""
    [(purged,)] = conn.execute(call, {"now": now}).fetchall()
    return purged
