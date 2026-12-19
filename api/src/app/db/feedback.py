"""``parse_feedback`` writes: "Something's wrong" reports and their PDF pins (M2c-1 spec 7.5).

A report may pin the invoice's PDF, keeping it past its 30-day retention so the report can be
checked against it. A pin needs a PDF that is still held; it lasts at most
``public.feedback_pin_cap()`` (60 days) from the earliest open pin on the invoice, so pinning
again never extends it. Whether a PDF is held is decided by ``public.pdf_held_until`` only
(migration ``20261214130000_feedback_pin_time.sql``).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import LiteralString

from app.db.errors import NotFound
from app.db.pool import Conn, read_committed_transaction
from app.db.profiles import lock_live_profile

__all__ = ["FeedbackRecord", "PdfNotAvailable", "record_feedback"]

# The invoice statuses whose PDF may be pinned: a parse result the user can report on.
_PINNABLE_STATUSES = frozenset({"parsed", "needs_review"})


class PdfNotAvailable(Exception):
    """A pin was asked for, but the invoice's PDF is not held (or it never parsed)."""


@dataclass(frozen=True)
class FeedbackRecord:
    feedback_id: uuid.UUID
    # When the pin started (the earliest open pin's time); None when the report pins nothing.
    pinned_at: datetime | None


# FOR NO KEY UPDATE: a deletion or purge of this invoice waits for the report, and the held
# date read here stays true until it commits.
_LOCK_INVOICE: LiteralString = """
select status::text, public.pdf_held_until(id, user_id, %(now)s)
from public.invoices
where id = %(invoice_id)s and user_id = %(user_id)s
for no key update
"""
# A pin joins the invoice's active pin, if any, so the 60-day cap counts from the first one.
_INSERT: LiteralString = """
insert into public.parse_feedback (user_id, invoice_id, field_path, note, pinned_at)
values (
  %(user_id)s, %(invoice_id)s, %(field_path)s, %(note)s,
  case when %(pin_pdf)s then coalesce(
    public.active_pin_started_at(%(invoice_id)s, %(user_id)s, %(now)s), %(now)s
  ) end
)
returning id, pinned_at
"""


def record_feedback(
    conn: Conn,
    *,
    user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    field_path: str | None,
    note: str | None,
    pin_pdf: bool,
    now: datetime,
) -> FeedbackRecord:
    """Records one report on the user's invoice, in its own READ COMMITTED transaction on
    ``conn`` (idle, autocommit), after the profile lock that orders it against uploads and the
    account deletion. Writes nothing when it raises:

    - ``Tombstoned``: the account is being deleted;
    - ``NotFound``: the user has no such invoice;
    - ``PdfNotAvailable``: ``pin_pdf`` on an invoice that is not parsed or whose PDF is not held
      at ``now``.
    """
    params = {
        "user_id": user_id,
        "invoice_id": invoice_id,
        "field_path": field_path,
        "note": note,
        "pin_pdf": pin_pdf,
        "now": now,
    }
    with read_committed_transaction(conn):
        lock_live_profile(conn, user_id)
        invoice = conn.execute(_LOCK_INVOICE, params).fetchone()
        if invoice is None:
            raise NotFound
        status, held_until = invoice
        if pin_pdf and (status not in _PINNABLE_STATUSES or held_until is None):
            raise PdfNotAvailable
        [(feedback_id, pinned_at)] = conn.execute(_INSERT, params).fetchall()
    return FeedbackRecord(feedback_id=feedback_id, pinned_at=pinned_at)
