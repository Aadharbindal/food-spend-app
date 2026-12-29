"""Free text on an invoice: what may be a customer's instruction or contact, and what may be a
dish name. Shared by every platform's redaction labels and table reader."""

from __future__ import annotations

import re

__all__ = [
    "CONTACT_LINE",
    "EMAIL",
    "INDIAN_MOBILE",
    "INSTRUCTION_LINE",
    "INSTRUCTION_WORDS",
    "NO_CUSTOMER_WORDS",
    "ONE_CELL",
    "reads_as_dish_name",
    "split_variant",
]

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# 10 digits starting 6-9, optionally written "98765 43210" or "98765-43210", optionally
# prefixed "+91", "91" or "0" (with a space or hyphen). Not part of a longer number or amount.
INDIAN_MOBILE = r"(?<![\d.])(?:(?:\+?91|0)[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d|\.\d)"
# "Instructions", "Special Instructions: ...", "Delivery Note ring bell", "Notes", ...
# No business or tax line a parser needs starts with these words.
INSTRUCTION_LINE = re.compile(
    r"^\s*(?:(?:special|order|delivery|cooking)\s+)?(?:instructions?|notes?|requests?)\b",
    re.IGNORECASE,
)
CONTACT_LINE = re.compile(r"^\s*(phone|mobile|mob\.?|contact|tel\.?|e-?mail)\b", re.IGNORECASE)
# Guards for a free-text field that must be one cell: no word of a customer field in it, and
# words joined by single spaces with no colon.
NO_CUSTOMER_WORDS = (
    r"(?!.*\b(?:customer|recipient|buyer|consignee|bill(?:ed)?\s+to|ship(?:ped)?\s+to"
    r"|deliver(?:y|ed)?\s+(?:to|address)|ordered\s+by|contact|user)\b)"
)
ONE_CELL = r"[^\s:]+(?: [^\s:]+)*"
# Whole words (any case) that make a name's continuation line look like a customer's
# instruction rather than part of a dish name; see ``reads_as_dish_name``.
INSTRUCTION_WORDS: tuple[str, ...] = (
    "please",
    "pls",
    "plz",
    "ring",
    "bell",
    "call",
    "phone",
    "gate",
    "floor",
    "flat",
    "door",
    "deliver",
    "delivery",
    "address",
    "landmark",
    "near",
    "less",
    "extra",
    "spicy",
    "no",
    "dont",
    "don't",
    "without",
    "cutlery",
    "note",
    "instruction",
    # Hinglish
    "kripya",
    "bajao",
    "bajana",
    "ghanti",
    "darwaza",
    "darwaze",
    "rakh",
    "rakhna",
    "rakhdo",
    "bhaiya",
    "mat",
)

MAX_DISH_LINE_LENGTH = 40
_DIGIT_RUN = re.compile(r"\d{5,}")
_WORD = re.compile(r"[\w']+")


def reads_as_dish_name(text: str, instruction_patterns: tuple[re.Pattern[str], ...]) -> bool:
    """True iff ``text`` is short, has no long number or colon, matches none of the platform's
    ``instruction_patterns`` and contains no whole instruction word.

    A wrapped item name is built from several printed lines, and a continuation line is free
    text: a customer's instruction ("please ring bell") printed there would reach the name and the
    stored snapshot. The check is deliberately narrow, so ordinary wrapped dish names keep their
    snapshot (owner decision, design 7.5)."""
    text = text.strip()
    if len(text) > MAX_DISH_LINE_LENGTH or _DIGIT_RUN.search(text) or ":" in text:
        return False
    if any(pattern.search(text) for pattern in instruction_patterns):
        return False
    # Typographic quotes are plain ones ("don’t"); quotes around a word do not hide it ("'no'").
    plain = text.replace("’", "'").replace("‘", "'")
    words = {word.strip("'").lower() for word in _WORD.findall(plain)}
    return words.isdisjoint(INSTRUCTION_WORDS)


# "Masala Dosa (Large)": the bracketed tail of an item name is its variant.
_VARIANT = re.compile(r"(?P<name>.+?)\s*\((?P<variant>[^()]+)\)")


def split_variant(printed_name: str) -> tuple[str, str | None]:
    """The item's name and its bracketed variant, if it has one."""
    match = _VARIANT.fullmatch(printed_name)
    if match is None:
        return printed_name, None
    return match["name"], match["variant"]
