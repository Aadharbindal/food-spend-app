"""``fsa-jobs reset-stuck``: fail upload rows left ``processing`` by a crashed or abandoned
attempt (spec 6.6).

One ``UPDATE`` sets ``status = 'failed'`` and ``error_code = 'pdf_unprocessable'`` on every row
that ``STALE_CLAIM`` calls stale (``processing`` and claimed at least ``stale_processing_seconds``
ago), the predicate the upload's re-claim uses. It is one statement, never a select followed by
an update, so an upload cannot reclaim a row between the two. A late attempt then finds its row
no longer its claim (``ClaimLost``), and a retry of the same file may parse it again, as after
any retryable failure. A blob the dead attempt stored is left to ``sweep-orphans``.

Counts: ``reset`` (rows failed), or ``would_reset`` on a dry run.
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from typing import Final, LiteralString

from app.db.claims import STALE_CLAIM
from app.jobs.runner import Job, JobContext
from app.parsers.pipeline import ErrorCode

__all__ = ["RESET", "RESET_STUCK", "WOULD_RESET", "reset_stuck"]

RESET: Final = "reset"
WOULD_RESET: Final = "would_reset"

# S608: STALE_CLAIM is a fixed SQL fragment (a LiteralString constant); every value is a
# bound parameter.
_RESET: LiteralString = (
    "update public.invoices set status = 'failed', error_code = %(error_code)s where "  # noqa: S608
    + STALE_CLAIM
)
_COUNT_STALE: LiteralString = "select count(*) from public.invoices where " + STALE_CLAIM  # noqa: S608


def reset_stuck(context: JobContext, counts: Counter[str]) -> None:
    """Fails every stale ``processing`` row (counts ``reset``); on a dry run only counts them
    (``would_reset``)."""
    stale_before = context.clock() - timedelta(seconds=context.settings.stale_processing_seconds)
    params = {"stale_before": stale_before, "error_code": ErrorCode.PDF_UNPROCESSABLE.value}
    with context.pool.connection() as conn:
        if context.dry_run:
            [(stale,)] = conn.execute(_COUNT_STALE, params).fetchall()
            counts[WOULD_RESET] += stale
        else:
            counts[RESET] += conn.execute(_RESET, params).rowcount


RESET_STUCK: Final = Job("reset-stuck", reset_stuck, changes=frozenset({RESET}))
