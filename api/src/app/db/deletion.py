"""Deleting an account: ``DELETE /v1/me`` (M2c-1 spec 7.3, 7.11; pre-flight ruling F16).

Five steps, in this order, each idempotent, each on a short connection of its own (none is held
across the Storage or Auth calls), each followed by the fault hook:

1. ``tombstone``: under the profile lock (``lock_profile``, which admits a tombstone), set
   ``profiles.tombstoned_at``, inserting a tombstoned profile for a user who has none. From this
   commit on every other endpoint and the upload refuse the user, and an in-flight ingest ends
   in recovery. The transaction that sets the tombstone also writes the ``account_deleted``
   security event, so a retry never writes a second one (the event moved here from spec step 2;
   7.3 is a builder call). A missing profile whose insert fails its foreign key (23503) means
   another request already finished step 5: the deletion is complete and nothing else runs.
2. ``audit``: mark this account's ``consent_audit`` rows ``account_deleted_at`` (only rows not
   marked yet, so a retry updates none). Needs the email, so it runs before step 5.
3. ``shred``: delete the ``user_keys`` row. Committed before Storage and Auth are touched, so a
   later failure never leaves ciphertext next to its key. An upload that claimed before the
   tombstone may still create a key after this; step 5's cascade removes it (spec 7.11).
4. ``storage``: delete every object under ``{user_id}/``.
5. ``auth_user``: delete the Auth user (404 counts as done). The ``on delete cascade`` foreign
   keys remove every row of every user table, the profile and the key included.

The email is the one Auth holds now (the caller reads it), never a token's: Auth lets a user
change their email, and an older token's address may by now be another account's. With no email
(Auth no longer has the user) the event has no subject and step 2 marks nothing.

A failure raises out of ``delete_account`` with the earlier steps committed; repeating the call
finishes the rest. Nothing here logs: errors carry only their operation and status.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Final, LiteralString

from psycopg import errors, sql

from app.config import Settings
from app.db.consent_audit import OWN_CONSENT_AUDIT, own_consent_audit_params
from app.db.pool import Pool, read_committed_transaction
from app.db.profiles import lock_profile
from app.db.security_events import record_security_event
from app.identity import AuthAdminClient, subject_hash
from app.storage import InvoiceStore

__all__ = [
    "ACCOUNT_DELETED_EVENT",
    "DELETION_STEPS",
    "DeletionServices",
    "delete_account",
]

ACCOUNT_DELETED_EVENT = "account_deleted"
# The steps in the order they run; ``delete_account`` calls its fault hook after each.
DELETION_STEPS: Final = ("tombstone", "audit", "shred", "storage", "auth_user")


@dataclass(frozen=True)
class DeletionServices:
    """What a deletion works with: the API's pool, Storage, the Auth admin API and settings."""

    pool: Pool
    store: InvoiceStore
    auth_admin: AuthAdminClient
    settings: Settings


# Sets the tombstone unless one is set already (a retry keeps the first time), inserting the
# profile for a user who has none. A returned row means this statement set it.
_TOMBSTONE: LiteralString = """
insert into public.profiles as p (id, tombstoned_at) values (%(user_id)s, %(now)s)
on conflict (id) do update set tombstoned_at = excluded.tombstoned_at
where p.tombstoned_at is null
returning p.id
"""
_MARK_CONSENT_AUDIT = sql.SQL(
    "update public.consent_audit t set account_deleted_at = %(now)s where {own}"
).format(own=OWN_CONSENT_AUDIT)
_SHRED: LiteralString = "delete from public.user_keys where user_id = %s"


def _no_fault(_step: str) -> None:
    """The default fault hook: does nothing."""


def delete_account(
    services: DeletionServices,
    *,
    user_id: uuid.UUID,
    email: str | None,
    now: datetime,
    request_id: str,
    fault: Callable[[str], None] = _no_fault,
) -> None:
    """Runs the five steps for the account ``user_id`` (whose email in Auth is ``email``, None
    when Auth has none), or what is left of them. ``fault(step)`` runs after each step (tests
    make it raise)."""
    if not _tombstone(services, user_id, email, now, request_id):
        return  # the Auth user is gone already: everything else went with it
    fault("tombstone")
    if email is not None:
        with services.pool.connection() as conn:
            params = {**own_consent_audit_params(services.settings, user_id, email), "now": now}
            conn.execute(_MARK_CONSENT_AUDIT, params)
    fault("audit")
    with services.pool.connection() as conn:
        conn.execute(_SHRED, (user_id,))
    fault("shred")
    services.store.delete_user_prefix(user_id)
    fault("storage")
    services.auth_admin.delete_user(user_id)
    fault("auth_user")


def _tombstone(
    services: DeletionServices,
    user_id: uuid.UUID,
    email: str | None,
    now: datetime,
    request_id: str,
) -> bool:
    """Step 1. False when the Auth user no longer exists (a missing profile cannot be inserted:
    another deletion finished step 5), so there is nothing left to delete."""
    try:
        with services.pool.connection() as conn, read_committed_transaction(conn):
            # Waits for an in-flight claim or ingest of the user, as their writes wait for us.
            if lock_profile(conn, user_id) == "tombstoned":
                return True
            if conn.execute(_TOMBSTONE, {"user_id": user_id, "now": now}).fetchall():
                subject = None if email is None else subject_hash(services.settings, email)[1]
                record_security_event(conn, ACCOUNT_DELETED_EVENT, request_id, subject)
    except errors.ForeignKeyViolation:
        return False
    return True
