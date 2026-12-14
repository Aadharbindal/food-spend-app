"""Runtime configuration, with no dependency on the HTTP layer (spec 7.9).

- ``settings``: ``Settings`` read from the environment and ``api/.env``, and the key-map helpers.
- ``version``: ``parse_version`` for ``MAJOR.MINOR.PATCH`` app versions.
- ``http``: ``SERVICE_HTTP_TIMEOUT`` for calls to Supabase services.
"""

from app.config.http import SERVICE_HTTP_TIMEOUT
from app.config.settings import ENV_FILE, KEY_BYTES, SHA256_HEX, Settings, get_settings, key_bytes
from app.config.version import parse_version

__all__ = [
    "ENV_FILE",
    "KEY_BYTES",
    "SERVICE_HTTP_TIMEOUT",
    "SHA256_HEX",
    "Settings",
    "get_settings",
    "key_bytes",
    "parse_version",
]
