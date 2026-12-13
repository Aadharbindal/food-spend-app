"""The admission gate: a bounded count of holders, refused (never queued) when full."""

from __future__ import annotations

import pytest

from app.api.admission import AdmissionGate


def test_the_gate_admits_up_to_its_capacity_and_frees_a_place_on_leave() -> None:
    gate = AdmissionGate(2)

    assert [gate.try_enter() for _ in range(3)] == [True, True, False]
    assert gate.inside == 2
    gate.leave()
    assert gate.try_enter() is True
    assert gate.inside == 2


def test_a_gate_needs_a_place() -> None:
    with pytest.raises(ValueError, match="capacity of at least 1"):
        AdmissionGate(0)


def test_leaving_an_empty_gate_is_a_bug() -> None:
    gate = AdmissionGate(1)

    with pytest.raises(RuntimeError, match="nobody entered"):
        gate.leave()
    assert gate.inside == 0
