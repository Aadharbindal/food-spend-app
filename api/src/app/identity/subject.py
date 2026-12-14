"""The pseudonymous subject hash that names a person in ``consent_audit`` and
``security_events`` without an id or an email (M2 design 7.6).

The email and its hash are never logged.
"""

from __future__ import annotations

import hashlib
import hmac
import unicodedata

from app.config import Settings, key_bytes

__all__ = ["normalise_email", "subject_hash"]


def normalise_email(email: str) -> str:
    """The email as hashed: case-folded, surrounding whitespace removed, Unicode NFC."""
    return unicodedata.normalize("NFC", email.casefold().strip())


def subject_hash(settings: Settings, email: str) -> tuple[str, str]:
    """``(key id, hex HMAC-SHA256 of the normalised email)`` under the active HMAC key."""
    kid = settings.active_hmac_kid
    key = key_bytes(settings.consent_hmac_keys, kid)
    digest = hmac.new(key, normalise_email(email).encode("utf-8"), hashlib.sha256).hexdigest()
    return kid, digest
