"""Everything the account holds, as one JSON document (M2c-1 spec 7.2 and 7.11).

The export is driven by the catalog: ``user_tables`` lists every table in ``public`` with a
``user_id`` column (plus ``profiles``), and ``EXPORT_REGISTRY`` says how each one is exported,
as rows or excluded with a written reason. A table the registry does not name fails the export
(pre-flight F5) and the registry test in CI, so a new table is never silently left out.

Reads:
- the registered tables and the merchants the user's orders name, as the user (``as_user``),
  in one transaction, so RLS hides every other user's rows as well as the predicates do;
- as ``fsa_api`` (global constraints), each with an explicit ``user_id`` or subject-hash
  predicate: the catalog, ``consent_audit``, the user's key and snapshots, and
  ``public.pdf_held_until``.

Nothing here logs: the export is the user's personal data.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Any, LiteralString

from psycopg import sql

from app.config import Settings
from app.crypto.envelope import InvoiceBlob
from app.crypto.keys import get_user_key, open_invoice_blob
from app.db.pool import Conn, as_user
from app.identity import Caller, subject_hashes

__all__ = [
    "EXPORT_REGISTRY",
    "EXPORT_SCHEMA_VERSION",
    "Excluded",
    "Rows",
    "UnregisteredTables",
    "UserKeyMissing",
    "build_export",
    "user_tables",
]

EXPORT_SCHEMA_VERSION = 1
# The one user table keyed by the user's id itself rather than a user_id column.
_PROFILES = "profiles"


@dataclass(frozen=True)
class Rows:
    """Export the table's rows of the user, each as a JSON object of its columns, without the
    columns in ``omit`` (a hash or key material the user cannot use)."""

    omit: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Excluded:
    """Never export the table; ``reason`` says why."""

    reason: str


EXPORT_REGISTRY: Mapping[str, Rows | Excluded] = MappingProxyType(
    {
        _PROFILES: Rows(),
        "consent_events": Rows(),
        "orders": Rows(),
        "order_items": Rows(),
        "order_charges": Rows(),
        # layout_fingerprint is a SHA-256 over template anchors: of no use to the user
        # (pre-flight F15). storage_path is the internal Storage object path: the user fetches
        # a PDF through GET /v1/invoices/{id}/pdf instead. sha256 stays: it lets the user
        # match a file they hold.
        "invoices": Rows(omit=frozenset({"layout_fingerprint", "storage_path"})),
        "parse_feedback": Rows(),
        "order_corrections": Rows(),
        "events": Rows(),
        "merchant_name_reports": Rows(),
        "user_keys": Excluded("wrapped key material"),
        "rate_limits": Excluded("operational counters, no personal data"),
        "invoice_snapshots": Excluded(
            "sealed ciphertext; each snapshot is exported decrypted as its invoice's snapshot"
        ),
    }
)

# The consent proof is the user's, but its subject hash and key id are of no use to them.
_CONSENT_AUDIT_OMIT = ("subject_hash", "hmac_key_id")


class UnregisteredTables(Exception):
    """The catalog and ``EXPORT_REGISTRY`` disagree: a user table would be left out (or the
    registry names a table that is gone). The message names tables only, never data."""

    def __init__(self, unregistered: set[str], gone: set[str]) -> None:
        super().__init__(
            f"user tables not in EXPORT_REGISTRY: {sorted(unregistered)}; "
            f"registered tables not in the catalog: {sorted(gone)}"
        )


class UserKeyMissing(Exception):
    """The user has stored snapshots but no key: nothing can open them."""

    def __init__(self) -> None:
        super().__init__("snapshots are stored but the user has no key")


_USER_TABLES: LiteralString = """
select c.relname
from pg_catalog.pg_class c
join pg_catalog.pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relkind = 'r'
  and (c.relname = %(profiles)s or exists (
    select 1 from pg_catalog.pg_attribute a
    where a.attrelid = c.oid and a.attname = 'user_id' and a.attnum > 0 and not a.attisdropped
  ))
"""


def user_tables(conn: Conn) -> frozenset[str]:
    """Every ordinary table in ``public`` with a ``user_id`` column, plus ``profiles``."""
    rows = conn.execute(_USER_TABLES, {"profiles": _PROFILES}).fetchall()
    return frozenset(name for (name,) in rows)


# Which rows of a table are the user's (the named parameter is the user's id).
_OWN_ROWS = sql.SQL("t.user_id = %(user_id)s")
_OWN_PROFILE = sql.SQL("t.id = %(user_id)s")
_OWN_MERCHANTS = sql.SQL(
    "t.id in (select o.merchant_id from public.orders o where o.user_id = %(user_id)s)"
)
# consent_audit has no user id and outlives its account: an email used again by a later
# account has the same subject hash. Only this account's rows are its own (spec 7.1, 7.2):
# rows a deletion marked are a former account's, and so is any row older than this account's
# profile (an account deleted outside DELETE /v1/me is not marked). Consent is recorded in the
# same transaction as the profile upsert, so the account's first row is never older.
_OWN_CONSENT_AUDIT = sql.SQL(
    "t.subject_hash = any(%(subject_hashes)s) and t.account_deleted_at is null"
    " and t.created_at >= (select p.created_at from public.profiles p where p.id = %(user_id)s)"
)


def _json_rows(
    conn: Conn,
    table: str,
    predicate: sql.Composable,
    params: Mapping[str, object],
    omit: frozenset[str] | tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    """The rows of ``public.<table>`` matching ``predicate``, each as a JSON object without the
    ``omit`` columns, oldest first. ``table`` is a registry or module constant, never input."""
    query = sql.SQL(
        "select to_jsonb(t) - %(omit)s::text[] from public.{table} t where {predicate}"
        " order by t.created_at, t.id"
    ).format(table=sql.Identifier(table), predicate=predicate)
    rows = conn.execute(query, {**params, "omit": sorted(omit)}).fetchall()
    return [row for (row,) in rows]


def _registered_tables(conn: Conn) -> dict[str, Rows]:
    """The registry's ``Rows`` tables, after checking it covers the catalog exactly."""
    catalog = user_tables(conn)
    registered = frozenset(EXPORT_REGISTRY)
    if registered != catalog:
        raise UnregisteredTables(set(catalog - registered), set(registered - catalog))
    return {name: rule for name, rule in EXPORT_REGISTRY.items() if isinstance(rule, Rows)}


_SNAPSHOTS: LiteralString = """
select invoice_id, ciphertext from public.invoice_snapshots where user_id = %s
"""


def _snapshots(conn: Conn, settings: Settings, user_id: uuid.UUID) -> dict[str, object]:
    """Each stored snapshot of the user, decrypted, as its JSON document, by invoice id. A
    snapshot that does not open raises (``DecryptError``, ``UserKeyMissing``)."""
    rows = conn.execute(_SNAPSHOTS, (user_id,)).fetchall()
    if not rows:
        return {}
    key = get_user_key(conn, settings, user_id)
    if key is None:
        raise UserKeyMissing
    return {
        str(invoice_id): json.loads(
            open_invoice_blob(key, InvoiceBlob.SNAPSHOT, invoice_id, user_id, ciphertext)
        )
        for invoice_id, ciphertext in rows
    }


_PDFS: LiteralString = """
select id, pdf_expires_at, pdf_deleted_at, public.pdf_held_until(id, user_id, %(now)s)
from public.invoices
where user_id = %(user_id)s and storage_path is not null
order by created_at, id
"""


def _pdfs(conn: Conn, user_id: uuid.UUID, now: datetime) -> list[dict[str, object]]:
    """Every invoice that stored a PDF, with until when it is held (None: not held now)."""
    rows = conn.execute(_PDFS, {"user_id": user_id, "now": now}).fetchall()
    return [
        {
            "invoice_id": invoice_id,
            "pdf_expires_at": expires_at,
            "pdf_deleted_at": deleted_at,
            "held_until": held_until,
        }
        for invoice_id, expires_at, deleted_at, held_until in rows
    ]


def build_export(
    conn: Conn, caller: Caller, settings: Settings, *, email: str, now: datetime
) -> dict[str, object]:
    """The caller's export: ``schema_version``, ``exported_at`` (``now``), ``account.email``
    (``email``, as Auth holds it), every ``Rows`` table under ``tables`` (each invoice with its
    decrypted ``snapshot`` or null), the ``merchants`` the orders name, the ``consent_audit``
    rows of this account under any key of the HMAC ring, and the ``pdfs`` list.

    ``conn`` must be idle and in autocommit mode (``as_user`` opens its own transaction). Money
    stays integer paise: ``bigint`` columns are JSON integers.

    The ``as_user`` reads and the later ``fsa_api`` reads (snapshots, consent audit, PDFs) are
    separate moments: an upload or delete running meanwhile can skew them by one invoice (an
    invoice without its snapshot, or a PDF entry without its invoice row). Every read is still
    the caller's own; nothing crosses between users. Exporting again gives a consistent copy."""
    user_id = caller.user_id
    own = {"user_id": user_id}
    tables = _registered_tables(conn)
    with as_user(conn, caller):
        exported = {
            name: _json_rows(
                conn, name, _OWN_PROFILE if name == _PROFILES else _OWN_ROWS, own, rule.omit
            )
            for name, rule in tables.items()
        }
        merchants = _json_rows(conn, "merchants", _OWN_MERCHANTS, own)
    snapshots = _snapshots(conn, settings, user_id)
    for invoice in exported["invoices"]:
        invoice["snapshot"] = snapshots.get(invoice["id"])
    consent_audit = _json_rows(
        conn,
        "consent_audit",
        _OWN_CONSENT_AUDIT,
        {**own, "subject_hashes": sorted(subject_hashes(settings, email))},
        _CONSENT_AUDIT_OMIT,
    )
    return {
        "schema_version": EXPORT_SCHEMA_VERSION,
        "exported_at": now,
        "account": {"email": email},
        "tables": exported,
        "merchants": merchants,
        "consent_audit": consent_audit,
        "pdfs": _pdfs(conn, user_id, now),
    }
