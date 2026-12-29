"""Logos that say something no text on the invoice says (Toing's bills never print "Toing").

A known logo becomes one line of the extracted document, ``[logo <name>]``, where the picture is
printed, so the parser, the layout fingerprint and the stored snapshot all see it. Any other
picture is ignored: nothing of it is decoded or kept.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any, Final, cast

__all__ = ["SYNTHETIC_LOGOS", "SWIGGY", "TOING", "known_logo", "logo_line"]

SWIGGY: Final = "swiggy"
TOING: Final = "toing"

# (width, height, SHA-256 of the decoded pixels) -> name. From 18 real bills, where each logo's
# pixels are the same in every file.
_KNOWN: Final[Mapping[tuple[int, int, str], str]] = {
    (392, 236, "d83305234d91804e884e4e64d31a4fe761226c9bf71cb0d767214a736d26ee4c"): TOING,
    (400, 130, "3ae3d39ab6b0323f20793212073ac0162707885148d2e810a868b479b5cb32a0"): SWIGGY,
}
# Stand-ins for the test invoices, which must not carry a real brand's picture: a 2 x 1 pixel RGB
# image each.
SYNTHETIC_LOGOS: Final[Mapping[str, bytes]] = {
    TOING: b"\x00\x50\xa0\x01\x51\xa1",
    SWIGGY: b"\x02\x52\xa2\x03\x53\xa3",
}
_LOGOS: Final = dict(_KNOWN) | {
    (2, 1, hashlib.sha256(pixels).hexdigest()): name for name, pixels in SYNTHETIC_LOGOS.items()
}
_SIZES: Final = frozenset((width, height) for width, height, _ in _LOGOS)
# The real ones are 6 and 20 KB in the file. Nothing larger is decoded.
_MAX_STORED_BYTES: Final = 64 * 1024


def logo_line(name: str) -> str:
    """The text a known logo becomes. No colon: it is not a label with a value."""
    return f"[logo {name}]"


def known_logo(image: Mapping[str, Any]) -> str | None:
    """The name of the logo a pdfplumber image is, or None. Only an image of a known logo's size
    is decoded."""
    width, height = cast("tuple[int, int]", image["srcsize"])
    stream = image["stream"]
    if (width, height) not in _SIZES or len(stream.rawdata or b"") > _MAX_STORED_BYTES:
        return None
    return _LOGOS.get((width, height, hashlib.sha256(stream.get_data()).hexdigest()))
