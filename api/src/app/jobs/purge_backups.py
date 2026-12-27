"""``fsa-jobs purge-backups``: removes the database backups that are past the backup window.

The vault decides which those are: it shows this job's user no younger backup and lets it remove
none (``supabase/hosted/vault.sql``). So the job removes whatever it is shown. Without a vault (the
local stack) there are no backups and nothing to do.

Counts: ``removed``; ``would_remove`` on a dry run; ``failed`` for a backup that was shown and not
removed, and for an object that has no backup's name: it is kept, since something else wrote it."""

from __future__ import annotations

from collections import Counter
from typing import Final

from app.jobs.runner import FAILED, REMOVED, WOULD_REMOVE, Job, JobContext
from app.storage import open_backups
from app.storage.backups import BACKUP_NAME

__all__ = ["PURGE_BACKUPS"]


def purge_backups(context: JobContext, counts: Counter[str]) -> None:
    vault = context.settings.vault
    if vault is None:
        return
    with open_backups(vault) as backups:
        shown = backups.names()
        expired = [name for name in shown if BACKUP_NAME.fullmatch(name)]
        if context.dry_run:
            counts[WOULD_REMOVE] += len(expired)
            removed = len(expired)
        else:
            removed = backups.remove(expired)
            counts[REMOVED] += removed
    if removed < len(shown):
        counts[FAILED] += len(shown) - removed


PURGE_BACKUPS: Final = Job("purge-backups", purge_backups, changes=frozenset({REMOVED}))
