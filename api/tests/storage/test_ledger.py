"""`DeletionLedger` against the real local Storage API (no mocks), plus its no-network parts.

Entries are named for random user ids that belong to no account; every test removes what it
recorded. Other tests' entries may be in the bucket meanwhile, so each test looks only at its
own ids.
"""

from __future__ import annotations

import json
import secrets
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest
from pydantic import SecretStr
from tests.db_harness import Stack, admin_rows
from tests.upload_support import delete_blob, put_blob

from app.storage import LEDGER_BUCKET, DeletionLedger, LedgerEntry, StorageError

FAKE_KEY = f"sb_secret_{secrets.token_urlsafe(24)}"
UNREACHABLE_URL = "http://127.0.0.1:1"  # nothing listens on port 1
DELETED_AT = datetime(2026, 12, 20, 9, 30, 15, 123456, tzinfo=UTC)
IST = timezone(timedelta(hours=5, minutes=30))


@pytest.fixture
def user_ids(ledger: DeletionLedger) -> Iterator[list[uuid.UUID]]:
    """Ids for the test to record; their entries are removed after the test."""
    ids: list[uuid.UUID] = []
    try:
        yield ids
    finally:
        if ids:
            ledger.remove(ids)


def entries_of(ledger: DeletionLedger, ids: list[uuid.UUID]) -> dict[uuid.UUID, datetime]:
    """The listed entries of these ids only, as user id -> deletion time."""
    wanted = set(ids)
    return {e.user_id: e.deleted_at for e in ledger.list_entries() if e.user_id in wanted}


def stored_body(stack: Stack, user_id: uuid.UUID) -> tuple[int, str]:
    """The size and content type Storage recorded for the entry of `user_id`."""
    [(size, mimetype)] = admin_rows(
        stack,
        "select (metadata->>'size')::int, metadata->>'mimetype' from storage.objects"
        " where bucket_id = %s and name = %s",
        (LEDGER_BUCKET, str(user_id)),
    )
    return size, mimetype


# --- against the local stack ---------------------------------------------------------------


@pytest.mark.db
def test_ledger_record_is_idempotent(
    ledger: DeletionLedger, stack: Stack, user_ids: list[uuid.UUID]
) -> None:
    """Recording the same deletion again (a retried `DELETE /v1/me`, or `finish-deletions`) is
    an upsert: no error, still one entry, the same time."""
    user_id = uuid.uuid4()
    user_ids.append(user_id)

    ledger.record(user_id, DELETED_AT)
    ledger.record(user_id, DELETED_AT.astimezone(IST))  # the same instant, in another zone

    assert entries_of(ledger, user_ids) == {user_id: DELETED_AT}
    size, mimetype = stored_body(stack, user_id)
    assert mimetype == "application/json"
    assert size <= 256  # the bucket's file_size_limit


@pytest.mark.db
def test_ledger_body_holds_the_deletion_time_only(
    ledger: DeletionLedger, stack: Stack, user_ids: list[uuid.UUID]
) -> None:
    user_id = uuid.uuid4()
    user_ids.append(user_id)

    ledger.record(user_id, DELETED_AT)

    response = httpx.get(
        f"{stack.api_url}/storage/v1/object/{LEDGER_BUCKET}/{user_id}",
        headers={
            "apikey": stack.service_role_key,
            "Authorization": f"Bearer {stack.service_role_key}",
        },
        timeout=30,
    )
    response.raise_for_status()
    body = json.loads(response.content)
    assert list(body) == ["deleted_at"]
    assert datetime.fromisoformat(body["deleted_at"]) == DELETED_AT


@pytest.mark.db
def test_ledger_lists_every_page(stack: Stack, user_ids: list[uuid.UUID]) -> None:
    """More entries than one page holds (a page of 2 here): every page is listed, and the
    remove goes in batches of the page size."""
    ids = [uuid.uuid4() for _ in range(5)]
    user_ids.extend(ids)
    with httpx.Client(timeout=30) as http:
        small_pages = DeletionLedger(
            stack.api_url, SecretStr(stack.service_role_key), http, page_size=2
        )
        for offset, user_id in enumerate(ids):
            small_pages.record(user_id, DELETED_AT + timedelta(seconds=offset))

        assert entries_of(small_pages, ids) == {
            user_id: DELETED_AT + timedelta(seconds=offset) for offset, user_id in enumerate(ids)
        }
        assert small_pages.remove(ids) == 5

        assert entries_of(small_pages, ids) == {}


@pytest.mark.db
def test_ledger_remove_is_idempotent(ledger: DeletionLedger, user_ids: list[uuid.UUID]) -> None:
    kept, removed = uuid.uuid4(), uuid.uuid4()
    user_ids.extend([kept, removed])
    ledger.record(kept, DELETED_AT)
    ledger.record(removed, DELETED_AT)

    assert ledger.remove([removed]) == 1

    assert entries_of(ledger, user_ids) == {kept: DELETED_AT}
    assert ledger.remove([removed]) == 0  # already gone: not an error, not counted
    assert ledger.remove([]) == 0


@pytest.mark.db
@pytest.mark.parametrize(
    ("name", "body"),
    [
        ("not-a-user-id", b'{"deleted_at": "2026-12-20T09:30:15+00:00"}'),
        (None, b'{"deleted_at": "yesterday"}'),
        (None, b'{"deleted_at": "2026-12-20T09:30:15"}'),  # no zone
        (None, b"{}"),
        (None, b'{"deleted_at": "2026-12-20T09:30:15+00:00", "email": "x"}'),
        (None, b"not json"),
    ],
    ids=["name not a uuid", "time not a time", "naive time", "no time", "extra field", "not json"],
)
def test_an_entry_of_another_shape_fails_the_listing(
    ledger: DeletionLedger, stack: Stack, name: str | None, body: bytes
) -> None:
    """Nothing this app writes has that shape: the listing fails (`BadBody`) rather than skip an
    entry, so a replay never silently misses a deleted account."""
    object_name = name or str(uuid.uuid4())
    put_blob(stack, object_name, body, bucket=LEDGER_BUCKET, content_type="application/json")
    try:
        with pytest.raises(StorageError) as caught:
            ledger.list_entries()
    finally:
        delete_blob(stack, object_name, bucket=LEDGER_BUCKET)
    assert caught.value.code == "BadBody"
    assert object_name not in str(caught.value)


@pytest.mark.db
def test_a_refused_record_raises_naming_nothing_secret(stack: Stack) -> None:
    user_id = uuid.uuid4()
    with httpx.Client(timeout=30) as http:
        wrong_key = DeletionLedger(stack.api_url, SecretStr(FAKE_KEY), http)
        with pytest.raises(StorageError) as caught:
            wrong_key.record(user_id, DELETED_AT)
    assert str(caught.value).startswith("storage put failed with HTTP")
    for secret in (FAKE_KEY, str(user_id)):
        assert secret not in str(caught.value)


# --- no network ----------------------------------------------------------------------------


def test_record_refuses_a_time_without_a_zone() -> None:
    with httpx.Client(timeout=2) as http:
        ledger = DeletionLedger(UNREACHABLE_URL, SecretStr(FAKE_KEY), http)
        with pytest.raises(ValueError, match="timezone-aware"):
            ledger.record(uuid.uuid4(), DELETED_AT.replace(tzinfo=None))


def test_a_transport_failure_names_nothing_secret() -> None:
    user_id = uuid.uuid4()
    with httpx.Client(timeout=2) as http:
        ledger = DeletionLedger(UNREACHABLE_URL, SecretStr(FAKE_KEY), http)
        assert FAKE_KEY not in repr(ledger)
        assert repr(ledger) == "DeletionLedger(bucket='deletion-ledger')"
        with pytest.raises(StorageError) as caught:
            ledger.record(user_id, DELETED_AT)
    assert str(caught.value) == "storage put failed: no response"
    assert caught.value.__cause__ is None


def test_ledger_entry_is_a_user_id_and_a_time() -> None:
    entry = LedgerEntry(uuid.uuid4(), DELETED_AT)
    assert (entry.user_id.version, entry.deleted_at) == (4, DELETED_AT)
