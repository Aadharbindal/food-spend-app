"""``fsa-jobs purge-confirm-links``, ``purge-failed``, ``purge-security-events`` and
``purge-consent-audit``: the retention purges of failed upload rows (90 days, spec 6.2),
security events (1 year, spec 6.3) and consent_audit rows (3 years after their last event, spec
6.4). Their rules and SQL are in ``app.db.retention``.

- ``purge-failed`` deletes in batches of ``--batch-size``, each its own short transaction, until
  a batch comes back short. A dry run counts the rows on the delete's own predicate.
- ``purge-security-events`` and ``purge-consent-audit`` each make one call to their purge
  function, so ``--batch-size`` does not apply. The age rule lives only in the function: a dry
  run calls it too and rolls the transaction back, so it reports exactly what a run would
  delete. The API's login may not execute either function: run with it, the job stops as a
  configuration error (exit 2), dry run or not, and deletes nothing.

A purge is one statement per batch, not one per item, so it has no per-item outcome to count
(``for_each_item`` does not apply): a statement that fails ends the run (exit 1, or 2 for a
missing grant), and a later run picks up what is left.

``purge-confirm-links`` removes the links that Gmail sent to confirm an address for order emails, a
day after they came (``app.db.inbound_addresses``), in one statement.

Counts: ``purged``, or ``would_purge`` on a dry run.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import datetime
from typing import Final

from app.db import retention
from app.db.inbound_addresses import (
    clear_expired_confirm_links,
    count_expired_confirm_links,
)
from app.db.pool import Conn
from app.jobs.runner import PURGED, WOULD_PURGE, Job, JobContext, in_transaction

__all__ = [
    "PURGE_CONFIRM_LINKS",
    "PURGE_CONSENT_AUDIT",
    "PURGE_FAILED",
    "PURGE_SECURITY_EVENTS",
    "purge_confirm_links",
    "purge_consent_audit",
    "purge_failed",
    "purge_security_events",
]

# A purge function of ``app.db.retention``: `(conn, now)` -> how many rows it deleted.
type PurgeFunction = Callable[[Conn, datetime], int]


def purge_failed(context: JobContext, counts: Counter[str]) -> None:
    """Deletes the expired failed rows batch by batch (``purged``); on a dry run counts them
    (``would_purge``)."""
    now = context.clock()
    if context.dry_run:
        counts[WOULD_PURGE] += in_transaction(
            context, lambda conn: retention.count_failed_invoices_to_purge(conn, now)
        )
        return
    while True:
        purged = in_transaction(
            context, lambda conn: retention.purge_failed_invoices(conn, now, context.batch_size)
        )
        counts[PURGED] += purged
        if purged < context.batch_size:
            return


def purge_security_events(context: JobContext, counts: Counter[str]) -> None:
    """Deletes the security events more than a year old (``purged``); on a dry run reports how
    many it would (``would_purge``)."""
    _call_purge_function(context, counts, retention.purge_security_events)


def purge_consent_audit(context: JobContext, counts: Counter[str]) -> None:
    """Deletes the consent_audit rows 3 years past their last event (``purged``); on a dry run
    reports how many it would (``would_purge``)."""
    _call_purge_function(context, counts, retention.purge_consent_audit)


def purge_confirm_links(context: JobContext, counts: Counter[str]) -> None:
    """Removes Gmail's links to confirm an address for order emails whose day has passed
    (``purged``); on a dry run counts them (``would_purge``)."""
    now = context.clock()
    if context.dry_run:
        count = in_transaction(context, lambda conn: count_expired_confirm_links(conn, now))
        counts[WOULD_PURGE] += count
    else:
        count = in_transaction(context, lambda conn: clear_expired_confirm_links(conn, now))
        counts[PURGED] += count


def _call_purge_function(context: JobContext, counts: Counter[str], purge: PurgeFunction) -> None:
    """Calls ``purge`` once as of the run's clock. On a dry run the call is rolled back and its
    count reported as ``would_purge``."""
    now = context.clock()
    purged = in_transaction(context, lambda conn: purge(conn, now), roll_back=context.dry_run)
    counts[WOULD_PURGE if context.dry_run else PURGED] += purged


PURGE_CONFIRM_LINKS: Final = Job(
    "purge-confirm-links", purge_confirm_links, changes=frozenset({PURGED})
)
PURGE_FAILED: Final = Job("purge-failed", purge_failed, changes=frozenset({PURGED}))
PURGE_SECURITY_EVENTS: Final = Job(
    "purge-security-events", purge_security_events, changes=frozenset({PURGED})
)
PURGE_CONSENT_AUDIT: Final = Job(
    "purge-consent-audit", purge_consent_audit, changes=frozenset({PURGED})
)
