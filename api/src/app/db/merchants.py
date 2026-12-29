"""Merchants and the name rule (ruling R21).

- ``merchants`` is shared reference data holding business identifiers only. A merchant is keyed
  on (platform, GSTIN), or (platform, FSSAI) when it has no GSTIN, matching the table's partial
  unique indexes. One with neither cannot be keyed: its order keeps only the printed name.
- ``merchants.name_raw`` stays null until at least ``MIN_REPORTING_USERS`` distinct users
  reported the same normalised name in ``merchant_name_reports`` (one report per user and
  merchant; a later one replaces the earlier). The printed name of the report that reaches the
  threshold is published, with its whitespace collapsed, once, and never overwritten by a
  report. Only the owner can take it back (``clear_published_name``), which also clears the
  reports, so the name rule starts again.
- Only a publishable name is reported: at most ``MAX_MERCHANT_NAME_CHARS`` characters (before
  and after normalising), and none that is invisible, reorders text or has no meaning (Unicode
  categories in ``_UNSAFE_CATEGORIES``). A shared name is read by every user, so a crafted PDF
  must not plant bidi overrides, zero-width padding or kilobytes of text in it. The
  ``public.merchant_name`` domain on both name columns enforces the same rule as far as SQL can.
"""

from __future__ import annotations

import unicodedata
import uuid
from dataclasses import dataclass
from typing import LiteralString

from psycopg import sql

from app.db.pool import Conn, require_read_committed_transaction
from app.parsers.gst import state_from_gstin
from app.parsers.models import Merchant, ParsedInvoice, Platform

__all__ = [
    "MAX_MERCHANT_NAME_CHARS",
    "MIN_REPORTING_USERS",
    "clear_published_name",
    "find_invoice_merchant",
    "normalise_merchant_name",
    "upsert_invoice_merchant",
    "upsert_merchant",
]

MIN_REPORTING_USERS = 2
MAX_MERCHANT_NAME_CHARS = 100
# Control (Cc), format (Cf: bidi overrides, zero-width characters, tags), private use (Co),
# surrogate (Cs), unassigned (Cn), line and paragraph separators (Zl, Zp).
_UNSAFE_CATEGORIES = frozenset({"Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp"})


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


@dataclass(frozen=True)
class _ReportedName:
    printed: str  # whitespace collapsed: what is published
    normalised: str  # what is compared between users


# City stays null: one GSTIN can cover several cities, so it is kept on the order.
_INSERT: LiteralString = """
insert into public.merchants (platform, gstin, fssai, state)
values (%(platform)s, %(gstin)s, %(fssai)s, %(state)s)
on conflict {conflict_target} do nothing
"""
_SELECT: LiteralString = """
select id, name_raw is not null from public.merchants
where platform = %(platform)s and {match}
"""
# FOR NO KEY UPDATE orders concurrent reports of one merchant without conflicting with the
# FOR KEY SHARE lock that a report's foreign key check takes.
_LOCK: LiteralString = "select from public.merchants where id = %s for no key update"
_REPORT: LiteralString = """
insert into public.merchant_name_reports (merchant_id, user_id, name_normalised)
values (%(merchant_id)s, %(user_id)s, %(name)s)
on conflict (merchant_id, user_id)
do update set name_normalised = excluded.name_normalised, at = now()
"""
# `name_raw is null` is checked again here: it may have been published since the unlocked
# select in upsert_merchant.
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


def _is_publishable(text: str) -> bool:
    return 0 < len(text) <= MAX_MERCHANT_NAME_CHARS and not any(
        unicodedata.category(char) in _UNSAFE_CATEGORIES for char in text
    )


def _publishable_name(printed: str) -> _ReportedName | None:
    """The printed name with its whitespace collapsed, and its normalised form; ``None`` when
    either is blank, too long (casefolding can lengthen a name) or holds an unsafe character."""
    collapsed = " ".join(printed.split())
    normalised = normalise_merchant_name(collapsed)
    if _is_publishable(collapsed) and _is_publishable(normalised):
        return _ReportedName(printed=collapsed, normalised=normalised)
    return None


def _key_of(merchant: Merchant) -> _MerchantKey | None:
    if merchant.gstin is not None:
        return _BY_GSTIN
    if merchant.fssai is not None:
        return _BY_FSSAI
    return None


def _params(platform: Platform, merchant: Merchant) -> dict[str, object]:
    return {
        "platform": platform.value,
        "gstin": merchant.gstin,
        "fssai": merchant.fssai,
        "state": state_from_gstin(merchant.gstin),
    }


def upsert_merchant(
    conn: Conn, platform: Platform, merchant: Merchant, user_id: uuid.UUID
) -> uuid.UUID | None:
    """The id of the merchant printed on one user's invoice (created on first sight), with the
    user's name report recorded; ``None`` for a merchant with neither GSTIN nor FSSAI. A name
    that is not publishable (see the module docstring) is not reported; the merchant is still
    returned, so the ingest goes on.

    Runs inside the caller's READ COMMITTED transaction and never commits. Concurrency:
    - Two first sightings: the second insert waits for the first one's row, then does nothing
      if it commits (the select below reads that row) or inserts its own if it rolls back.
    - Two users reporting the same name: while the name may still be published, each locks the
      merchant row before reporting and counting, so the second waits until the first commits,
      and its count (a new statement, so a new snapshot) includes the first report. Without the
      lock each could count only its own report and the name would stay null.
    - With nothing to report, or the name already published, no lock is taken, so such ingests
      never queue behind each other.
    """
    require_read_committed_transaction(conn, "upsert_merchant")
    key = _key_of(merchant)
    if key is None:
        return None
    params = _params(platform, merchant)
    conn.execute(sql.SQL(_INSERT).format(conflict_target=sql.SQL(key.conflict_target)), params)
    # Ours or a concurrent winner's. The unpacking raises ValueError if the row is missing,
    # which only a manual delete in between could cause.
    [(merchant_id, published)] = conn.execute(
        sql.SQL(_SELECT).format(match=sql.SQL(key.match)), params
    )
    name = _publishable_name(merchant.name_raw)
    if name is not None:
        _report_name(conn, merchant_id, user_id, name, may_publish=not published)
    return merchant_id


def upsert_invoice_merchant(
    conn: Conn, invoice: ParsedInvoice, user_id: uuid.UUID
) -> uuid.UUID | None:
    """``upsert_merchant`` for the merchant the invoice prints; None when it prints none (the
    ingest and the rebuild of an order from its next source both take their merchant here)."""
    if invoice.merchant is None:
        return None
    return upsert_merchant(conn, invoice.platform, invoice.merchant, user_id)


def find_invoice_merchant(conn: Conn, invoice: ParsedInvoice) -> uuid.UUID | None:
    """The id of the merchant the invoice prints, read only (nothing is created or reported);
    None when it prints none, has neither key, or its row is gone."""
    key = None if invoice.merchant is None else _key_of(invoice.merchant)
    if invoice.merchant is None or key is None:
        return None
    params = _params(invoice.platform, invoice.merchant)
    row = conn.execute(sql.SQL(_SELECT).format(match=sql.SQL(key.match)), params).fetchone()
    return None if row is None else row[0]


def _report_name(
    conn: Conn,
    merchant_id: uuid.UUID,
    user_id: uuid.UUID,
    name: _ReportedName,
    *,
    may_publish: bool,
) -> None:
    """Records (or replaces) the user's report. While the merchant has no published name, it
    first locks the merchant row, then publishes ``name.printed`` if this report made the name
    reach ``MIN_REPORTING_USERS``."""
    if may_publish:
        conn.execute(_LOCK, (merchant_id,))
    conn.execute(_REPORT, {"merchant_id": merchant_id, "user_id": user_id, "name": name.normalised})
    if may_publish:
        conn.execute(
            _PUBLISH,
            {
                "printed": name.printed,
                "merchant_id": merchant_id,
                "name": name.normalised,
                "min_users": MIN_REPORTING_USERS,
            },
        )


# The same lock `_report_name` takes before publishing, so a clear and a publish never
# interleave: whichever comes second sees what the first committed.
_LOCK_NAME: LiteralString = "select name_raw from public.merchants where id = %s for no key update"
_CLEAR_NAME: LiteralString = "update public.merchants set name_raw = null where id = %s"
_CLEAR_REPORTS: LiteralString = "delete from public.merchant_name_reports where merchant_id = %s"


def clear_published_name(conn: Conn, merchant_id: uuid.UUID) -> str | None:
    """Clears the merchant's published name and every name report on it, so two users must
    report a name again before one is published (the owner's ``fsa-jobs clear-merchant-name``,
    for a name colluding accounts published; spec 6.11). Returns the old name; ``None``, with
    nothing changed, when there is no such merchant or it has no published name.

    Runs inside the caller's READ COMMITTED transaction (so its audit event commits with it),
    after locking the merchant row as a publish does."""
    require_read_committed_transaction(conn, "clear_published_name")
    row = conn.execute(_LOCK_NAME, (merchant_id,)).fetchone()
    old_name: str | None = None if row is None else row[0]
    if old_name is not None:
        conn.execute(_CLEAR_NAME, (merchant_id,))
        conn.execute(_CLEAR_REPORTS, (merchant_id,))
    return old_name
