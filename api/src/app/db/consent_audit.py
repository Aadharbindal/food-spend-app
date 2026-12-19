"""Which ``consent_audit`` rows are this account's: the export reads them (M2c-1 spec 7.2) and
the account deletion marks them (spec 7.3 step 2).

``consent_audit`` has no user id and outlives its account: an email used again by a later
account has the same subject hash. Only this account's rows are its own (spec 7.1, 7.2): rows a
deletion marked are a former account's, and so is any row older than this account's profile (an
account deleted outside ``DELETE /v1/me`` is not marked). Consent is recorded in the same
transaction as the profile upsert, so the account's first row is never older. The hashes are
taken under every key of the HMAC ring (spec 7.11), so rows from before a key rotation count.

Runs as ``fsa_api`` (global constraints): the predicate is bound to the user's id and hashes.
"""

from __future__ import annotations

import uuid

from psycopg import sql

from app.config import Settings
from app.identity import subject_hashes

__all__ = ["OWN_CONSENT_AUDIT", "own_consent_audit_params"]

# The rows of ``public.consent_audit t`` that belong to the account; its parameters are
# ``own_consent_audit_params``.
OWN_CONSENT_AUDIT = sql.SQL(
    "t.subject_hash = any(%(subject_hashes)s) and t.account_deleted_at is null"
    " and t.created_at >= (select p.created_at from public.profiles p where p.id = %(user_id)s)"
)


def own_consent_audit_params(
    settings: Settings, user_id: uuid.UUID, email: str
) -> dict[str, object]:
    """The parameters ``OWN_CONSENT_AUDIT`` names, for the account ``user_id`` with ``email``."""
    return {"user_id": user_id, "subject_hashes": sorted(subject_hashes(settings, email))}
