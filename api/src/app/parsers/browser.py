"""PDFs a browser made, by printing a web page or an email."""

from __future__ import annotations

import re

__all__ = ["BROWSER_PRODUCER", "without_version"]

BROWSER_PRODUCER = "Skia/PDF"
# "Skia/PDF m128": the version changes every month.
_WITH_VERSION = re.compile(rf"{re.escape(BROWSER_PRODUCER)} m\d+")


def without_version(producer: str | None) -> str | None:
    """The producer without the browser's version, so a layout keeps its fingerprint."""
    return BROWSER_PRODUCER if _WITH_VERSION.fullmatch(producer or "") else producer
