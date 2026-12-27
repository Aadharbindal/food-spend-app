"""``fsa-jobs purge-backups``: removes the database backups that are past the backup window.

The vault decides which those are: it shows this job's user no younger backup and lets it remove
none (``supabase/hosted/vault.sql``). So the job removes whatever it is shown. Without a vault (the
local stack) there are no backups and nothing to do.

Counts: ``removed``; ``would_remove`` on a dry run; ``failed`` for a backup that was shown and not
removed."""

from __future__ import annotations

from collections import Counter
from typing import Final

from app.jobs.runner import FAILED, REMOVED, WOULD_REMOVE, Job, JobContext
from app.storage import open_backups

__all__ = ["PURGE_BACKUPS"]


def purge_backups(context: JobContext, counts: Counter[str]) -> None:
    vault = context.settings.vault
    if vault is None:
        return
    with open_backups(vault) as backups:
        expired = backups.names()
        if context.dry_run:
            counts[WOULD_REMOVE] += len(expired)
            return
        removed = backups.remove(expired)
    counts[REMOVED] += removed
    if removed < len(expired):
        counts[FAILED] += len(expired) - removed


PURGE_BACKUPS: Final = Job("purge-backups", purge_backups, changes=frozenset({REMOVED}))
