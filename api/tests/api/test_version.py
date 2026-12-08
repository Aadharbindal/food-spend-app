"""App version parsing: MAJOR.MINOR.PATCH only, compared numerically."""

import pytest

from app.api.version import parse_version


@pytest.mark.parametrize(
    ("text", "expected"),
    [("1.0.0", (1, 0, 0)), ("0.10.2", (0, 10, 2)), ("12.3.45", (12, 3, 45))],
)
def test_parses_semver(text: str, expected: tuple[int, int, int]) -> None:
    assert parse_version(text) == expected


@pytest.mark.parametrize("text", ["", "1.0", "1.0.0-beta", "v1.0.0", "1.0.0.0", " 1.0.0", "1.x.0"])
def test_rejects_anything_else(text: str) -> None:
    assert parse_version(text) is None


def test_compares_numerically_not_as_text() -> None:
    assert parse_version("1.10.0") > parse_version("1.9.0")
