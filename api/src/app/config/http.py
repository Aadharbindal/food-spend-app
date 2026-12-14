"""HTTP client limits shared by the API's calls to Supabase services (Storage today)."""

from __future__ import annotations

import httpx

__all__ = ["SERVICE_HTTP_TIMEOUT"]

# A 5 MiB upload to a local or same-region Storage takes well under a second; these bound a hung
# connection, not a slow one. The read/write timeout applies to each socket read or write (and
# to waiting for a pooled connection), not to the whole request: there is no total deadline, so
# a server that keeps trickling bytes can hold a call longer than this.
SERVICE_HTTP_TIMEOUT = httpx.Timeout(30.0, connect=5.0)
