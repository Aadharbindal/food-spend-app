"""Consent to the privacy notice (foundation spec 7.6, M2 design 7.6).

- ``record_consent`` writes, in one transaction as the API role, the profile (current notice
  version), a ``consent_events`` row and a pseudonymous ``consent_audit`` row.
- ``consent_audit`` identifies the person only by ``subject_hash``: HMAC-SHA256 under the active
  HMAC key of the normalised email. It has no user id, so it survives account deletion as proof
  of consent without naming anyone; the key id is stored so old rows stay checkable after a key
  rotation.
- ``require_consent`` guards every data endpoint: 403 ``consent_required`` until the caller has
  accepted the notice version the settings name.

The email comes from the verified token. A token without an ``email`` claim never gets this far:
``current_caller`` refuses it (401 ``unauthorized``), so there is always an email to hash. The
email and its hash are never logged.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, LiteralString

from fastapi import Depends, Request

from app.api.auth import Caller, current_caller
from app.api.dependencies import get_conn
from app.api.errors import ApiError, ApiErrorCode
from app.api.settings import Settings, settings_of
from app.db.pool import Conn

__all__ = [
    "CONSENT_PURPOSE",
    "ConsentRecord",
    "normalise_email",
    "record_consent",
    "require_consent",
    "subject_hash",
]

# The only purpose in v1; later purposes each get their own opt-in (M2 design 7.6).
CONSENT_PURPOSE = "parse_and_show_invoices"
FORBIDDEN = 403


@dataclass(frozen=True)
class ConsentRecord:
    """The notice version on the caller's profile and when that version was first accepted."""

    consent_version: str
    consented_at: datetime


def normalise_email(email: str) -> str:
    """The email as hashed: case-folded, surrounding whitespace removed, Unicode NFC."""
    return unicodedata.normalize("NFC", email.casefold().strip())


def subject_hash(settings: Settings, email: str) -> tuple[str, str]:
    """``(key id, hex HMAC-SHA256 of the normalised email)`` under the active HMAC key."""
    kid = settings.active_hmac_kid
    # Settings validation guarantees base64 for exactly 32 bytes.
    key = base64.b64decode(settings.consent_hmac_keys[kid].get_secret_value())
    digest = hmac.new(key, normalise_email(email).encode("utf-8"), hashlib.sha256).hexdigest()
    return kid, digest


# All three statements read now(), the transaction's start: the rows share one instant.
# Accepting the version already on file again keeps the time it was first accepted.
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


def record_consent(conn: Conn, caller: Caller, settings: Settings) -> ConsentRecord:
    """Records that ``caller`` (18+, confirmed by the caller) accepted the settings' current
    notice. Every call adds an event and an audit row; the profile is created or updated.

    Runs in its own transaction on ``conn``, which must be idle."""
    hmac_key_id, hashed_subject = subject_hash(settings, caller.email)
    params = {
        "user_id": caller.user_id,
        "purpose": CONSENT_PURPOSE,
        "notice_version": settings.consent_notice_version,
        "notice_sha256": settings.consent_notice_sha256,
        "subject_hash": hashed_subject,
        "hmac_key_id": hmac_key_id,
    }
    with conn.transaction():
        [(consent_version, consented_at)] = conn.execute(_UPSERT_PROFILE, params).fetchall()
        conn.execute(_INSERT_EVENT, params)
        conn.execute(_INSERT_AUDIT, params)
    return ConsentRecord(consent_version=consent_version, consented_at=consented_at)


def require_consent(
    request: Request,
    caller: Annotated[Caller, Depends(current_caller)],
    conn: Annotated[Conn, Depends(get_conn)],
) -> None:
    """Dependency: 403 ``consent_required`` unless the caller's profile holds the notice
    version the settings name (no profile yet means no consent).

    It reads on the request's own connection (``get_conn``, shared with the route), so a guarded
    route still holds one pooled connection. Declare it in the route's ``dependencies`` after
    any ``enforce_rate_limit``: the rate limit takes a short connection of its own, which must
    happen before this one is held."""
    row = conn.execute(
        "select consent_version from public.profiles where id = %s", (caller.user_id,)
    ).fetchone()
    if row is None or row[0] != settings_of(request).consent_notice_version:
        raise ApiError(ApiErrorCode.CONSENT_REQUIRED, FORBIDDEN)
