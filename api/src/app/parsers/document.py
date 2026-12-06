"""Text-and-geometry view of an invoice PDF, and its JSON form for snapshots."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from typing import Any

import pdfplumber

__all__ = ["ExtractedDocument", "Line", "Page", "Word", "load_document"]

# Words whose tops differ by no more than this (in PDF points) share a line.
LINE_TOLERANCE_PT = 3.0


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
        """Lossless JSON form: the redacted document is stored as a snapshot and re-parsed."""
        return json.dumps(
            {"producer": self.producer, "pages": [_page_to_dict(page) for page in self.pages]}
        )

    @classmethod
    def from_json(cls, raw: str) -> ExtractedDocument:
        data = json.loads(raw)
        return cls(
            pages=tuple(_page_from_dict(page) for page in data["pages"]),
            producer=data["producer"],
        )


def _page_to_dict(page: Page) -> dict[str, Any]:
    return {
        "number": page.number,
        "width": page.width,
        "height": page.height,
        "lines": [
            {
                "text": line.text,
                "top": line.top,
                "bottom": line.bottom,
                "words": [
                    [word.text, word.x0, word.top, word.x1, word.bottom] for word in line.words
                ],
            }
            for line in page.lines
        ],
    }


def _page_from_dict(data: dict[str, Any]) -> Page:
    lines = tuple(
        Line(
            text=line["text"],
            words=tuple(Word(*word) for word in line["words"]),
            top=line["top"],
            bottom=line["bottom"],
        )
        for line in data["lines"]
    )
    return Page(number=data["number"], width=data["width"], height=data["height"], lines=lines)


def load_document(pdf_bytes: bytes) -> ExtractedDocument:
    """Extract words with positions and group them into lines.

    Parses untrusted input, so call it only inside the sandbox worker.
    """
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        pages = tuple(
            Page(
                number=page.page_number,
                width=float(page.width),
                height=float(page.height),
                lines=_group_into_lines(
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


def _make_line(words: list[Word]) -> Line:
    return Line(
        text=" ".join(word.text for word in words),
        words=tuple(words),
        top=min(word.top for word in words),
        bottom=max(word.bottom for word in words),
    )
