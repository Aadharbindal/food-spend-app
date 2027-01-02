"""Each account's address for order emails (``public.inbound_addresses``, orders-by-email design).

All accounts share one address at the receiving service, told apart by a secret word. Only its
SHA-256 is stored (it has 128 random bits, so the hash needs no key). An account has at most one; a
new one replaces it, and the old one is nobody's from that commit on.

Gmail asks an address before it forwards to it. The link it sends is kept for a day at most, for
the app to show (``keep_confirm_link``, ``clear_expired_confirm_links``).
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Final, LiteralString

from app.db.pool import Conn
from app.db.profiles import lock_live_profile

__all__ = [
    "CONFIRM_LINK_KEPT",
    "InboundAccount",
    "InboundAddress",
    "account_of_word",
    "clear_expired_confirm_links",
    "count_expired_confirm_links",
    "keep_confirm_link",
    "note_order",
    "read_address",
    "remove_address",
    "replace_address",
]

CONFIRM_LINK_KEPT: Final = timedelta(days=1)


@dataclass(frozen=True)
class InboundAddress:
    """What the app shows of an account's address. The address itself is not known any more."""

    created_at: datetime
    last_order_at: datetime | None
    confirm_url: str | None = field(repr=False)


@dataclass(frozen=True)
class InboundAccount:
    user_id: uuid.UUID
    # Whether it accepted the notice in force: without that nothing may be read for it.
    consented: bool


_REPLACE: LiteralString = """
insert into public.inbound_addresses (user_id, word_hash, created_at)
values (%(user_id)s, %(word_hash)s, %(now)s)
on conflict (user_id) do update set
  word_hash = excluded.word_hash, created_at = excluded.created_at,
  last_order_at = null, confirm_url = null, confirm_until = null
"""
_READ: LiteralString = """
select created_at, last_order_at, case when confirm_until > %(now)s then confirm_url end
from public.inbound_addresses where user_id = %(user_id)s
"""
_ACCOUNT: LiteralString = """
select a.user_id, coalesce(p.consent_version = %(notice_version)s, false)
from public.inbound_addresses a join public.profiles p on p.id = a.user_id
where a.word_hash = %(word_hash)s and p.tombstoned_at is null
"""
_KEEP_LINK: LiteralString = """
update public.inbound_addresses set confirm_url = %(url)s, confirm_until = %(until)s
where user_id = %(user_id)s
"""
# An order that came in also says that the address was confirmed.
_NOTE_ORDER: LiteralString = """
update public.inbound_addresses
set last_order_at = %(now)s, confirm_url = null, confirm_until = null
where user_id = %(user_id)s
"""
_CLEAR_EXPIRED: LiteralString = """
update public.inbound_addresses set confirm_url = null, confirm_until = null
where confirm_until <= %(now)s
"""
_COUNT_EXPIRED: LiteralString = """
select count(*) from public.inbound_addresses where confirm_until <= %(now)s
"""


def _hash_of(word: str) -> str:
    return hashlib.sha256(word.encode()).hexdigest()


def replace_address(conn: Conn, user_id: uuid.UUID, word: str, now: datetime) -> None:
    """Makes ``word`` the account's, instead of the one it had, in the caller's READ COMMITTED
    transaction. ``Tombstoned`` if the account is being deleted."""
    lock_live_profile(conn, user_id)
    conn.execute(_REPLACE, {"user_id": user_id, "word_hash": _hash_of(word), "now": now})


def remove_address(conn: Conn, user_id: uuid.UUID) -> bool:
    """Removes the account's address; False if it had none."""
    query = "delete from public.inbound_addresses where user_id = %s"
    return conn.execute(query, (user_id,)).rowcount > 0


def read_address(conn: Conn, user_id: uuid.UUID, now: datetime) -> InboundAddress | None:
    row = conn.execute(_READ, {"user_id": user_id, "now": now}).fetchone()
    return None if row is None else InboundAddress(*row)


def account_of_word(conn: Conn, word: str, notice_version: str) -> InboundAccount | None:
    """Whose word it is; None for a word that is nobody's or of an account being deleted."""
    params = {"word_hash": _hash_of(word), "notice_version": notice_version}
    row = conn.execute(_ACCOUNT, params).fetchone()
    return None if row is None else InboundAccount(*row)


def keep_confirm_link(conn: Conn, user_id: uuid.UUID, url: str, now: datetime) -> None:
    params = {"user_id": user_id, "url": url, "until": now + CONFIRM_LINK_KEPT}
    conn.execute(_KEEP_LINK, params)


def note_order(conn: Conn, user_id: uuid.UUID, now: datetime) -> None:
    conn.execute(_NOTE_ORDER, {"user_id": user_id, "now": now})


def clear_expired_confirm_links(conn: Conn, now: datetime) -> int:
    """Removes the links whose day has passed and returns how many."""
    return conn.execute(_CLEAR_EXPIRED, {"now": now}).rowcount


def count_expired_confirm_links(conn: Conn, now: datetime) -> int:
    """How many links ``clear_expired_confirm_links`` would remove."""
    [(count,)] = conn.execute(_COUNT_EXPIRED, {"now": now}).fetchall()
    return count
