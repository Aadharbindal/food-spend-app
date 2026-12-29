"""Whether a line that continues an item name on a Zomato invoice reads like part of it."""

from __future__ import annotations

from app.parsers.free_text import reads_as_dish_name
from app.parsers.zomato import labels

__all__ = ["looks_like_dish_name"]


def looks_like_dish_name(text: str) -> bool:
    """``reads_as_dish_name`` with Zomato's instruction patterns."""
    return reads_as_dish_name(text, labels.INSTRUCTION_PATTERNS)
