"""Limits refused tokens per client address, in memory.

Every refused token costs a database insert (the ``auth_failed`` event), so without a limit anyone
could fill the table. Past the limit the API answers 429 and writes nothing. A token is always
verified first, so a valid one works from any address: mobile networks put many people behind one.

The counts belong to one process. With at most two hosted instances that doubles the limit at
worst, and saves a database write per failure, which is what the limit is for. An address is
personal data: it stays in memory for one window and is never logged.
"""

from __future__ import annotations

import ipaddress
import math
import threading
from datetime import datetime, timedelta

from fastapi import Request

from app.config.clock import Clock

__all__ = ["AuthFailures", "client_address"]

_UNKNOWN = "unknown"
# One customer's IPv6 network: its owner can use any address in it.
_IPV6_PREFIX = 64


def client_address(request: Request, deployment: str) -> str:
    """Who is calling. A hosted service sits behind the host's front end, taken to append the
    address it saw to ``X-Forwarded-For``; anything before that was sent by the client, who may
    also send the header on several lines. Elsewhere it proves nothing and the connection's own
    address counts."""
    peer = request.client.host if request.client else _UNKNOWN
    if deployment != "hosted":
        return _network_of(peer)
    forwarded = request.headers.getlist("x-forwarded-for")
    return _network_of(forwarded[-1].rsplit(",", 1)[-1].strip() if forwarded else peer)


def _network_of(address: str) -> str:
    """The address, or its /64 for IPv6. Text that is no address counts as one shared caller."""
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return _UNKNOWN
    if parsed.version == 4:
        return str(parsed)
    return str(ipaddress.ip_network((parsed, _IPV6_PREFIX), strict=False))


class AuthFailures:
    """Counts failures per address in fixed windows. Safe to share between request threads."""

    def __init__(
        self,
        clock: Clock,
        limit: int = 20,
        window: timedelta = timedelta(minutes=1),
        max_addresses: int = 10_000,
    ) -> None:
        self._clock = clock
        self._limit = limit
        self._window = window
        self._max_addresses = max_addresses
        self._lock = threading.Lock()
        # Address -> (its window's start, failures in it); oldest window first.
        self._counts: dict[str, tuple[datetime, int]] = {}

    def refuse(self, address: str) -> int | None:
        """Counts one failure. None while the address is within the limit, otherwise the whole
        seconds (at least 1) until its window ends."""
        now = self._clock()
        with self._lock:
            started, failures = self._counts.get(address, (now, 0))
            if now - started >= self._window:
                del self._counts[address]  # so that the new window is stored last
                started, failures = now, 0
            if address not in self._counts and len(self._counts) >= self._max_addresses:
                del self._counts[next(iter(self._counts))]
            self._counts[address] = (started, failures + 1)
        if failures < self._limit:
            return None
        return max(1, math.ceil((started + self._window - now).total_seconds()))
