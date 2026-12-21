"""Consent to the privacy notice (foundation spec 7.6, M2 design 7.6).

- ``record_consent`` writes, in one transaction as the API role, the profile (current notice
  version), a ``consent_events`` row, a pseudonymous ``consent_audit`` row and the email's hash
  in the account's hash history (``account_subject_hashes``, M2c-2 spec 5.5).
- ``consent_audit`` identifies the person only by ``subject_hash``: HMAC-SHA256 under the active
  HMAC key of the normalised email. It has no user id, so it survives account deletion as proof
  of consent without naming anyone; the key id is stored so old rows stay checkable after a key
  rotation.
- ``require_consent`` guards every data endpoint: 403 ``consent_required`` until the caller has
  accepted the notice version the settings name, under the address the token carries. Supabase
  Auth lets a user change their email: a token with an address the account never consented
  under (no key of the HMAC ring gives a hash in its history) must consent again, and that
  consent names the new address (spec 5.5).

The email comes from the verified token. A token without an ``email`` claim never gets this far:
``current_caller`` refuses it (401 ``unauthorized``), so there is always an email to hash. A
token's email can be stale (Auth changed the address after the token was issued, and the old
address may by now be another account's), so before an address joins the history
(``record_consent``, and the gate's one-time acceptance of an empty history) ``require_auth_email``
checks it against the address Auth holds now: a stale token gets 401 ``unauthorized`` and the
client refreshes its session. The emails and their hashes are never logged.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, LiteralString

from fastapi import Depends, Request

from app.api.auth import current_caller
from app.api.dependencies import get_conn
from app.api.errors import ApiErrorCode, error_for, unauthorized
from app.api.state import auth_admin_of, settings_of
from app.config import Settings
from app.db.pool import Conn, read_committed_transaction
from app.db.profiles import Tombstoned, lock_live_profile, lock_profile
from app.db.subject_hashes import account_hashes, has_subject_hash, record_subject_hash
from app.identity import Caller, normalise_email, subject_hash, subject_hashes

__all__ = [
    "CONSENT_PURPOSE",
    "ConsentRecord",
    "record_consent",
    "require_auth_email",
    "require_consent",
]

# The only purpose in v1; later purposes each get their own opt-in (M2 design 7.6).
CONSENT_PURPOSE = "parse_and_show_invoices"


@dataclass(frozen=True)
class ConsentRecord:
    """The notice version on the caller's profile and when that version was first accepted."""

    consent_version: str
    consented_at: datetime


# All three statements read now(), the transaction's start: the rows share one instant.
# Accepting the version already on file again keeps the time it was first accepted. A tombstoned
# profile is never updated (no row is returned): the account is being deleted.
_UPSERT_PROFILE: LiteralString = """
insert into public.profiles as p (id, consent_version, consented_at, last_active_at)
values (%(user_id)s, %(notice_version)s, now(), now())
on conflict (id) do update set
  consent_version = excluded.consent_version,
  consented_at = case
    when p.consent_version = excluded.consent_version then p.consented_at
    else excluded.consented_at
  end,
  last_active_at = excluded.last_active_at
where p.tombstoned_at is null
returning consent_version, consented_at
"""
_INSERT_EVENT: LiteralString = """
insert into public.consent_events
  (user_id, purpose, notice_version, notice_sha256, age_confirmed, action, at)
values (%(user_id)s, %(purpose)s, %(notice_version)s, %(notice_sha256)s, true, 'granted', now())
"""
_INSERT_AUDIT: LiteralString = """
insert into public.consent_audit
  (subject_hash, hmac_key_id, notice_version, age_confirmed, granted_at)
values (%(subject_hash)s, %(hmac_key_id)s, %(notice_version)s, true, now())
"""


def require_auth_email(request: Request, caller: Caller) -> None:
    """401 ``unauthorized`` unless the address Auth holds for the caller now is the token's
    (compared as hashed: ``normalise_email``). A stale token (Auth moved the account to another
    address since it was issued) or an account Auth no longer has is refused, so a client
    refreshes its session before its address is recorded. Neither email is logged."""
    current = auth_admin_of(request).user_email(caller.user_id)
    if current is None or normalise_email(current) != normalise_email(caller.email):
        raise unauthorized()


def record_consent(conn: Conn, caller: Caller, settings: Settings) -> ConsentRecord:
    """Records that ``caller`` (18+, confirmed by the caller) accepted the settings' current
    notice. Every call adds an event and an audit row; the profile is created or updated, and
    the email's hash is recorded in the account's history (``record_subject_hash``). The caller
    has checked the token's email against Auth (``require_auth_email``). Every row takes the
    transaction's ``now()``, so the audit row falls inside the window its hash opens.

    Runs in its own READ COMMITTED transaction on ``conn``, which must be idle. It takes the
    profile lock first, like every writer that can race the account deletion (M2c-1 spec 7.1):
    a profile tombstoned before it raises ``Tombstoned`` (401) and writes nothing, so no audit
    row escapes the deletion's marking. A user with no profile yet may consent; if step 1 of a
    deletion inserts the tombstoned profile meanwhile, the upsert waits for it and then refuses
    the tombstone it finds."""
    hmac_key_id, hashed_subject = subject_hash(settings, caller.email)
    params = {
        "user_id": caller.user_id,
        "purpose": CONSENT_PURPOSE,
        "notice_version": settings.consent_notice_version,
        "notice_sha256": settings.consent_notice_sha256,
        "subject_hash": hashed_subject,
        "hmac_key_id": hmac_key_id,
    }
    with read_committed_transaction(conn):
        if lock_profile(conn, caller.user_id) == "tombstoned":
            raise Tombstoned
        profile = conn.execute(_UPSERT_PROFILE, params).fetchall()
        if not profile:
            raise Tombstoned
        [(consent_version, consented_at)] = profile
        conn.execute(_INSERT_EVENT, params)
        conn.execute(_INSERT_AUDIT, params)
        record_subject_hash(conn, caller.user_id, hashed_subject, hmac_key_id)
    return ConsentRecord(consent_version=consent_version, consented_at=consented_at)


def require_consent(
    request: Request,
    caller: Annotated[Caller, Depends(current_caller)],
    conn: Annotated[Conn, Depends(get_conn)],
) -> None:
    """Dependency: 403 ``consent_required`` unless the caller's profile holds the notice
    version the settings name (no profile yet means no consent) and the token's address is in
    the account's hash history under some key of the ring. An empty history is accepted once
    (``_record_first_address``) after ``require_auth_email``; that rare call to Auth is made
    while the request's connection is held, since a dependency cannot hand it back.

    It reads on the request's own connection (``get_conn``, shared with the route and with
    ``enforce_rate_limit``), so a guarded route holds one pooled connection whatever order its
    dependencies are declared in."""
    settings = settings_of(request)
    row = conn.execute(
        "select consent_version from public.profiles where id = %s", (caller.user_id,)
    ).fetchone()
    if row is None or row[0] != settings.consent_notice_version:
        raise error_for(ApiErrorCode.CONSENT_REQUIRED)
    hashes = subject_hashes(settings, caller.email)
    if has_subject_hash(conn, caller.user_id, hashes):
        return
    if account_hashes(conn, caller.user_id):  # a history without this address: consent again
        raise error_for(ApiErrorCode.CONSENT_REQUIRED)
    # An empty history: accepted once, under the address Auth holds now.
    require_auth_email(request, caller)
    if not _record_first_address(conn, caller, settings, hashes):
        raise error_for(ApiErrorCode.CONSENT_REQUIRED)


def _record_first_address(
    conn: Conn, caller: Caller, settings: Settings, hashes: frozenset[str]
) -> bool:
    """The gate's one-time acceptance of an empty history. An empty history can only be a
    profile from before the history existed (there is no backfill: a migration cannot compute
    the HMAC). In one transaction on ``conn`` (idle, as the request's connection is between
    statements), under the profile lock, the token's address (checked against Auth already) is
    recorded, and from then on the normal rule applies (spec 5.5). A tombstoned profile raises
    ``Tombstoned`` (401).

    Answers whether the address is the account's. A history that is no longer empty once the
    lock is taken (a consent or another request recorded a hash meanwhile) is checked again
    instead of recorded over: ``hashes`` are the token address's under every key of the ring."""
    with read_committed_transaction(conn):
        lock_live_profile(conn, caller.user_id)
        if account_hashes(conn, caller.user_id):
            return has_subject_hash(conn, caller.user_id, hashes)
        hmac_key_id, hashed_subject = subject_hash(settings, caller.email)
        record_subject_hash(conn, caller.user_id, hashed_subject, hmac_key_id)
    return True
