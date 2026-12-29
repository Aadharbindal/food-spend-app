"""Lines built from the words of a page that prints labels and values in columns.

Shared by the layouts that need an ``arrange`` step (``RedactionLabels.arrange``).
"""

from __future__ import annotations

from collections.abc import Sequence

from app.parsers.document import Line, Word

__all__ = ["field_line", "line_with_text"]

# A wider gap between two words of one value (they are 3 pt apart) may be a second value beside
# it: kept visible as two spaces, which redaction never lets through.
_WORD_GAP_PT = 10.0


def field_line(words: Sequence[Word]) -> Line:
    """One field's line, with a gap inside its value kept visible."""
    text = words[0].text
    for before, word in zip(words, words[1:], strict=False):
        # The gap between a label and its value is the layout's own.
        beside = word.x0 - before.x1 > _WORD_GAP_PT and not before.text.endswith(":")
        text += ("  " if beside else " ") + word.text
    return line_with_text(text, words)


def line_with_text(text: str, words: Sequence[Word]) -> Line:
    return Line(text, tuple(words), min(w.top for w in words), max(w.bottom for w in words))
