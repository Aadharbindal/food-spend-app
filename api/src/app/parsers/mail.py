"""An order email as it was sent, as the same lines its printed PDF has.

A printed email and the email itself say the same, so one parser reads both: this gives the lines
of the page, under the subject and the line with the sender and the day, as a mail program prints
them. Places are made up, one line under the other, because HTML has none.

The page is untrusted input, so ``read_mail`` runs only inside the sandbox worker. ``attached_pdfs``
only takes the email apart, and only after its sender was checked (``app.identity.mail_sender``);
what it finds goes to the sandbox like any other PDF.
"""

from __future__ import annotations

import re
from email import message_from_bytes, policy
from email.headerregistry import AddressHeader, DateHeader
from email.message import EmailMessage, MIMEPart
from html.parser import HTMLParser

from app.parsers.document import ExtractedDocument, Line, Page, Word
from app.parsers.field_lines import line_with_text
from app.parsers.timeutil import IST

__all__ = ["MAIL_PRODUCER", "MAX_ATTACHMENTS", "MailFormatError", "attached_pdfs", "read_mail"]

# What made the document, where a PDF names its program.
MAIL_PRODUCER = "email"
# An order has at most three bills; a few more are still no reason to refuse it.
MAX_ATTACHMENTS = 8

_PDF_MAGIC = b"%PDF-"
_PAGE_WIDTH, _LINE_HEIGHT, _LINE_PITCH, _CHAR_WIDTH = 595.0, 10.0, 25.0, 5.0
# These start a line of their own, and end one; all other tags are part of a line.
_BLOCKS = frozenset({"p", "div", "table", "tr", "br", "h1", "h2", "h3", "h4", "h5", "h6", "li"})
# Cells of one row are one line, with a space between them.
_CELLS = frozenset({"td", "th"})
_NOT_SHOWN = frozenset({"style", "script", "title"})
_INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u2060\ufeff]")


class MailFormatError(ValueError):
    """Not an email this can read. Carries nothing of the email."""


def read_mail(raw: bytes) -> ExtractedDocument:
    """The page of ``raw``; ``MailFormatError`` if it has none."""
    message = message_from_bytes(raw, policy=policy.default)
    body = message.get_body(("html",))
    if body is None:
        raise MailFormatError("the email has no HTML part")
    page = _PageText()
    page.feed(_text_of(body))
    page.close()
    lines = [*_head(message), *page.lines()]
    return _document(lines)


def attached_pdfs(raw: bytes) -> tuple[bytes, ...]:
    """What is attached and is a PDF by its content: its type and name are only what it claims."""
    message = message_from_bytes(raw, policy=policy.default)
    contents = (part.get_payload(decode=True) for part in message.iter_attachments())
    pdfs = tuple(c for c in contents if isinstance(c, bytes) and c.startswith(_PDF_MAGIC))
    if len(pdfs) > MAX_ATTACHMENTS:
        raise MailFormatError("the email has too many bills")
    return pdfs


def _text_of(part: MIMEPart) -> str:
    try:
        content = part.get_content()
    except (LookupError, ValueError) as error:  # an unknown charset or transfer encoding
        raise MailFormatError("the email's page cannot be decoded") from error
    if not isinstance(content, str):
        raise MailFormatError("the email's page is no text")
    return content


def _head(message: EmailMessage) -> list[str]:
    """The subject, and "Swiggy <sender> Sat, 07 Nov 2026 at 12:18"."""
    subject, sender, date = message["Subject"], message["From"], message["Date"]
    lines = [_one_line(str(subject or ""))]
    if isinstance(sender, AddressHeader) and sender.addresses:
        sent = date.datetime if isinstance(date, DateHeader) else None
        day = "" if sent is None else f" {sent.astimezone(IST):%a, %d %b %Y at %H:%M}"
        first = sender.addresses[0]
        lines.append(_one_line(f"{first.display_name} <{first.addr_spec}>{day}"))
    return [line for line in lines if line]


def _one_line(text: str) -> str:
    return " ".join(_INVISIBLE.sub("", text).split())


class _PageText(HTMLParser):
    """The lines a reader of the page sees."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._pieces: list[str] = []
        self._lines: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _NOT_SHOWN:
            self._hidden += 1
        self._at_tag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in _NOT_SHOWN and self._hidden:
            self._hidden -= 1
        self._at_tag(tag)

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self._pieces.append(data)

    def lines(self) -> list[str]:
        self._end_line()
        return self._lines

    def _at_tag(self, tag: str) -> None:
        if tag in _BLOCKS:
            self._end_line()
        elif tag in _CELLS:
            self._pieces.append(" ")

    def _end_line(self) -> None:
        text = _one_line("".join(self._pieces))
        self._pieces.clear()
        if text:
            self._lines.append(text)


def _document(texts: list[str]) -> ExtractedDocument:
    lines = tuple(_line(text, number * _LINE_PITCH) for number, text in enumerate(texts, start=1))
    height = (len(lines) + 2) * _LINE_PITCH
    return ExtractedDocument((Page(1, _PAGE_WIDTH, height, lines),), MAIL_PRODUCER)


def _line(text: str, top: float) -> Line:
    words: list[Word] = []
    x = 0.0
    for word in text.split(" "):
        end = x + len(word) * _CHAR_WIDTH
        words.append(Word(word, x, top, end, top + _LINE_HEIGHT))
        x = end + _CHAR_WIDTH
    return line_with_text(text, words)
