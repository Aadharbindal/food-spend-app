"""Synthetic invoice PDFs for tests. No real invoice data ever goes here."""

import io
from pathlib import Path

import reportlab
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

# Bitstream Vera ships inside reportlab, so fixtures render the same on every machine.
# It has no rupee glyph; tests that need one must use "Rs." instead.
_FONT_NAME = "Vera"
_FONT_SIZE = 10
_LINE_HEIGHT = 16
_MARGIN = 50

pdfmetrics.registerFont(
    TTFont(_FONT_NAME, str(Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"))
)


def build_simple_pdf(lines: list[str], producer: str = "synthetic-generator") -> bytes:
    """One A4 page with each string drawn on its own row, top to bottom."""
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4)
    canvas.setProducer(producer)
    canvas.setFont(_FONT_NAME, _FONT_SIZE)
    _, page_height = A4
    for row, text in enumerate(lines):
        canvas.drawString(_MARGIN, page_height - _MARGIN - row * _LINE_HEIGHT, text)
    canvas.save()
    return buffer.getvalue()
