"""The invoice row's parse fields: what one parse of the invoice says about it.

Ingest (``app.db.ingest``) writes them with the rest of the upload's outcome; the ``reparse``
job writes them again from a newer parser. Both go through ``PARSE_FIELD_ASSIGNMENTS`` and
``parse_field_params``, so the fields are written by one rule.
"""

from __future__ import annotations

from typing import LiteralString

from app.db.conflicts import review_confidence, review_status
from app.db.order_children import enum_value
from app.parsers.models import ParsedInvoice, ReviewReason

__all__ = ["PARSE_FIELD_ASSIGNMENTS", "parse_field_params"]

# The SET list of an ``update public.invoices``, filled by ``parse_field_params``.
PARSE_FIELD_ASSIGNMENTS: LiteralString = """
  status = %(status)s,
  platform = %(platform)s,
  doc_kind = %(doc_kind)s,
  brand = %(brand)s,
  external_order_id = %(external_order_id)s,
  parser_version = %(parser_version)s,
  layout_fingerprint = %(layout_fingerprint)s,
  confidence = %(confidence)s,
  review_reasons = %(review_reasons)s::public.review_reason[]"""


def parse_field_params(invoice: ParsedInvoice, reasons: list[ReviewReason]) -> dict[str, object]:
    """The parse fields of ``invoice`` with ``reasons`` as its review reasons (the parser's,
    plus any the merge with its order added): the status follows them, and a reason the merge
    added lowers the confidence accordingly."""
    return {
        "status": review_status(reasons),
        "platform": invoice.platform.value,
        "doc_kind": invoice.doc_kind.value,
        "brand": enum_value(invoice.brand),
        "external_order_id": invoice.external_order_id or None,
        "parser_version": invoice.parser_version,
        "layout_fingerprint": invoice.layout_fingerprint,
        "confidence": review_confidence(invoice, reasons),
        "review_reasons": [reason.value for reason in reasons],
    }
