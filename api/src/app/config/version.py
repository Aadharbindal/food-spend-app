"""App versions as sent in ``X-App-Version``: plain ``MAJOR.MINOR.PATCH``.

Anything else counts as unknown, and the version gate (``app.api.dependencies``) refuses it,
so a malformed header cannot slip past the comparison.
"""

from __future__ import annotations

import re

__all__ = ["parse_version"]

# Up to 6 digits a part: real versions are far shorter, and this bounds the work on hostile input.
SEMVER = re.compile(r"(\d{1,6})\.(\d{1,6})\.(\d{1,6})")


def parse_version(text: str) -> tuple[int, int, int] | None:
    """``"1.10.0"`` -> ``(1, 10, 0)``, so versions compare numerically; ``None`` if malformed."""
    match = SEMVER.fullmatch(text)
    if match is None:
        return None
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch
