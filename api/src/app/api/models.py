"""Field types shared by the request bodies."""

from __future__ import annotations

import unicodedata
from typing import Annotated

from pydantic import AfterValidator

__all__ = ["PlainText"]


def _plain_text(value: str) -> str:
    """Refuses text Postgres cannot store or that no client sends: a NUL (``text`` cannot hold
    one) or a lone surrogate (JSON allows ``"\\ud800"``; it is not valid UTF-8)."""
    if any(char == "\x00" or unicodedata.category(char) == "Cs" for char in value):
        raise ValueError("must not contain NUL or surrogate characters")
    return value


# Free text from the user (a 422 ``validation_error`` when it holds NUL or a surrogate). Its
# length limit is set where it is used, with ``Field(max_length=...)``.
PlainText = Annotated[str, AfterValidator(_plain_text)]
