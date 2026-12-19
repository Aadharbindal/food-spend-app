"""A clock the tests can freeze: the only fake the global constraints allow besides faults."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta


class FakeClock:
    """Follows real UTC time until frozen; then returns the frozen instant until moved."""

    def __init__(self) -> None:
        self._frozen: datetime | None = None

    def __call__(self) -> datetime:
        return self._frozen if self._frozen is not None else datetime.now(UTC)

    def freeze(self, at: datetime) -> None:
        self._frozen = at

    def advance(self, by: timedelta) -> None:
        self.freeze(self() + by)


def frozen_now(clock: FakeClock) -> datetime:
    """Freezes the clock at the current instant. Not earlier: the test users' tokens were
    issued just now, and a token issued after the clock's time is refused."""
    now = clock()
    clock.freeze(now)
    return now
