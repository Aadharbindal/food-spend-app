"""The deletion ledger: the private ``deletion-ledger`` bucket, through the Supabase Storage HTTP
API (M2c-2 spec 6.13).

A database restore rewinds every table, so the record that an account was deleted lives outside
the database: one object per deleted account, named ``{user_id}``, whose JSON body holds the
deletion time only, ``{"deleted_at": "<ISO 8601 with offset>"}``. A user id is a random UUID and
the body holds no email or hash. The bucket (migration ``*_deletion_ledger_bucket.sql``) is
private, takes JSON only, at most 256 bytes an object, and gives clients no access at all.

``DELETE /v1/me`` and ``fsa-jobs finish-deletions`` write an entry once the account's tombstone
has committed (``app.db.deletion``); ``replay-deletions`` reads the ledger after a restore and
``purge-deletion-ledger`` removes entries past the backup window.

Like ``InvoiceStore`` it is a ``BucketClient``: errors carry only the operation, the status and
Storage's code, never a user id, the key or a body.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from http import HTTPStatus
from typing import Final

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, SecretStr, TypeAdapter

from app.config import SERVICE_HTTP_TIMEOUT, Settings
from app.storage.bucket import (
    BAD_BODY,
    PREFIX_PAGE_SIZE,
    UUID_NAME,
    BucketClient,
    StorageError,
    parsed_body,
)

__all__ = [
    "LEDGER_BUCKET",
    "DeletionLedger",
    "LedgerEntry",
    "open_deletion_ledger",
]

LEDGER_BUCKET: Final = "deletion-ledger"
_ENTRY_NAME = re.compile(UUID_NAME)


@dataclass(frozen=True)
class LedgerEntry:
    """One deleted account: its user id, and when its deletion began (the tombstone time)."""

    user_id: uuid.UUID
    deleted_at: datetime


# The body of an entry; anything else in it (or missing from it) is refused.
class _EntryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Aware, or the entry is refused: a time with no zone cannot be compared with the clock's.
    deleted_at: AwareDatetime


_ENTRY_BODY = TypeAdapter(_EntryBody)


class DeletionLedger(BucketClient):
    """Records, lists and removes deletion-ledger entries.

    ``http`` is shared and owned by the caller (the app lifespan, a job context, or a test);
    each request carries the service-role key in its own headers. ``page_size`` is the list
    page and the remove batch (tests pass a small one)."""

    def __init__(
        self,
        base_url: str,
        service_role_key: SecretStr,
        http: httpx.Client,
        *,
        page_size: int = PREFIX_PAGE_SIZE,
    ) -> None:
        super().__init__(
            base_url,
            service_role_key,
            http,
            bucket=LEDGER_BUCKET,
            name_pattern=_ENTRY_NAME,
            name_error="a ledger entry must be named for a user id",
            page_size=page_size,
        )

    def record(self, user_id: uuid.UUID, deleted_at: datetime) -> None:
        """Writes the entry of ``user_id`` (an upsert put): idempotent, so a retried deletion
        writes it again without an error. A Storage failure raises ``StorageError``."""
        if deleted_at.tzinfo is None:
            raise ValueError("a deletion time must be timezone-aware")
        body = json.dumps({"deleted_at": deleted_at.isoformat()}).encode()
        self._put(str(user_id), body, "application/json", upsert=True)

    def list_entries(self) -> list[LedgerEntry]:
        """Every entry of the ledger, page by page.

        Storage's listing carries no object bodies, so each entry's ``deleted_at`` costs one
        GET of its own: accepted, because the ledger only holds the accounts deleted within the
        backup window plus 30 days, and only the jobs list it.

        An entry not named for a user id, or whose body is not ``{"deleted_at": <aware ISO
        time>}``, fails the whole listing with ``StorageError`` code ``BadBody``: nothing this
        app writes has that shape, and skipping it could let a replay miss a deleted account."""
        entries: list[LedgerEntry] = []
        for listed in self._list_prefix(""):
            if not _ENTRY_NAME.fullmatch(listed.name):
                # The listing answered (200), but with a name this app never writes.
                raise StorageError("list", HTTPStatus.OK, BAD_BODY)
            response = self._send("get", "GET", listed.name)
            body = parsed_body(_ENTRY_BODY, response, "get")
            entries.append(LedgerEntry(uuid.UUID(listed.name), body.deleted_at))
        return entries

    def remove(self, user_ids: Sequence[uuid.UUID]) -> int:
        """Removes the entries of these users, ``page_size`` per call, and answers how many
        Storage removed (an entry already gone is neither counted nor an error)."""
        return self._delete_in_batches([str(user_id) for user_id in user_ids])


@contextmanager
def open_deletion_ledger(settings: Settings) -> Generator[DeletionLedger]:
    """A ``DeletionLedger`` for ``settings`` on an HTTP client of its own, closed with the block.
    The app lifespan opens one per app, like the invoice store."""
    with httpx.Client(timeout=SERVICE_HTTP_TIMEOUT) as http:
        yield DeletionLedger(str(settings.supabase_url), settings.supabase_service_role_key, http)
