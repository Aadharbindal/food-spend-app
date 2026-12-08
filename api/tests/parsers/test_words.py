"""Tests for the shared word tokeniser used to compare names across scripts."""

import pytest

from app.parsers.words import significant_words


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Demo Person", {"demo", "person"}),
        ("DEMO person", {"demo", "person"}),  # case-insensitive
        ("Al Ng Cafe", {"cafe"}),  # words under 3 characters are left out
        ("Unit-2: Annexe_B", {"unit", "annexe"}),  # punctuation and "_" split words
        ("Flat 302000", {"flat", "302000"}),  # digits count as word characters
        # Devanagari: vowel signs (Mc/Mn) and virama belong to the word, not split it.
        ("राजेश कुमार", {"राजेश", "कुमार"}),
        ("श्वेता", {"श्वेता"}),  # conjunct with a virama stays one word
        ("राम", {"राम"}),  # 3 code points (2 letters + a vowel sign): a short name is kept
        ("रा", set[str]()),  # 2 code points: too short, like "Al"
        ("Test Kitchen राजेश", {"test", "kitchen", "राजेश"}),  # mixed scripts
    ],
)
def test_significant_words(text: str, expected: set[str]) -> None:
    assert significant_words(text) == expected


def test_decomposed_accent_stays_in_its_word() -> None:
    """A combining accent (Mn, as in decomposed text) is part of the word, never a separator."""
    assert significant_words("Café Nord") == {"café", "nord"}  # NFC composes it


def test_composed_and_decomposed_spellings_give_the_same_word() -> None:
    """NFC first: "José" typed either way must match, or a customer name could slip through."""
    assert significant_words("José Kumar") == significant_words("José Kumar")


@pytest.mark.parametrize("joiner", ["\u200d", "\u200c"])
def test_zwj_and_zwnj_stay_inside_a_word(joiner: str) -> None:
    """ZWJ/ZWNJ (category Cf) shape Indic conjuncts: they must not split a name in two."""
    word = f"क्{joiner}षम"
    assert significant_words(f"Test {word}") == {"test", word}


def test_a_run_of_joiners_alone_is_not_a_word() -> None:
    assert significant_words("ab \u200c\u200d\u200c\u200d cd") == set()
