"""Runtime configuration, with no dependency on the HTTP layer (spec 7.9).

- ``settings``: ``Settings`` read from the environment and ``api/.env``, ``VaultSettings``,
  ``InboundEmailSettings``, and the key-map helpers.
- ``version``: ``parse_version`` for ``MAJOR.MINOR.PATCH`` app versions.
- ``http``: ``RELEASE_HEADER``, and ``SERVICE_HTTP_TIMEOUT``, ``secret_key_headers`` and
  ``body_string`` for calls to Supabase services.
- ``clock``: ``Clock`` and ``utc_now``, the time source the API and the jobs take.
- ``logging``: the redacting JSON logger the API and the jobs share (``configure_logging``,
  ``request_id_var``, ``error_fields``).
"""

from app.config.http import RELEASE_HEADER, SERVICE_HTTP_TIMEOUT, body_string, secret_key_headers
from app.config.settings import (
    ENV_FILE,
    KEY_BYTES,
    SETTINGS_ERRORS,
    SHA256_HEX,
    InboundEmailSettings,
    Settings,
    VaultSettings,
    check_key_map,
    get_settings,
    key_bytes,
    verifies_the_server,
)
from app.config.version import parse_version

__all__ = [
    "ENV_FILE",
    "KEY_BYTES",
    "RELEASE_HEADER",
    "SERVICE_HTTP_TIMEOUT",
    "SETTINGS_ERRORS",
    "SHA256_HEX",
    "InboundEmailSettings",
    "Settings",
    "VaultSettings",
    "body_string",
    "check_key_map",
    "get_settings",
    "key_bytes",
    "parse_version",
    "secret_key_headers",
    "verifies_the_server",
]
