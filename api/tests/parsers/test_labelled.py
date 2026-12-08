"""Tests for the shared "Label: value" parser."""

import pytest

from app.parsers.labelled import labelled_value


@pytest.mark.parametrize(
    ("text", "label", "expected"),
    [
        ("Restaurant Name: Foo", "Restaurant Name", "Foo"),
        ("  restaurant name :  Foo Bar  ", "Restaurant Name", "Foo Bar"),
        ("RESTAURANT NAME.: Foo", "Restaurant Name", "Foo"),
        ("Invoice No.: 123", "Invoice No", "123"),
        ("Restaurant Name", "Restaurant Name", ""),
        ("Restaurant Name:", "Restaurant Name", ""),
        ("Restaurant Name: a: b", "Restaurant Name", "a: b"),
        ("Name: Foo", "Name:", "Foo"),  # a label configured with its colon
        ("Restaurant Names: Foo", "Restaurant Name", None),
        ("Owner Kitchen: x", "Owner", None),
        ("Foo Restaurant Name: x", "Restaurant Name", None),
        ("", "Restaurant Name", None),
    ],
)
def test_labelled_value(text: str, label: str, expected: str | None) -> None:
    assert labelled_value(text, label) == expected
