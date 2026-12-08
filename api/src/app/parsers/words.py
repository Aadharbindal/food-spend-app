"""Split text into comparable words, in any script.

Used to tell whether two printed names share a word (a restaurant name and the customer's name,
see ``app.parsers.redaction``), and by the real-sample leak test to collect personal words.
"""

from __future__ import annotations

import unicodedata

__all__ = ["MIN_WORD_LENGTH", "significant_words"]

# Shorter words ("Al", "Ng", "of") are too common to say two names share anything. Counted in
# code points, not graphemes: for Latin text the two are the same, and in Devanagari a short
# real name such as "राम" (2 letters + a vowel sign = 3 code points, 2 graphemes) must still
# count. Counting graphemes or letters would drop it, and a dropped word can never flag a
# customer name; a word kept too eagerly only sends an invoice to review.
MIN_WORD_LENGTH = 3

# Unicode categories that make up a word: letters (L*), digits (N*) and combining marks (M*).
# Python's ``\w`` misses the marks, so it splits "राजेश" into single letters at every vowel
# sign and virama, and no Devanagari word would ever be 3 characters long.
_WORD_CATEGORIES = frozenset("LNM")
# Zero-width joiner and non-joiner (category Cf) shape Indic conjuncts ("क्\u200dष"), so they stay
# inside a word instead of splitting a name in two.
_WORD_JOINERS = frozenset("\u200c\u200d")


def significant_words(text: str) -> set[str]:
    """The case-folded runs of letters, digits and combining marks in ``text`` that are at
    least ``MIN_WORD_LENGTH`` code points long. Everything else separates words.

    The text is NFC-normalised first, so a composed "José" and a decomposed "Jose" + U+0301
    give the same word.
    """
    words: set[str] = set()
    current: list[str] = []
    folded = unicodedata.normalize("NFC", text.casefold())
    for char in f"{folded} ":  # the trailing space ends the last word
        if unicodedata.category(char)[0] in _WORD_CATEGORIES or char in _WORD_JOINERS:
            current.append(char)
            continue
        # A run of joiners alone is not a word: it needs at least one letter, digit or mark.
        if len(current) >= MIN_WORD_LENGTH and not _WORD_JOINERS.issuperset(current):
            words.add("".join(current))
        current = []
    return words
