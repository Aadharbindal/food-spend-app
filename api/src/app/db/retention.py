"""Retention purges (M2c-2 spec 6.2 to 6.4): failed upload rows after 90 days, security events
after a year, consent_audit rows 3 years after their last event.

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

from datetime import datetime, timedelta
from typing import Final, LiteralString

from app.db.pool import Conn

__all__ = [
    "FAILED_INVOICE_AGE",
    "count_failed_invoices_to_purge",
    "purge_consent_audit",
    "purge_failed_invoices",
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

_PURGE_SECURITY_EVENTS: LiteralString = "select public.purge_security_events(%(now)s)"
_PURGE_CONSENT_AUDIT: LiteralString = "select public.purge_consent_audit(%(now)s)"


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
