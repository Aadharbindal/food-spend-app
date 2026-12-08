"""Whether a line that continues an item name reads like part of a dish name.

A wrapped item name is built from several printed lines, and a continuation line is free text:
a customer's instruction ("please ring bell") printed there would reach the name and the stored
snapshot. This check is deliberately narrow, so ordinary wrapped dish names keep their snapshot
(owner decision, design 7.5).
"""

from __future__ import annotations

import re

from app.parsers.zomato import labels

__all__ = ["looks_like_dish_name"]

MAX_DISH_LINE_LENGTH = 40
_DIGIT_RUN = re.compile(r"\d{5,}")
_WORD = re.compile(r"[\w']+")


def looks_like_dish_name(text: str) -> bool:
    """True iff ``text`` is short, has no long number or colon, matches no redaction instruction
    pattern and contains no whole instruction word."""
    text = text.strip()
    if len(text) > MAX_DISH_LINE_LENGTH or _DIGIT_RUN.search(text) or ":" in text:
        return False
    if any(pattern.search(text) for pattern in labels.INSTRUCTION_PATTERNS):
        return False
    # Typographic quotes are plain ones ("don’t"); quotes around a word do not hide it ("'no'").
    plain = text.replace("’", "'").replace("‘", "'")
    words = {word.strip("'").lower() for word in _WORD.findall(plain)}
    return words.isdisjoint(labels.INSTRUCTION_WORDS)
