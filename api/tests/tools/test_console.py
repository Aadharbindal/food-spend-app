"""Tests for the console-safe name helper shared by the tools."""

import pytest

from app.tools.console import console_name


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("plain_name-1", "plain_name-1"),
        ("bill कख", "bill \\u0915\\u0916"),
        ("tab\there", "tab\\there"),
        ("esc\x1b[31m", "esc\\x1b[31m"),
    ],
)
def test_console_name_escapes_non_ascii_and_control_characters(name: str, shown: str) -> None:
    assert console_name(name) == shown
