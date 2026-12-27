"""The sealed database backups, in the vault's ``backups`` bucket (``app.storage.vault``).

The vault's rules let the backup's user add an object and nothing else, and show the jobs' user
only those old enough to go (``supabase/hosted/vault.sql``)."""

from __future__ import annotations

import re
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from typing import Final

import httpx

from app.config import SERVICE_HTTP_TIMEOUT, VaultSettings
from app.config.clock import utc_now
from app.storage.bucket import KEY_ALREADY_EXISTS, BucketClient, Credential, StorageError
from app.storage.vault import VaultSession

__all__ = ["BACKUPS_BUCKET", "BACKUP_KEY_ID", "BACKUP_NAME", "BackupBucket", "open_backups"]

BACKUPS_BUCKET: Final = "backups"
BACKUP_KEY_ID: Final = r"[A-Za-z0-9_-]{1,32}"
# ``<UTC time>-<key id>.dump.sealed``; the group is the key id.
BACKUP_NAME: Final = re.compile(rf"\d{{8}}T\d{{6}}Z-({BACKUP_KEY_ID})\.dump\.sealed")


class BackupBucket(BucketClient):
    """Adds, lists and removes backups, as far as the signed-in user may."""

    def __init__(self, base_url: str, credential: Credential, http: httpx.Client) -> None:
        super().__init__(
            base_url,
            credential,
            http,
            bucket=BACKUPS_BUCKET,
            name_pattern=BACKUP_NAME,
            name_error="a backup must have a backup's name",
        )

    def put_new(self, name: str, body: bytes) -> bool:
        """Stores ``body`` unless ``name`` exists: False then, and the object stays as it is."""
        try:
            self._put(name, body, "application/octet-stream", upsert=False)
        except StorageError as error:
            if error.code != KEY_ALREADY_EXISTS:
                raise
            return False
        return True

    def names(self) -> list[str]:
        """The backups the user may see: for the jobs' user, those past their time."""
        return [listed.name for listed in self._list_prefix("")]

    def remove(self, names: Sequence[str]) -> int:
        """Deletes these backups; answers how many were deleted."""
        self._check_names(names)
        return self._delete_in_batches(names)


@contextmanager
def open_backups(vault: VaultSettings) -> Generator[BackupBucket]:
    """The bucket as ``vault``'s user, on an HTTP client of its own, closed with the block."""
    with httpx.Client(timeout=SERVICE_HTTP_TIMEOUT) as http:
        yield BackupBucket(str(vault.url), VaultSession(vault, http, utc_now).headers, http)
