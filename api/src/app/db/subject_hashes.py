"""The account's subject-hash history: each hash (HMAC of the normalised email) the account
consented under, with the window in which the account held that address (M2c-2 spec 5.5).

Supabase Auth lets a signed-in client change its email. The consent gate asks for consent again
when the token's address is not in the history, and the export and the deletion match
``consent_audit`` rows inside the account's windows only (``app.db.consent_audit``), so rows
written under an old address are found, and rows a later holder of that address wrote are not.

A window opens when the account records the hash and closes (``last_seen_at``) when the account
records another hash or another account records the same one. Every time is the database
``now()`` of the recording transaction, the time the consent's own rows take, so a consent's
audit row always falls in the window it opens.

Runs as ``fsa_api``: every statement names the user's id. Hashes are never logged.
"""

from __future__ import annotations

import uuid
from typing import LiteralString

from app.db.pool import Conn

__all__ = ["account_hashes", "has_subject_hash", "record_subject_hash"]

# One statement, so its three parts share one now() and one snapshot:
# - close the account's other open windows (it holds a new address now);
# - close every other account's open window for this hash (the address is no longer theirs);
# - open a window for the hash unless the account has one open already.
# The callers hold the profile lock, so two recordings for one account never race; the partial
# unique index (one open window per account and hash) backs that up.
_RECORD: LiteralString = """
with close_own_others as (
  update public.account_subject_hashes set last_seen_at = now()
  where user_id = %(user_id)s and subject_hash <> %(subject_hash)s and last_seen_at is null
),
close_other_accounts as (
  update public.account_subject_hashes set last_seen_at = now()
  where subject_hash = %(subject_hash)s and user_id <> %(user_id)s and last_seen_at is null
)
insert into public.account_subject_hashes (user_id, subject_hash, hmac_key_id, first_seen_at)
select %(user_id)s, %(subject_hash)s, %(hmac_key_id)s, now()
where not exists (
  select 1 from public.account_subject_hashes
  where user_id = %(user_id)s and subject_hash = %(subject_hash)s and last_seen_at is null
)
"""
_ACCOUNT_HASHES: LiteralString = """
select distinct subject_hash from public.account_subject_hashes where user_id = %s
"""
_HAS_SUBJECT_HASH: LiteralString = """
select exists (
  select 1 from public.account_subject_hashes
  where user_id = %(user_id)s and subject_hash = any(%(hashes)s)
)
"""


def record_subject_hash(conn: Conn, user_id: uuid.UUID, subject_hash: str, kid: str) -> None:
    """Records that the account ``user_id`` holds the address hashed as ``subject_hash`` (under
    the HMAC key ``kid``) from now on: it opens a window for the hash (unless one is open),
    closes the account's other open windows and closes every other account's open window for
    the hash. Call it with the address Auth holds now, under the profile lock."""
    params = {"user_id": user_id, "subject_hash": subject_hash, "hmac_key_id": kid}
    conn.execute(_RECORD, params)


def account_hashes(conn: Conn, user_id: uuid.UUID) -> frozenset[str]:
    """Every hash in the account's history, in any window (empty for a profile from before the
    history)."""
    return frozenset(hashed for (hashed,) in conn.execute(_ACCOUNT_HASHES, (user_id,)).fetchall())


def has_subject_hash(conn: Conn, user_id: uuid.UUID, hashes: frozenset[str]) -> bool:
    """Whether any of ``hashes`` (one address under every key of the ring) is in the account's
    history, in any window."""
    [(found,)] = conn.execute(
        _HAS_SUBJECT_HASH, {"user_id": user_id, "hashes": sorted(hashes)}
    ).fetchall()
    return bool(found)
