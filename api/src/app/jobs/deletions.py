"""``fsa-jobs finish-deletions``: finish the account deletions that were interrupted (M2c-1 spec
7.3, M2c-2 spec 6.7).

A ``DELETE /v1/me`` that fails after its tombstone (a crash, a Storage or Auth outage) leaves the
account refused everywhere but not yet gone; its caller may never retry. Every profile
tombstoned more than an hour ago (``app.db.deletion.UNFINISHED_AFTER``: no request is still
running it) is a candidate. Candidates are read in pages of ``--batch-size``, by user id, on a
pooled connection that goes back before any of them is handled. For each one, the job:

1. reads the email Auth holds now (``user_email``; None when Auth no longer has the user);
2. runs ``app.db.deletion.delete_account`` with it, ``request_id`` ``"job:finish-deletions"``.

Every step is idempotent, so running the steps again finishes whatever is left: the tombstone
step finds the tombstone set (no second ``account_deleted`` event) and writes the deletion-ledger
entry with the stored tombstone time; the audit step marks only unmarked rows; the shred step
removes a data key an in-flight upload re-created after the first shred; the Storage prefix
and the Auth user are deleted (404 counts as done). An Auth user that is gone by the time the
item is handled (``profiles.id`` cascades from ``auth.users``, so a candidate has one when it
is selected) counts as done: there is nothing left to delete.

Counts, one per candidate:

- ``finished``: ``delete_account`` returned (the account is gone);
- ``failed``: it raised (logged by class); the earlier steps stay done and the next run
  finishes the rest;
- ``would_finish``: on a dry run, each candidate; nothing is read from Auth or written.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Iterator
from datetime import datetime
from typing import Final

from app.db.deletion import DeletionServices, delete_account, unfinished_deletions
from app.jobs.runner import Job, JobContext, for_each_item

__all__ = [
    "FINISHED",
    "FINISH_DELETIONS",
    "REQUEST_ID",
    "WOULD_FINISH",
    "finish_deletions",
    "inject_fault",
]

FINISHED: Final = "finished"
WOULD_FINISH: Final = "would_finish"
# The request id of what the job's deletions write (their security events).
REQUEST_ID: Final = "job:finish-deletions"


def inject_fault(point: str) -> None:
    """Fault-injection hook, called at ``"candidate"`` right after each page of candidates is
    read. It does nothing; tests replace it (to delete an Auth user meanwhile, say)."""


def finish_deletions(context: JobContext, counts: Counter[str]) -> None:
    """Finishes every deletion tombstoned more than an hour before the run's clock, page by
    page; on a dry run only counts them (``would_finish``)."""
    now = context.clock()
    services = DeletionServices(
        pool=context.pool,
        store=context.require_store(),
        ledger=context.require_ledger(),
        auth_admin=context.require_auth_admin(),
        settings=context.settings,
    )
    for page in _candidate_pages(context, now):
        inject_fault("candidate")
        if context.dry_run:
            counts[WOULD_FINISH] += len(page)
        else:
            for_each_item(page, lambda user_id: _finish_one(services, now, user_id), counts)


def _candidate_pages(context: JobContext, now: datetime) -> Iterator[list[uuid.UUID]]:
    """The candidates in pages of ``batch_size``, by user id. Each page is read on a pooled
    connection that goes back to the pool before the page is handled. Keyset pages: a
    candidate that fails stays a candidate, and must not be read again in this run."""
    after: uuid.UUID | None = None
    while True:
        with context.pool.connection() as conn:
            page = unfinished_deletions(conn, now, context.batch_size, after=after)
        if page:
            yield page
        if len(page) < context.batch_size:
            return
        after = page[-1]


def _finish_one(services: DeletionServices, now: datetime, user_id: uuid.UUID) -> str:
    """Runs what is left of one account's deletion, with the email Auth holds now. An error
    propagates (``for_each_item`` counts it ``failed``)."""
    email = services.auth_admin.user_email(user_id)
    delete_account(services, user_id=user_id, email=email, now=now, request_id=REQUEST_ID)
    return FINISHED


FINISH_DELETIONS: Final = Job(
    "finish-deletions",
    finish_deletions,
    changes=frozenset({FINISHED}),
    uses_store=True,
    uses_auth_admin=True,
    uses_ledger=True,
)
