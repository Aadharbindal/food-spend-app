"""HTTP client settings shared by the API's calls to Supabase services (Storage and the Auth
admin API)."""

from __future__ import annotations

from typing import cast

import httpx
from pydantic import SecretStr

__all__ = ["SERVICE_HTTP_TIMEOUT", "body_string", "service_role_headers"]

# A 5 MiB upload to a local or same-region Storage takes well under a second; these bound a hung
# connection, not a slow one. The read/write timeout applies to each socket read or write (and
# to waiting for a pooled connection), not to the whole request: there is no total deadline, so
# a server that keeps trickling bytes can hold a call longer than this.
SERVICE_HTTP_TIMEOUT = httpx.Timeout(30.0, connect=5.0)


def service_role_headers(service_role_key: SecretStr) -> dict[str, str]:
    """The headers that authenticate a call as the service role. They are built per request,
    so no shared client (or its repr) ever holds the key."""
    key = service_role_key.get_secret_value()
    return {"apikey": key, "Authorization": f"Bearer {key}"}


def body_string(response: httpx.Response, field: str) -> str | None:
    """The string ``field`` of a JSON object body; None when the body is not a JSON object or
    the field is missing or not a string."""
    try:
        body: object = response.json()
    except ValueError:
        return None
    value = cast(dict[str, object], body).get(field) if isinstance(body, dict) else None
    return value if isinstance(value, str) else None
