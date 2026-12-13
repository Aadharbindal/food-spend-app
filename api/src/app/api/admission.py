"""An in-process admission counter for work that may only queue so deep.

``try_enter`` checks and takes a place in one synchronous step. Called on the event loop with
no ``await`` between the check and the take, no other request can run in between, so a burst
can never overshoot the capacity (a check before an ``await`` and a take after it could).
Every place taken must be given back with ``leave``, in a ``finally``.
"""

from __future__ import annotations

__all__ = ["AdmissionGate"]


class AdmissionGate:
    """At most ``capacity`` holders at a time; the rest are refused, never queued."""

    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("an admission gate needs a capacity of at least 1")
        self._capacity = capacity
        self._inside = 0

    @property
    def inside(self) -> int:
        """How many places are taken right now."""
        return self._inside

    def try_enter(self) -> bool:
        """Takes a place and returns True, or returns False when all are taken."""
        if self._inside >= self._capacity:
            return False
        self._inside += 1
        return True

    def leave(self) -> None:
        """Gives back a place taken by ``try_enter``."""
        if self._inside == 0:
            raise RuntimeError("left an admission gate that nobody entered")
        self._inside -= 1
