"""Tests for the GSTIN state-code table."""

import pytest

from app.parsers.gst import GST_STATE_CODES, state_from_gstin


def test_table_has_every_official_code() -> None:
    expected = {f"{code:02d}" for code in range(1, 39)} | {"97"}
    assert set(GST_STATE_CODES) == expected


@pytest.mark.parametrize(
    ("gstin", "state"),
    [
        ("08ABCDE1234F1Z5", "Rajasthan"),
        ("27ABCDE1234F1Z5", "Maharashtra"),
        ("07ABCDE1234F2ZA", "Delhi"),
        ("97ABCDE1234F1Z5", "Other Territory"),
    ],
)
def test_state_from_gstin(gstin: str, state: str) -> None:
    assert state_from_gstin(gstin) == state


@pytest.mark.parametrize(
    "gstin",
    [
        None,
        "",
        "UNREGISTERED",
        "99ABCDE1234F1Z5",  # not a state code in the table
        "00ABCDE1234F1Z5",
        "08ABCDE1234F1Z",  # too short
        "08abcde1234f1z5",  # GSTINs are upper case
        "08ABCDE1234F1X5",  # 14th character must be Z
    ],
)
def test_state_is_none_without_a_valid_gstin(gstin: str | None) -> None:
    assert state_from_gstin(gstin) is None
