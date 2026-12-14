"""Helpers shared by the tests that check subject hashes."""

import base64
import hashlib
import hmac

from pydantic import SecretStr


def hmac_hex(key: SecretStr, text: str) -> str:
    """The tests' own oracle for the subject hash: HMAC-SHA256 over the UTF-8 text."""
    raw_key = base64.b64decode(key.get_secret_value())
    return hmac.new(raw_key, text.encode("utf-8"), hashlib.sha256).hexdigest()
