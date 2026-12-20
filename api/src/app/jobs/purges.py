"""``fsa-jobs purge-failed`` and ``fsa-jobs purge-security-events``: the retention purges of
failed upload rows (90 days, spec 6.2) and security events (1 year, spec 6.3). The rules and
SQL are in ``app.db.retention``.

- ``purge-failed`` deletes in batches of ``--batch-size``, each its own short transaction, until
  a batch comes back short.
- ``purge-security-events`` makes one call to the purge function, so ``--batch-size`` does not
  apply. The API's login may not execute that function: run with it, the job stops as a
  configuration error (exit 2) and deletes nothing.

A purge is one statement per batch, not one per item, so it has no per-item outcome to count
(``for_each_item`` does not apply): a statement that fails ends the run (exit 1, or 2 for a
missing grant), and a later run picks up what is left.

A dry run counts the rows on the same predicate and calls no delete or purge function.

Counts: ``purged``, or ``would_purge`` on a dry run.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import Final

from app.db import retention
from app.db.pool import Conn, read_committed_transaction
from app.jobs.runner import Job, JobContext

__all__ = [
    "PURGED",
    "PURGE_FAILED",
    "PURGE_SECURITY_EVENTS",
    "WOULD_PURGE",
    "purge_failed",
    "purge_security_events",
]

PURGED: Final = "purged"
WOULD_PURGE: Final = "would_purge"


def purge_failed(context: JobContext, counts: Counter[str]) -> None:
    """Deletes the expired failed rows batch by batch (``purged``); on a dry run counts them
    (``would_purge``)."""
    now = context.clock()
    if context.dry_run:
        counts[WOULD_PURGE] += _in_transaction(
            context, lambda conn: retention.count_failed_invoices_to_purge(conn, now)
        )
        return
    while True:
        purged = _in_transaction(
            context, lambda conn: retention.purge_failed_invoices(conn, now, context.batch_size)
        )
        counts[PURGED] += purged
        if purged < context.batch_size:
            return


def purge_security_events(context: JobContext, counts: Counter[str]) -> None:
    """Deletes the security events more than a year old (``purged``); on a dry run counts them
    (``would_purge``)."""
    now = context.clock()
    if context.dry_run:
        counts[WOULD_PURGE] += _in_transaction(
            context, lambda conn: retention.count_security_events_to_purge(conn, now)
        )
    else:
        counts[PURGED] += _in_transaction(
            context, lambda conn: retention.purge_security_events(conn, now)
        )


def _in_transaction(context: JobContext, statement: Callable[[Conn], int]) -> int:
    """Runs ``statement`` in a short READ COMMITTED transaction of its own on a pooled
    connection, returned to the pool when it commits."""
    with context.pool.connection() as conn, read_committed_transaction(conn):
        return statement(conn)


PURGE_FAILED: Final = Job("purge-failed", purge_failed, changes=frozenset({PURGED}))
PURGE_SECURITY_EVENTS: Final = Job(
    "purge-security-events", purge_security_events, changes=frozenset({PURGED})
)
