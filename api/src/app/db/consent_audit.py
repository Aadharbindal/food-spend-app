"""Which ``consent_audit`` rows are this account's: the export reads them (M2c-1 spec 7.2) and
the account deletion marks them (spec 7.3 step 2).

``consent_audit`` has no user id and outlives its account: an email used again by a later
account has the same subject hash. Only this account's rows are its own (spec 7.1, 7.2): rows a
deletion marked are a former account's, and so is any row older than this account's profile (an
account deleted outside ``DELETE /v1/me`` is not marked). Consent is recorded in the same
transaction as the profile upsert, so the account's first row is never older.

An account with a hash history (``app.db.subject_hashes``, M2c-2 spec 5.5) owns a row only when
the row's hash is in the history and the row was written inside one of that hash's windows
(``first_seen_at <= created_at < last_seen_at``, open-ended while the window is open). Rows
written under an old address count, and so do rows from before a key rotation (each key's hash
is recorded); rows a later holder of the same address wrote do not. A consent's audit row and
the window it opens take the same transaction time, so the row is in its own window.

An account with an empty history owns no row. Every consent records its hash in the history
(``record_consent``), so only a profile that never consented has none, and it wrote no row.

Runs as ``fsa_api`` (global constraints): the predicate is bound to the user's id and hashes.
"""

from __future__ import annotations

import uuid

from psycopg import sql

__all__ = ["OWN_CONSENT_AUDIT", "own_consent_audit_params"]

# The rows of ``public.consent_audit t`` that belong to the account; its parameters are
# ``own_consent_audit_params``. ``hashes`` (the account's history, ``account_hashes``) narrows
# the rows by the subject-hash index first.
OWN_CONSENT_AUDIT = sql.SQL(
    "t.subject_hash = any(%(hashes)s) and t.account_deleted_at is null"
    " and t.created_at >= (select p.created_at from public.profiles p where p.id = %(user_id)s)"
    " and exists ("
    "   select 1 from public.account_subject_hashes h"
    "   where h.user_id = %(user_id)s and h.subject_hash = t.subject_hash"
    "     and t.created_at >= h.first_seen_at"
    "     and t.created_at < coalesce(h.last_seen_at, 'infinity')"
    " )"
)


def own_consent_audit_params(user_id: uuid.UUID, hashes: frozenset[str]) -> dict[str, object]:
    """The parameters ``OWN_CONSENT_AUDIT`` names, for the account ``user_id`` whose hash
    history is ``hashes`` (``account_hashes``)."""
    return {"user_id": user_id, "hashes": sorted(hashes)}
