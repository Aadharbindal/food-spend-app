"""Text-and-geometry view of an invoice PDF, and its JSON form for snapshots."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from typing import Any, cast

import pdfplumber

from app.parsers.logos import known_logo, logo_line

__all__ = [
    "SNAPSHOT_SCHEMA_VERSION",
    "ExtractedDocument",
    "Line",
    "Page",
    "SnapshotFormatError",
    "Word",
    "load_document",
]

# Version of the stored snapshot JSON; see docs/parsers/snapshot-format.md before changing it.
SNAPSHOT_SCHEMA_VERSION = 1
SNAPSHOT_DECIMALS = 2

# Words whose tops differ by no more than this (in PDF points) share a line.
LINE_TOLERANCE_PT = 3.0


class SnapshotFormatError(ValueError):
    """A stored snapshot is not in the exact v1 format."""


@dataclass(frozen=True)
class Word:
    text: str
    x0: float
    top: float
    x1: float
    bottom: float


@dataclass(frozen=True)
class Line:
    text: str
    words: tuple[Word, ...]
    top: float
    bottom: float


@dataclass(frozen=True)
class Page:
    number: int  # 1-based
    width: float
    height: float
    lines: tuple[Line, ...]


@dataclass(frozen=True)
class ExtractedDocument:
    pages: tuple[Page, ...]
    producer: str | None

    @property
    def text(self) -> str:
        return "\n".join(line.text for page in self.pages for line in page.lines)

    def to_json(self) -> str:
        """Snapshot JSON (format v1, see docs/parsers/snapshot-format.md); floats are 2 decimals."""
        return json.dumps(
            {
                "schema_version": SNAPSHOT_SCHEMA_VERSION,
                "producer": self.producer,
                "pages": [_page_to_dict(page) for page in self.pages],
            }
        )

    @classmethod
    def from_json(cls, raw: str) -> ExtractedDocument:
        """Strict inverse of ``to_json``; raises ``SnapshotFormatError`` on anything unexpected."""
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as error:
            raise SnapshotFormatError(f"snapshot is not valid JSON: {error}") from error
        # Version first: a future format has different keys and must fail as "unsupported version".
        if not isinstance(data, dict):
            raise SnapshotFormatError("snapshot document must be an object")
        version = cast("dict[str, Any]", data).get("schema_version")
        # bool is an int subclass; True == 1 must not pass as version 1.
        if type(version) is not int or version != SNAPSHOT_SCHEMA_VERSION:
            raise SnapshotFormatError(f"unsupported snapshot schema_version: {version!r}")
        document = _expect_keys(
            cast("dict[str, Any]", data), {"schema_version", "producer", "pages"}, "document"
        )
        return cls(
            pages=tuple(_page_from_dict(page) for page in _expect_list(document["pages"])),
            producer=_optional_str(document["producer"], "producer"),
        )


def _expect_keys(value: object, keys: set[str], where: str) -> dict[str, Any]:
    """The value as a dict whose keys are exactly ``keys``; anything else is refused."""
    if not isinstance(value, dict):
        raise SnapshotFormatError(f"snapshot {where} must be an object")
    found = set(cast("dict[str, Any]", value))
    if found != keys:
        problems = sorted(found ^ keys)
        raise SnapshotFormatError(f"snapshot {where} has unknown or missing keys: {problems}")
    return cast("dict[str, Any]", value)


def _text(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise SnapshotFormatError(f"snapshot {name} must be a string")
    return value


def _optional_str(value: object, name: str) -> str | None:
    return None if value is None else _text(value, name)


def _integer(value: object, name: str) -> int:
    if type(value) is not int:  # bool is an int subclass and is not a number here
        raise SnapshotFormatError(f"snapshot {name} must be an integer")
    return value


def _coordinate(value: object, name: str) -> float:
    if type(value) not in (int, float):
        raise SnapshotFormatError(f"snapshot {name} must be a number")
    return float(cast("float", value))


def _expect_list(value: object) -> list[Any]:
    if not isinstance(value, list):
        raise SnapshotFormatError("snapshot expected a list")
    return cast("list[Any]", value)


def _page_to_dict(page: Page) -> dict[str, Any]:
    return {
        "number": page.number,
        "width": _round(page.width),
        "height": _round(page.height),
        "lines": [
            {
                "text": line.text,
                "top": _round(line.top),
                "bottom": _round(line.bottom),
                "words": [
                    {
                        "text": word.text,
                        "x0": _round(word.x0),
                        "top": _round(word.top),
                        "x1": _round(word.x1),
                        "bottom": _round(word.bottom),
                    }
                    for word in line.words
                ],
            }
            for line in page.lines
        ],
    }


def _round(value: float) -> float:
    return round(value, SNAPSHOT_DECIMALS)


def _page_from_dict(raw: object) -> Page:
    data = _expect_keys(raw, {"number", "width", "height", "lines"}, "page")
    return Page(
        number=_integer(data["number"], "number"),
        width=_coordinate(data["width"], "width"),
        height=_coordinate(data["height"], "height"),
        lines=tuple(_line_from_dict(line) for line in _expect_list(data["lines"])),
    )


def _line_from_dict(raw: object) -> Line:
    data = _expect_keys(raw, {"text", "top", "bottom", "words"}, "line")
    return Line(
        text=_text(data["text"], "text"),
        words=tuple(_word_from_dict(word) for word in _expect_list(data["words"])),
        top=_coordinate(data["top"], "top"),
        bottom=_coordinate(data["bottom"], "bottom"),
    )


def _word_from_dict(raw: object) -> Word:
    data = _expect_keys(raw, {"text", "x0", "top", "x1", "bottom"}, "word")
    return Word(
        _text(data["text"], "text"),
        _coordinate(data["x0"], "x0"),
        _coordinate(data["top"], "top"),
        _coordinate(data["x1"], "x1"),
        _coordinate(data["bottom"], "bottom"),
    )


def load_document(pdf_bytes: bytes) -> ExtractedDocument:
    """Extract words with positions and group them into lines. A known logo (``app.parsers.logos``)
    adds a line of its own.

    Parses untrusted input, so call it only inside the sandbox worker.
    """
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        pages = tuple(
            Page(
                number=page.page_number,
                width=float(page.width),
                height=float(page.height),
                lines=_with_logos(
                    _group_into_lines(
                        [
                            Word(
                                w["text"],
                                float(w["x0"]),
                                float(w["top"]),
                                float(w["x1"]),
                                float(w["bottom"]),
                            )
                            for w in page.extract_words()
                        ]
                    ),
                    page.images,
                ),
            )
            for page in pdf.pages
        )
        # pdfplumber types its metadata dict as Unknown; narrow it explicitly.
        metadata: dict[str, Any] = pdf.metadata or {}  # pyright: ignore[reportUnknownMemberType]
        producer = metadata.get("Producer")
    return ExtractedDocument(
        pages=pages, producer=producer if isinstance(producer, str) and producer else None
    )


def _group_into_lines(words: list[Word]) -> tuple[Line, ...]:
    """Top-to-bottom, left-to-right; a word joins the line whose first word it sits level with."""
    rows: list[list[Word]] = []
    for word in sorted(words, key=lambda w: (w.top, w.x0)):
        if rows and word.top - rows[-1][0].top <= LINE_TOLERANCE_PT:
            rows[-1].append(word)
        else:
            rows.append([word])
    return tuple(_make_line(sorted(row, key=lambda w: w.x0)) for row in rows)


def _with_logos(lines: tuple[Line, ...], images: list[dict[str, Any]]) -> tuple[Line, ...]:
    """The lines, with one more for each known logo, where it is printed."""
    logos: list[Line] = []
    for image in images:
        name = known_logo(image)
        if name is not None:
            top, x0 = float(image["top"]), float(image["x0"])
            word = Word(logo_line(name), x0, top, float(image["x1"]), float(image["bottom"]))
            logos.append(_make_line([word]))
    return tuple(sorted((*lines, *logos), key=lambda line: line.top)) if logos else lines


def _make_line(words: list[Word]) -> Line:
    return Line(
        text=" ".join(word.text for word in words),
        words=tuple(words),
        top=min(word.top for word in words),
        bottom=max(word.bottom for word in words),
    )
