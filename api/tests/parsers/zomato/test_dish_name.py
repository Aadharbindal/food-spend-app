"""Tests for the check that a name's continuation line reads like part of a dish name."""

import pytest

from app.parsers.zomato import labels
from app.parsers.zomato.dish_name import looks_like_dish_name


@pytest.mark.parametrize(
    "text",
    [
        "Biryani Family Pack",
        "(Half)",
        "With Naan And Raita",
        "Combo",
        "पनीर टिक्का",
        "Chef's Special 2 Pc",
        "x" * 40,
    ],
)
def test_dish_like_lines_pass(text: str) -> None:
    assert looks_like_dish_name(text)


@pytest.mark.parametrize(
    "text",
    [
        "x" * 41,
        "  " + "x" * 41 + "  ",
        "Ref 12345",
        "Call 9876543210",
        "Table: 4",
        "Special Instructions",
        "Notes ring bell",
        "mail me@example.com",
        "Please make it hot",
        "RING THE BELL",
        "dont add onion",
        "Don't add onion",
        "Don’t add onion",
        "no onion",
        "Less oil, extra cheese",
    ],
    ids=[
        "too-long",
        "too-long-after-strip",
        "five-digit-run",
        "phone-number",
        "colon",
        "instruction-pattern-instructions",
        "instruction-pattern-notes",
        "instruction-pattern-email",
        "word-please",
        "word-ring-uppercase",
        "word-dont",
        "word-dont-apostrophe",
        "word-dont-curly-apostrophe",
        "word-no",
        "words-less-extra",
    ],
)
def test_instruction_like_lines_fail(text: str) -> None:
    assert not looks_like_dish_name(text)


def test_four_digits_are_fine() -> None:
    assert looks_like_dish_name("Combo 1234")


def test_instruction_words_match_whole_words_only() -> None:
    """ "Nobu" or "Gateau" must not trip the words "no" or "gate"."""
    assert looks_like_dish_name("Nobu Gateau Platter")


def test_the_redaction_instruction_patterns_are_reused_not_copied() -> None:
    assert labels.INSTRUCTION_PATTERNS
    assert labels.INSTRUCTION_WORDS[0] == "please"
