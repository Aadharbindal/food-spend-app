"""The account-deletion jobs: ``finish-deletions`` (M2c-1 spec 7.3, M2c-2 spec 6.7), and
``replay-deletions`` and ``purge-deletion-ledger`` (M2c-2 spec 6.13).

``fsa-jobs finish-deletions`` finishes the account deletions that were interrupted.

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

``fsa-jobs replay-deletions`` runs after a database restore (the breach runbook makes it a
mandatory step): a restore rewinds every table, so an account deleted after the backup was taken
is back. The deletion ledger lives outside the database (``app.storage.ledger``), so it still
names every such account. The job lists the ledger's names and, for each one whose Auth user
exists (``profiles.id`` cascades from ``auth.users``, so a restored profile always comes with its
Auth user), runs ``delete_account`` with the email Auth holds now, ``request_id``
``"job:replay-deletions"``: its tombstone step tombstones the restored profile (writing a new
``account_deleted`` event: the restore rewound the first one) and its ledger put keeps the first
deletion time, so a replay never extends the entry's retention. Entries are never removed here.
It reads only the names, not the bodies: a listed user id is the record of a deletion. A
deletion still in flight (its route between the ledger put and step 5) is run again alongside
it; every step is idempotent, so that is harmless.

Counts, one per ledger object:

- ``replayed``: the account was back and ``delete_account`` deleted it again;
- ``already_gone``: Auth has no such user (the usual case: no restore brought it back);
- ``would_replay``: on a dry run, each account that is back (Auth is read, nothing written);
- ``failed``: the name is not a user id (nothing this app writes; ``ValueError``), or a step
  raised; logged by class, and the run exits 1 so an operator looks.

``fsa-jobs purge-deletion-ledger`` (daily) removes every entry whose deletion time is older than
the backup window plus 30 days (``ledger_retention``): no restore can bring such an account back.
Exactly that old is kept. Counts, one per ledger object: ``removed``; ``kept`` (younger);
``already_gone`` (removed by someone else between the listing and its read or its remove);
``would_remove`` on a dry run; ``failed`` for an object that cannot be aged (a name that is not a
user id, or a body that is not a deletion time: it is kept, and the run exits 1).

Neither job selects in batches: each lists the ledger once (in Storage pages) and handles the
objects one by one, so ``--batch-size`` does not apply.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Final

from app.config import Settings
from app.db.deletion import DeletionServices, delete_account, unfinished_deletions
from app.jobs.runner import Job, JobContext, for_each_item
from app.storage import DeletionLedger, entry_user_id

__all__ = [
    "ALREADY_GONE",
    "FINISHED",
    "FINISH_DELETIONS",
    "KEPT",
    "LEDGER_GRACE",
    "PURGE_DELETION_LEDGER",
    "REMOVED",
    "REPLAYED",
    "REPLAY_DELETIONS",
    "REPLAY_REQUEST_ID",
    "REQUEST_ID",
    "WOULD_FINISH",
    "WOULD_REMOVE",
    "WOULD_REPLAY",
    "finish_deletions",
    "inject_fault",
    "ledger_retention",
    "purge_deletion_ledger",
    "replay_deletions",
]

FINISHED: Final = "finished"
WOULD_FINISH: Final = "would_finish"
REPLAYED: Final = "replayed"
WOULD_REPLAY: Final = "would_replay"
# Nothing left to do for the item: the account (or the ledger entry) is gone already.
ALREADY_GONE: Final = "already_gone"
REMOVED: Final = "removed"
KEPT: Final = "kept"
WOULD_REMOVE: Final = "would_remove"
# The request id of what the jobs' deletions write (their security events).
REQUEST_ID: Final = "job:finish-deletions"
REPLAY_REQUEST_ID: Final = "job:replay-deletions"
# How long past the backup window a ledger entry is kept (spec 6.13).
LEDGER_GRACE: Final = timedelta(days=30)


def inject_fault(point: str) -> None:
    """Fault-injection hook, called at ``"candidate"`` right after each page of candidates is
    read. It does nothing; tests replace it (to delete an Auth user meanwhile, say)."""


def finish_deletions(context: JobContext, counts: Counter[str]) -> None:
    """Finishes every deletion tombstoned more than an hour before the run's clock, page by
    page; on a dry run only counts them (``would_finish``)."""
    now = context.clock()
    services = _deletion_services(context)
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


def replay_deletions(context: JobContext, counts: Counter[str]) -> None:
    """Deletes again every account the ledger names that a restore brought back; on a dry run
    only counts them (``would_replay``)."""
    now = context.clock()
    services = _deletion_services(context)
    for_each_item(
        services.ledger.names(),
        lambda name: _replay_one(services, now, context.dry_run, name),
        counts,
    )


def _replay_one(services: DeletionServices, now: datetime, dry_run: bool, name: str) -> str:
    """Replays the deletion the ledger object ``name`` records, if its account is back. An
    error propagates (``for_each_item`` counts it ``failed``)."""
    user_id = entry_user_id(name)
    user = services.auth_admin.find_user(user_id)
    if user is None:
        return ALREADY_GONE
    if dry_run:
        return WOULD_REPLAY
    deleted = delete_account(
        services, user_id=user_id, email=user.email, now=now, request_id=REPLAY_REQUEST_ID
    )
    # Not deleted: the Auth user went between the lookup and the tombstone (another deletion).
    return REPLAYED if deleted else ALREADY_GONE


def ledger_retention(settings: Settings) -> timedelta:
    """How long a ledger entry is kept: the backup window plus ``LEDGER_GRACE``."""
    return timedelta(days=settings.backup_window_days) + LEDGER_GRACE


def purge_deletion_ledger(context: JobContext, counts: Counter[str]) -> None:
    """Removes every ledger entry deleted more than ``ledger_retention`` before the run's clock;
    on a dry run only counts them (``would_remove``)."""
    ledger = context.require_ledger()
    cutoff = context.clock() - ledger_retention(context.settings)
    for_each_item(
        ledger.names(),
        lambda name: _purge_one(ledger, cutoff, context.dry_run, name),
        counts,
    )


def _purge_one(ledger: DeletionLedger, cutoff: datetime, dry_run: bool, name: str) -> str:
    """Removes the entry ``name`` if it was deleted before ``cutoff``. An entry that cannot be
    read raises (``for_each_item`` counts it ``failed``) and is kept."""
    entry = ledger.entry(name)
    if entry is None:
        return ALREADY_GONE
    if entry.deleted_at >= cutoff:
        return KEPT
    if dry_run:
        return WOULD_REMOVE
    return REMOVED if ledger.remove([entry.user_id]) else ALREADY_GONE


def _deletion_services(context: JobContext) -> DeletionServices:
    """What ``delete_account`` works with, from a context whose job declares the store, the
    ledger and the Auth admin API."""
    return DeletionServices(
        pool=context.pool,
        store=context.require_store(),
        ledger=context.require_ledger(),
        auth_admin=context.require_auth_admin(),
        settings=context.settings,
    )


FINISH_DELETIONS: Final = Job(
    "finish-deletions",
    finish_deletions,
    changes=frozenset({FINISHED}),
    uses_store=True,
    uses_auth_admin=True,
    uses_ledger=True,
)

REPLAY_DELETIONS: Final = Job(
    "replay-deletions",
    replay_deletions,
    changes=frozenset({REPLAYED}),
    uses_store=True,
    uses_auth_admin=True,
    uses_ledger=True,
)

PURGE_DELETION_LEDGER: Final = Job(
    "purge-deletion-ledger",
    purge_deletion_ledger,
    changes=frozenset({REMOVED}),
    uses_ledger=True,
)
