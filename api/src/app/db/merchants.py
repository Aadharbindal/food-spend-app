"""Merchants and the name rule (ruling R21).

- ``merchants`` is shared reference data holding business identifiers only. A merchant is keyed
  on (platform, GSTIN), or (platform, FSSAI) when it has no GSTIN, matching the table's partial
  unique indexes. One with neither cannot be keyed: its order keeps only the printed name.
- ``merchants.name_raw`` stays null until at least ``MIN_REPORTING_USERS`` distinct users
  reported the same normalised name in ``merchant_name_reports`` (one report per user and
  merchant; a later one replaces the earlier). The printed name of the report that reaches the
  threshold is published as printed, once, and never overwritten.
"""

from __future__ import annotations

import unicodedata
import uuid
from dataclasses import dataclass
from typing import LiteralString

from psycopg import sql

from app.db.pool import Conn, require_read_committed_transaction
from app.parsers.gst import state_from_gstin
from app.parsers.models import Merchant, Platform

__all__ = ["MIN_REPORTING_USERS", "normalise_merchant_name", "upsert_merchant"]

MIN_REPORTING_USERS = 2


@dataclass(frozen=True)
class _MerchantKey:
    """The SQL fragments of one way to key a merchant (both name the same partial index)."""

    # The ON CONFLICT target: it must repeat the index predicate, or Postgres cannot infer it.
    conflict_target: LiteralString
    # The WHERE condition that finds the one row with this key.
    match: LiteralString


_BY_GSTIN = _MerchantKey("(platform, gstin) where gstin is not null", "gstin = %(gstin)s")
_BY_FSSAI = _MerchantKey(
    "(platform, fssai) where gstin is null", "gstin is null and fssai = %(fssai)s"
)

# City stays null: the invoice only prints an address, which is never stored.
_INSERT: LiteralString = """
insert into public.merchants (platform, gstin, fssai, state)
values (%(platform)s, %(gstin)s, %(fssai)s, %(state)s)
on conflict {conflict_target} do nothing
"""
# FOR NO KEY UPDATE orders concurrent reports of one merchant without conflicting with the
# FOR KEY SHARE lock that a report's foreign key check takes.
_LOCK: LiteralString = """
select id from public.merchants
where platform = %(platform)s and {match}
for no key update
"""
_REPORT: LiteralString = """
insert into public.merchant_name_reports (merchant_id, user_id, name_normalised)
values (%(merchant_id)s, %(user_id)s, %(name)s)
on conflict (merchant_id, user_id)
do update set name_normalised = excluded.name_normalised, at = now()
"""
_PUBLISH: LiteralString = """
update public.merchants set name_raw = %(printed)s
where id = %(merchant_id)s
  and name_raw is null
  and (select count(distinct user_id) from public.merchant_name_reports
       where merchant_id = %(merchant_id)s and name_normalised = %(name)s) >= %(min_users)s
"""


def normalise_merchant_name(name: str) -> str:
    """The name as compared between users: Unicode canonical caseless form (NFD, casefold) in
    NFC, with runs of whitespace collapsed to one space and the ends stripped. A name of only
    whitespace gives ''."""
    caseless = unicodedata.normalize("NFC", unicodedata.normalize("NFD", name).casefold())
    return " ".join(caseless.split())


def _key_of(merchant: Merchant) -> _MerchantKey | None:
    if merchant.gstin is not None:
        return _BY_GSTIN
    if merchant.fssai is not None:
        return _BY_FSSAI
    return None


def upsert_merchant(
    conn: Conn, platform: Platform, merchant: Merchant, user_id: uuid.UUID
) -> uuid.UUID | None:
    """The id of the merchant printed on one user's invoice (created on first sight), with the
    user's name report recorded; ``None`` for a merchant with neither GSTIN nor FSSAI.

    Runs inside the caller's READ COMMITTED transaction and never commits. Concurrency:
    - Two first sightings: the second insert waits for the first one's row, then does nothing
      if it commits (the lock below reads that row) or inserts its own if it rolls back.
    - Two users reporting the same name: each locks the merchant row before reporting and
      counting, so the second waits until the first commits, and its count (a new statement,
      so a new snapshot) includes the first report. Without the lock each could count only its
      own report and the name would stay null.

    A name that normalises to '' has nothing to count, so no report is made for it.
    """
    require_read_committed_transaction(conn, "upsert_merchant")
    key = _key_of(merchant)
    if key is None:
        return None
    params = {
        "platform": platform.value,
        "gstin": merchant.gstin,
        "fssai": merchant.fssai,
        "state": state_from_gstin(merchant.gstin),
    }
    conn.execute(sql.SQL(_INSERT).format(conflict_target=sql.SQL(key.conflict_target)), params)
    # Ours or a concurrent winner's. The unpacking raises ValueError if the row is missing,
    # which only a manual delete in between could cause.
    [(merchant_id,)] = conn.execute(sql.SQL(_LOCK).format(match=sql.SQL(key.match)), params)
    name = normalise_merchant_name(merchant.name_raw)
    if name:
        _report_name(conn, merchant_id, user_id, name, merchant.name_raw)
    return merchant_id


def _report_name(
    conn: Conn, merchant_id: uuid.UUID, user_id: uuid.UUID, name: str, printed: str
) -> None:
    """Records (or replaces) the user's report, then publishes ``printed`` if this report made
    the name reach ``MIN_REPORTING_USERS`` while the merchant had none. The caller holds the
    merchant's row lock."""
    conn.execute(_REPORT, {"merchant_id": merchant_id, "user_id": user_id, "name": name})
    conn.execute(
        _PUBLISH,
        {
            "printed": printed,
            "merchant_id": merchant_id,
            "name": name,
            "min_users": MIN_REPORTING_USERS,
        },
    )
