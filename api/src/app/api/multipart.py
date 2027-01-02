"""Reading a ``multipart/form-data`` body part by part while it streams, so one that is too large is
refused before it is buffered. Only each part's ``name`` is read from its headers: a file name is
never read, logged or stored."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import aclosing
from typing import TYPE_CHECKING

from fastapi import Request
from python_multipart.exceptions import FormParserError
from python_multipart.multipart import MultipartParser, parse_options_header

from app.api.errors import ApiError, ApiErrorCode, error_for

if TYPE_CHECKING:
    from python_multipart.multipart import MultipartCallbacks

__all__ = ["MULTIPART_OVERHEAD_BYTES", "read_parts"]

# Room for the multipart framing around the parts (boundary lines and part headers).
MULTIPART_OVERHEAD_BYTES = 64 * 1024


def _too_large() -> ApiError:
    return error_for(ApiErrorCode.FILE_TOO_LARGE)


def _wrong_parts() -> ApiError:
    return error_for(ApiErrorCode.VALIDATION_ERROR)


class _Parts:
    """Multipart parser callbacks that keep the content of the ``wanted`` parts, each up to its
    number of bytes.

    A second part of a wanted name is a 422 as soon as its headers end, and so is any other part
    unless ``others_skipped``. Of the headers only ``Content-Disposition``'s ``name`` is read."""

    def __init__(self, wanted: Mapping[bytes, int], *, others_skipped: bool) -> None:
        self._wanted = wanted
        self._others_skipped = others_skipped
        self._header_name = bytearray()
        self._header_value = bytearray()
        self._part_name: bytes | None = None
        self._contents: dict[bytes, bytearray] = {}
        self._ended = False

    def callbacks(self) -> MultipartCallbacks:
        return {
            "on_part_begin": self._on_part_begin,
            "on_header_field": self._on_header_field,
            "on_header_value": self._on_header_value,
            "on_header_end": self._on_header_end,
            "on_headers_finished": self._on_headers_finished,
            "on_part_data": self._on_part_data,
            "on_end": self._on_end,
        }

    def contents(self) -> dict[bytes, bytes]:
        """Each wanted part's bytes, once the body ended properly with all of them."""
        if not self._ended or self._contents.keys() != self._wanted.keys():
            raise _wrong_parts()
        return {name: bytes(content) for name, content in self._contents.items()}

    def _on_part_begin(self) -> None:
        self._part_name = None

    def _on_header_field(self, data: bytes, start: int, end: int) -> None:
        self._header_name += data[start:end]

    def _on_header_value(self, data: bytes, start: int, end: int) -> None:
        self._header_value += data[start:end]

    def _on_header_end(self) -> None:
        if bytes(self._header_name).strip().lower() == b"content-disposition":
            _, options = parse_options_header(bytes(self._header_value))
            self._part_name = options.get(b"name")
        self._header_name.clear()
        self._header_value.clear()

    def _on_headers_finished(self) -> None:
        name = self._part_name
        if name is not None and name in self._wanted and name not in self._contents:
            self._contents[name] = bytearray()
        elif name in self._wanted or not self._others_skipped:
            raise _wrong_parts()

    def _on_part_data(self, data: bytes, start: int, end: int) -> None:
        name = self._part_name
        if name is None or name not in self._wanted:
            return
        content = self._contents[name]
        content += data[start:end]
        if len(content) > self._wanted[name]:
            raise _too_large()

    def _on_end(self) -> None:
        self._ended = True


def _declared_length(request: Request) -> int:
    """``Content-Length`` as sent, or 0 when absent (a chunked body) or not a number."""
    declared = request.headers.get("content-length", "")
    return int(declared) if declared.isascii() and declared.isdigit() else 0


def _multipart_parser(content_type: str | None, parts: _Parts) -> MultipartParser:
    """A streaming parser for a ``multipart/form-data`` body with a boundary; else 422."""
    media_type, options = parse_options_header(content_type)
    boundary = options.get(b"boundary")
    if media_type != b"multipart/form-data" or not boundary:
        raise _wrong_parts()
    try:
        return MultipartParser(boundary, parts.callbacks())
    except FormParserError:  # a boundary longer than the parser allows
        raise _wrong_parts() from None


async def read_parts(
    request: Request, wanted: Mapping[bytes, int], *, others_skipped: bool = False
) -> dict[bytes, bytes]:
    """The bytes of each of the ``wanted`` parts (name to the most bytes it may have). 413 as soon
    as one is larger, or the whole request is larger than they may be together; 422 for a body that
    does not have each of them once, or has others that are not ``others_skipped``."""
    most = sum(wanted.values()) + MULTIPART_OVERHEAD_BYTES
    if _declared_length(request) > most:
        raise _too_large()
    parts = _Parts(wanted, others_skipped=others_skipped)
    parser = _multipart_parser(request.headers.get("content-type"), parts)
    received = 0
    async with aclosing(request.stream()) as chunks:
        async for chunk in chunks:
            received += len(chunk)
            if received > most:
                raise _too_large()
            try:
                parser.write(chunk)
            except FormParserError:
                raise _wrong_parts() from None
    return parts.contents()
