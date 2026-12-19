"""The stale-claim rule for upload rows, shared by the upload's re-claim and ``reset-stuck``.

An upload claims its invoice row by setting ``status = 'processing'`` and ``uploaded_at`` to
now (the attempt's token). A row still ``processing`` once ``stale_processing_seconds`` have
passed belongs to an attempt that died: the next upload of the same bytes may claim it again
(``app.api.upload``), and the ``reset-stuck`` job marks it failed (``app.jobs.reset_stuck``).
Both use this one predicate, so they never disagree about which rows are stale.
"""

from __future__ import annotations

from typing import Final, LiteralString

__all__ = ["STALE_CLAIM"]

# A SQL predicate on public.invoices. ``stale_before`` is now - stale_processing_seconds, taken
# from the caller's clock; a row claimed exactly at that instant is already stale.
STALE_CLAIM: Final[LiteralString] = "status = 'processing' and uploaded_at <= %(stale_before)s"
