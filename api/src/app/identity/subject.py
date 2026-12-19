"""The pseudonymous subject hash that names a person in ``consent_audit`` and
``security_events`` without an id or an email (M2 design 7.6).

The email and its hash are never logged.
"""

from __future__ import annotations

import hashlib
import hmac
import unicodedata

from app.config import Settings, key_bytes

__all__ = ["normalise_email", "subject_hash", "subject_hashes"]


def normalise_email(email: str) -> str:
    """The email as hashed: case-folded, surrounding whitespace removed, Unicode NFC."""
    return unicodedata.normalize("NFC", email.casefold().strip())


def _hmac_hex(settings: Settings, kid: str, email: str) -> str:
    """The hex HMAC-SHA256 of the normalised email under HMAC key ``kid``."""
    key = key_bytes(settings.consent_hmac_keys, kid)
    return hmac.new(key, normalise_email(email).encode("utf-8"), hashlib.sha256).hexdigest()


def subject_hash(settings: Settings, email: str) -> tuple[str, str]:
    """``(key id, hex HMAC-SHA256 of the normalised email)`` under the active HMAC key."""
    kid = settings.active_hmac_kid
    return kid, _hmac_hex(settings, kid, email)


def subject_hashes(settings: Settings, email: str) -> frozenset[str]:
    """The email's subject hash under every key in the HMAC keyring, the active one included:
    rows written before a key rotation are still found (M2c-1 spec 7.11)."""
    return frozenset(_hmac_hex(settings, kid, email) for kid in settings.consent_hmac_keys)
