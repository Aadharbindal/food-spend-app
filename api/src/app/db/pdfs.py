"""Reads of the user's kept invoice PDFs (M2c-1 spec 7.6).

Whether a PDF is held is decided by ``public.pdf_held_until`` only (migration
``20261214130000_feedback_pin_time.sql``): a PDF path, not deleted, and inside its retention or
an active feedback pin. Only ``fsa_api`` may execute that function (pre-flight F2), so these
reads run as ``fsa_api`` with an explicit ``user_id`` predicate instead of under ``as_user``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import LiteralString

from app.db.pool import Conn

__all__ = ["held_pdf_path"]

_HELD_PDF_PATH: LiteralString = """
select storage_path
from public.invoices
where id = %(invoice_id)s and user_id = %(user_id)s and file_kind = 'pdf'
  and public.pdf_held_until(id, user_id, %(now)s) is not null
"""


def held_pdf_path(
    conn: Conn, user_id: uuid.UUID, invoice_id: uuid.UUID, now: datetime
) -> str | None:
    """The object path of the user's invoice PDF if it is held at ``now``; None for every other
    case alike (no such invoice, another user's, failed, expired, deleted, or
    of an order email), so a caller can
    never tell them apart."""
    params = {"invoice_id": invoice_id, "user_id": user_id, "now": now}
    row = conn.execute(_HELD_PDF_PATH, params).fetchone()
    return None if row is None else row[0]
