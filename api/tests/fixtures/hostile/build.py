"""Hostile and malformed PDFs for sandbox tests, generated at test time.

Nothing binary is committed: every fixture is built in memory when a test asks for it.
"""

import io
import zlib

from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas
from tests.fixtures.synth.generate import build_simple_pdf

# The bomb expands to about 1 GiB of zeros: twice the 512 MB child memory cap.
_BOMB_DECOMPRESSED_BYTES = 1024 * 1024 * 1024
_BOMB_CHUNK_BYTES = 4 * 1024 * 1024

_IMAGE_SIDE_PX = 8


def flate_bomb() -> bytes:
    """A one-page PDF whose content stream is ~1 MB compressed and ~1 GiB decompressed.

    The stream is compressed chunk by chunk, so building it never holds 1 GiB in memory.
    """
    return _raw_pdf_with_page(content=_compressed_zeros(), content_filter=b"/FlateDecode")


def encrypted_pdf() -> bytes:
    """A text PDF that cannot be opened without its user password."""
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(build_simple_pdf(["Order ID: 1"]))))
    # Throwaway fixture passwords; RC4 needs no optional crypto dependency in pypdf.
    writer.encrypt(
        user_password="fixture-user",  # noqa: S106
        owner_password="fixture-owner",  # noqa: S106
        algorithm="RC4-128",
    )
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def image_only_pdf() -> bytes:
    """One page that paints a small grey image and contains no text at all (like a scan)."""
    image = (
        b"<< /Type /XObject /Subtype /Image /Width %d /Height %d"
        b" /ColorSpace /DeviceGray /BitsPerComponent 8 /Length %d >>\nstream\n%s\nendstream"
    ) % (_IMAGE_SIDE_PX, _IMAGE_SIDE_PX, _IMAGE_SIDE_PX**2, b"\x80" * _IMAGE_SIDE_PX**2)
    return _raw_pdf_with_page(
        content=b"q 200 0 0 200 100 500 cm /Im0 Do Q",
        resources=b"<< /XObject << /Im0 5 0 R >> >>",
        extra_objects=[image],
    )


def pages(n: int) -> bytes:
    """A text PDF with ``n`` pages."""
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4)
    for number in range(1, n + 1):
        canvas.drawString(50, 800, f"Page {number}")
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def not_a_pdf() -> bytes:
    """A ZIP header: the kind of file a user might share by mistake."""
    return b"PK\x03\x04" + b"\x00" * 64


def oversized(bytes_: int) -> bytes:
    """Exactly ``bytes_`` long and starting with valid PDF magic, so only size can reject it."""
    header = b"%PDF-1.7\n"
    return header + b"\x00" * (bytes_ - len(header))


def _compressed_zeros() -> bytes:
    """A zlib stream of ``_BOMB_DECOMPRESSED_BYTES`` zeros, built in well under a second.

    Compressing 1 GiB directly takes ~20 s. Instead one chunk is deflated once; a full
    flush makes that block byte-aligned and independent of earlier data, so it can simply
    be repeated. The stream is closed by an empty final block and the Adler-32 checksum.
    """
    zeros = bytes(_BOMB_CHUNK_BYTES)
    deflater = zlib.compressobj(level=9, wbits=-zlib.MAX_WBITS)  # raw deflate, no header
    block = deflater.compress(zeros) + deflater.flush(zlib.Z_FULL_FLUSH)
    repeats = _BOMB_DECOMPRESSED_BYTES // _BOMB_CHUNK_BYTES
    checksum = 1  # Adler-32 of empty input
    for _ in range(repeats):
        checksum = zlib.adler32(zeros, checksum)
    zlib_header = b"\x78\xda"
    final_empty_block = b"\x03\x00"
    return zlib_header + block * repeats + final_empty_block + checksum.to_bytes(4, "big")


def _raw_pdf_with_page(
    content: bytes,
    content_filter: bytes = b"",
    resources: bytes = b"<< >>",
    extra_objects: list[bytes] | None = None,
) -> bytes:
    """A minimal one-page PDF written by hand, with a correct cross-reference table.

    Objects 1-4 are catalog, page tree, page and content stream; ``extra_objects`` follow.
    """
    filter_entry = b" /Filter " + content_filter if content_filter else b""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources "
        + resources
        + b" /Contents 4 0 R >>",
        b"<< /Length %d%s >>\nstream\n%s\nendstream" % (len(content), filter_entry, content),
        *(extra_objects or []),
    ]
    return _assemble(objects)


def _assemble(objects: list[bytes]) -> bytes:
    out = bytearray(b"%PDF-1.7\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref_offset = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref_offset,
    )
    return bytes(out)
