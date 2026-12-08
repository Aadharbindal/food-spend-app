"""The one parser for printed ``Label: value`` lines (header fields, block starts)."""

from __future__ import annotations

import re

__all__ = ["labelled_value"]


def labelled_value(text: str, label: str) -> str | None:
    """The value of a ``<label>: <value>`` line, or ``None`` if ``text`` is not that line.

    ``text`` (stripped) must be the whole label, an optional ``.`` ("Invoice No.:"), then a
    colon and the value, or nothing more (the bare label, as a redaction stub is). The label
    matches in any case and as a whole: "Owner Kitchen: x" is not an "Owner" line, and neither
    is "Restaurant Names: x" a "Restaurant Name" line. A label configured with its own trailing
    colon ("Name:") is the same label as without it.

    Returns the stripped value: ``""`` for the bare label or ``Label:`` with nothing after it.
    """
    pattern = rf"{re.escape(label.rstrip(':').rstrip())}\.?\s*(?:$|:\s*(?P<value>.*))"
    match = re.fullmatch(pattern, text.strip(), re.IGNORECASE | re.DOTALL)
    if match is None:
        return None
    return (match["value"] or "").strip()
