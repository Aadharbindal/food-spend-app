"""Retention purges (M2c-2 spec 6.2 and 6.3): failed upload rows after 90 days, security events
after a year. Each delete has a count on the same predicate, for a dry run.

- Failed rows are deleted here, in batches: the jobs' role inherits the API's DELETE on
  ``invoices``. A failed row never has a stored PDF (M2 design 7.9), so there is no blob to
  remove; a stray one is ``sweep-orphans``' job.
- Security events are deleted only by ``public.purge_security_events(p_now)``, a SECURITY
  DEFINER function the jobs' role alone may execute (``*_retention_purges.sql``). The age is
  fixed in that function and measured from ``least(p_now, now())``, so a caller can only keep
  more.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Final, LiteralString

from app.db.pool import Conn

__all__ = [
    "FAILED_INVOICE_AGE",
    "count_failed_invoices_to_purge",
    "count_security_events_to_purge",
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
# The function's own predicate, for a dry run (which calls no function). Kept in step with
# public.purge_security_events; the dry-run and purge tests run both on the same boundary rows.
_COUNT_SECURITY_EVENTS: LiteralString = (
    "select count(*) from public.security_events"
    " where at < least(%(now)s, now()) - interval '1 year'"
)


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
    [(purged,)] = conn.execute(_PURGE_SECURITY_EVENTS, {"now": now}).fetchall()
    return purged


def count_security_events_to_purge(conn: Conn, now: datetime) -> int:
    """How many events ``purge_security_events`` would delete."""
    [(count,)] = conn.execute(_COUNT_SECURITY_EVENTS, {"now": now}).fetchall()
    return count
