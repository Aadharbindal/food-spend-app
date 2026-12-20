"""The account's subject-hash history: every hash (HMAC of the normalised email) the account
has consented under (M2c-2 spec 5.5).

Supabase Auth lets a signed-in client change its email. The consent gate asks for consent again
when the token's address is not in the history, and the export and the deletion match
``consent_audit`` by every hash in it, so rows written under an old address are still found.

Runs as ``fsa_api``: every statement names the user's id. Hashes are never logged.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import LiteralString

from app.db.pool import Conn

__all__ = ["account_hashes", "has_subject_hash", "record_subject_hash"]

# A hash already recorded keeps its first time.
_RECORD: LiteralString = """
insert into public.account_subject_hashes (user_id, subject_hash, hmac_key_id, first_seen_at)
values (%(user_id)s, %(subject_hash)s, %(hmac_key_id)s, %(now)s)
on conflict (user_id, subject_hash) do nothing
"""
_ACCOUNT_HASHES: LiteralString = """
select subject_hash from public.account_subject_hashes where user_id = %s
"""
_HAS_SUBJECT_HASH: LiteralString = """
select exists (
  select 1 from public.account_subject_hashes
  where user_id = %(user_id)s and subject_hash = any(%(hashes)s)
)
"""


def record_subject_hash(
    conn: Conn, user_id: uuid.UUID, subject_hash: str, kid: str, now: datetime
) -> None:
    """Adds ``subject_hash`` (under the HMAC key ``kid``) to the account's history, first seen
    at ``now``; a hash already there is left as it is."""
    params = {"user_id": user_id, "subject_hash": subject_hash, "hmac_key_id": kid, "now": now}
    conn.execute(_RECORD, params)


def account_hashes(conn: Conn, user_id: uuid.UUID) -> frozenset[str]:
    """Every hash in the account's history (empty for a profile from before the history)."""
    return frozenset(hashed for (hashed,) in conn.execute(_ACCOUNT_HASHES, (user_id,)).fetchall())


def has_subject_hash(conn: Conn, user_id: uuid.UUID, hashes: frozenset[str]) -> bool:
    """Whether any of ``hashes`` (one address under every key of the ring) is in the account's
    history."""
    [(found,)] = conn.execute(
        _HAS_SUBJECT_HASH, {"user_id": user_id, "hashes": sorted(hashes)}
    ).fetchall()
    return bool(found)
