"""The owner tools (spec 6.10 to 6.12): commands the owner runs by hand, never on a schedule.

- ``resolve-feedback <feedback_id>``: resolves a feedback report, which releases its PDF pin
  (the next ``purge-pdfs`` applies the normal rule). Counts ``resolved``, ``already_resolved``
  (nothing changes) or ``not_found``.
- ``clear-merchant-name <merchant_id>``: clears a merchant name colluding accounts published
  (ruling R21) and its name reports, so two users must report a name again. Counts ``cleared``
  or ``not_found`` (no such merchant, or no name published).
- ``inactivity-report [--ids]``: counts the live accounts last active more than 3 years ago
  (``inactive``) and, with ``--ids``, lists their user ids in the summary's ``"ids"`` (F18).
  It changes nothing: the warning email and the deletion come with SMTP (M4).

The two tools that change data are audited by their own event, written in the same transaction
as the change: ``feedback_resolved`` (``details = {"feedback_id"}``) and
``merchant_name_cleared`` (``details = {"merchant_id", "old_name"}``). They write no ``job_run``
(F3), so none of their counts is declared a change. ``not_found`` is a failure (exit 1): the
owner named something that is not there. A dry run does the work and its event in a
transaction it then rolls back, and counts ``would_resolve`` / ``would_clear``.

The old merchant name is a restaurant's name, not personal data, but it is written only to the
event's details: never to the log or the summary line.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Callable
from typing import Final

import psycopg

from app.db.feedback import resolve_feedback
from app.db.merchants import clear_published_name
from app.db.pool import Conn, read_committed_transaction
from app.db.profiles import inactive_profile_ids
from app.db.security_events import record_security_event
from app.jobs.runner import FAILED, Job, JobContext, for_each_item

__all__ = [
    "CLEAR_MERCHANT_NAME",
    "FEEDBACK_RESOLVED_EVENT",
    "INACTIVITY_REPORT",
    "MERCHANT_NAME_CLEARED_EVENT",
    "RESOLVE_FEEDBACK",
    "clear_merchant_name_job",
    "inactivity_report_job",
    "resolve_feedback_job",
]

RESOLVE_FEEDBACK: Final = "resolve-feedback"
CLEAR_MERCHANT_NAME: Final = "clear-merchant-name"
INACTIVITY_REPORT: Final = "inactivity-report"

FEEDBACK_RESOLVED_EVENT: Final = "feedback_resolved"
MERCHANT_NAME_CLEARED_EVENT: Final = "merchant_name_cleared"

_RESOLVED: Final = "resolved"
_CLEARED: Final = "cleared"
_NOT_FOUND: Final = "not_found"
_INACTIVE: Final = "inactive"
# What a dry run counts instead of the change it rolled back.
_WOULD: Final = {_RESOLVED: "would_resolve", _CLEARED: "would_clear"}

# `act(conn, context)`: the tool's change and its event on `conn`, inside one transaction; the
# outcome to count.
type _Act = Callable[[Conn, JobContext], str]


def resolve_feedback_job(feedback_id: uuid.UUID) -> Job:
    """``resolve-feedback <feedback_id>``."""

    def act(conn: Conn, context: JobContext) -> str:
        outcome = resolve_feedback(conn, feedback_id, context.clock())
        if outcome == _RESOLVED:
            details = {"feedback_id": str(feedback_id)}
            record_security_event(conn, FEEDBACK_RESOLVED_EVENT, context.run_id, details=details)
        return outcome

    return _owner_tool(RESOLVE_FEEDBACK, act)


def clear_merchant_name_job(merchant_id: uuid.UUID) -> Job:
    """``clear-merchant-name <merchant_id>``."""

    def act(conn: Conn, context: JobContext) -> str:
        old_name = clear_published_name(conn, merchant_id)
        if old_name is None:
            return _NOT_FOUND
        details = {"merchant_id": str(merchant_id), "old_name": old_name}
        record_security_event(conn, MERCHANT_NAME_CLEARED_EVENT, context.run_id, details=details)
        return _CLEARED

    return _owner_tool(CLEAR_MERCHANT_NAME, act)


def inactivity_report_job(*, list_ids: bool) -> Job:
    """``inactivity-report [--ids]``: read only."""

    def work(context: JobContext, counts: Counter[str]) -> None:
        with context.pool.connection() as conn:
            ids = inactive_profile_ids(conn, context.clock())
        counts[_INACTIVE] = len(ids)
        if list_ids:
            context.listed_ids = ids

    return Job(INACTIVITY_REPORT, work, changes=frozenset())


def _owner_tool(command: str, act: _Act) -> Job:
    """A job that applies ``act`` once, in one READ COMMITTED transaction (rolled back on a dry
    run), and counts its outcome. It declares no change (its event is its audit) and counts
    ``not_found`` as a failure."""

    def apply(context: JobContext) -> str:
        with context.pool.connection() as conn, read_committed_transaction(conn):
            outcome = act(conn, context)
            if context.dry_run:
                raise psycopg.Rollback  # ends this transaction, rolled back, without an error
        return _WOULD.get(outcome, outcome) if context.dry_run else outcome

    def work(context: JobContext, counts: Counter[str]) -> None:
        for_each_item([None], lambda _: apply(context), counts)

    return Job(command, work, changes=frozenset(), failures=frozenset({FAILED, _NOT_FOUND}))
