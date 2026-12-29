"""Tests for recognising a logo from its pixels."""

from typing import Any

import pytest

from app.parsers.logos import SYNTHETIC_LOGOS, TOING, known_logo, logo_line


class FakeStream:
    """A PDF image stream that says whether it was decoded."""

    def __init__(self, pixels: bytes, stored: int = 10) -> None:
        self.rawdata: bytes | None = b"x" * stored
        self.decoded = False
        self._pixels = pixels

    def get_data(self) -> bytes:
        self.decoded = True
        return self._pixels


def image(stream: FakeStream, size: tuple[int, int] = (2, 1)) -> dict[str, Any]:
    return {"srcsize": size, "stream": stream}


def test_a_known_logo_is_named() -> None:
    assert known_logo(image(FakeStream(SYNTHETIC_LOGOS[TOING]))) == TOING
    assert logo_line(TOING) == "[logo toing]"


def test_other_pixels_of_the_same_size_are_not_a_logo() -> None:
    assert known_logo(image(FakeStream(b"\x00" * 6))) is None


@pytest.mark.parametrize(
    ("size", "stored"), [((200, 200), 10), ((392, 236), 65 * 1024)], ids=["size", "stored bytes"]
)
def test_a_picture_that_cannot_be_a_logo_is_never_decoded(
    size: tuple[int, int], stored: int
) -> None:
    stream = FakeStream(SYNTHETIC_LOGOS[TOING], stored)
    assert known_logo(image(stream, size)) is None
    assert not stream.decoded
