"""The deletion ledger: which accounts were deleted, kept where a database restore cannot rewind
it (M2c-2 spec 6.13).

``DeletionLedger`` holds the rules and ``LedgerObjects`` is where the entries are stored. A hosted
deployment keeps them in Google Cloud Storage (``google.GoogleBucket``), outside the Supabase
project. The local stack keeps them in its own ``deletion-ledger`` bucket
(``SupabaseLedgerObjects``), whose metadata a restore of the same database would rewind.

One object per deleted account, named ``{user_id}``, whose JSON body holds the deletion time
only, ``{"deleted_at": "<ISO 8601 with offset>"}``. A user id is a random UUID and the body holds
no email or hash. The local bucket (migration ``*_deletion_ledger_bucket.sql``) is private, takes
JSON only, at most 256 bytes an object, and gives clients no access at all.

``DELETE /v1/me`` and ``fsa-jobs finish-deletions`` write an entry once the account's tombstone
has committed (``app.db.deletion``); ``replay-deletions`` reads the ledger after a restore and
``purge-deletion-ledger`` removes entries past the backup window (``app.jobs.deletions``).

An entry is written put-if-absent: the first deletion time stays, so writing it again (a retry,
or a replay's new tombstone) never extends its retention. Readers list the names (``names``),
then read each entry on its own (``entry``): an entry removed in between reads as None, and an
object of another shape fails only its own read, so a job counts it ``failed`` and goes on.

Errors (``StorageError``) carry only the operation, the status and Storage's code, never a user
id, a key or a body.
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
from typing import Final, Protocol

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, SecretStr, TypeAdapter

from app.config import SERVICE_HTTP_TIMEOUT, Settings
from app.config.clock import utc_now
from app.storage.bucket import (
    KEY_ALREADY_EXISTS,
    PREFIX_PAGE_SIZE,
    UUID_NAME,
    BucketClient,
    StorageError,
    parsed_json,
)
from app.storage.google import GoogleBucket, MetadataToken

__all__ = [
    "LEDGER_BUCKET",
    "DeletionLedger",
    "LedgerEntry",
    "LedgerObjects",
    "SupabaseLedgerObjects",
    "entry_user_id",
    "open_deletion_ledger",
]

LEDGER_BUCKET: Final = "deletion-ledger"
_ENTRY_NAME = re.compile(UUID_NAME)
_ENTRY_NAME_ERROR: Final = "a ledger entry must be named for a user id"


def entry_user_id(name: str) -> uuid.UUID:
    """The user id an entry is named for. Only ``str(uuid)`` names are entries (the ledger
    writes no other); any other name raises ``ValueError``, which does not repeat it."""
    if not _ENTRY_NAME.fullmatch(name):
        raise ValueError(_ENTRY_NAME_ERROR)
    return uuid.UUID(name)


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


class LedgerObjects(Protocol):
    """Where the entries are stored: the objects of one private bucket."""

    def put_new(self, name: str, body: bytes, content_type: str) -> bool:
        """Stores ``body`` unless ``name`` exists: False then, and the object stays as it is."""
        ...

    def names(self) -> list[str]: ...

    def read(self, name: str) -> bytes | None:
        """The object's bytes; None when there is no such object."""
        ...

    def remove(self, names: Sequence[str]) -> int:
        """Deletes these objects; answers how many were there."""
        ...


class SupabaseLedgerObjects(BucketClient):
    """The entries in the Supabase project's own ``deletion-ledger`` bucket. ``page_size`` is the
    list page and the remove batch (tests pass a small one)."""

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
            name_error=_ENTRY_NAME_ERROR,
            page_size=page_size,
        )

    def put_new(self, name: str, body: bytes, content_type: str) -> bool:
        try:
            self._put(name, body, content_type, upsert=False)
        except StorageError as error:
            if error.code != KEY_ALREADY_EXISTS:
                raise
            return False
        return True

    def names(self) -> list[str]:
        return [listed.name for listed in self._list_prefix("")]

    def read(self, name: str) -> bytes | None:
        response = self._send("get", "GET", name, missing_ok=True)
        return response.content if response.is_success else None

    def remove(self, names: Sequence[str]) -> int:
        return self._delete_in_batches(names)


class DeletionLedger:
    """Records, lists and removes deletion-ledger entries."""

    def __init__(self, objects: LedgerObjects) -> None:
        self._objects = objects

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._objects!r})"

    def record(self, user_id: uuid.UUID, deleted_at: datetime) -> None:
        """Writes the entry of ``user_id`` unless it has one: idempotent, and the first deletion
        time stays. A storage failure raises ``StorageError``."""
        if deleted_at.tzinfo is None:
            raise ValueError("a deletion time must be timezone-aware")
        body = json.dumps({"deleted_at": deleted_at.isoformat()}).encode()
        self._objects.put_new(str(user_id), body, "application/json")

    def names(self) -> list[str]:
        """The name of every object in the ledger, unchecked: a reader checks each one as it
        reads it (``entry``, ``entry_user_id``), so one object of another shape fails only its
        own item."""
        return self._objects.names()

    def entry(self, name: str) -> LedgerEntry | None:
        """The entry named ``name`` (a listed name), or None when there is none (never written,
        or removed since it was listed).

        A name that is not a user id raises ``ValueError`` before any request; a body that is
        not ``{"deleted_at": <aware ISO time>}`` raises ``StorageError`` code ``BadBody``:
        nothing this app writes has either shape, and no time is guessed for it."""
        user_id = entry_user_id(name)
        body = self._objects.read(name)
        if body is None:
            return None
        entry = parsed_json(_ENTRY_BODY, body, "get", HTTPStatus.OK)
        return LedgerEntry(user_id, entry.deleted_at)

    def remove(self, user_ids: Sequence[uuid.UUID]) -> int:
        """Removes the entries of these users, and answers how many were there (an entry already
        gone is neither counted nor an error)."""
        return self._objects.remove([str(user_id) for user_id in user_ids])


@contextmanager
def open_deletion_ledger(settings: Settings) -> Generator[DeletionLedger]:
    """The ledger where ``settings`` keep it, on an HTTP client of its own, closed with the block.
    The app lifespan opens one per app, like the invoice store."""
    with httpx.Client(timeout=SERVICE_HTTP_TIMEOUT) as http:
        yield DeletionLedger(_ledger_objects(settings, http))


def _ledger_objects(settings: Settings, http: httpx.Client) -> LedgerObjects:
    if settings.deletion_ledger_gcs_bucket:
        # Token lifetimes follow real time, whatever clock the app's rules run on.
        token = MetadataToken(http, utc_now)
        return GoogleBucket(settings.deletion_ledger_gcs_bucket, http, token)
    return SupabaseLedgerObjects(
        str(settings.supabase_url), settings.supabase_service_role_key, http
    )
