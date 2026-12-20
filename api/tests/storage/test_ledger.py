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

from app.storage import (
    LEDGER_BUCKET,
    DeletionLedger,
    LedgerEntry,
    StorageError,
    entry_user_id,
)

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
    """The entries of these ids only, read one by one (never the whole shared bucket, where
    another test's object could be of any shape), as user id -> deletion time."""
    entries = (ledger.entry(str(user_id)) for user_id in ids)
    return {entry.user_id: entry.deleted_at for entry in entries if entry is not None}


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
    """Recording a deletion again (a retried `DELETE /v1/me`, `finish-deletions`, or a replay's
    new tombstone) is a put-if-absent: no error, still one entry, and the first time stays, so a
    replay never extends the entry's retention."""
    user_id = uuid.uuid4()
    user_ids.append(user_id)

    ledger.record(user_id, DELETED_AT)
    ledger.record(user_id, DELETED_AT.astimezone(IST))  # the same instant, in another zone
    ledger.record(user_id, DELETED_AT + timedelta(days=1))  # a later deletion of the same id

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
    remove goes in batches of the page size. Other tests' entries may be listed too, so only
    these ids are looked for."""
    ids = [uuid.uuid4() for _ in range(5)]
    user_ids.extend(ids)
    with httpx.Client(timeout=30) as http:
        small_pages = DeletionLedger(
            stack.api_url, SecretStr(stack.service_role_key), http, page_size=2
        )
        for offset, user_id in enumerate(ids):
            small_pages.record(user_id, DELETED_AT + timedelta(seconds=offset))

        assert {str(user_id) for user_id in ids} <= set(small_pages.names())
        assert entries_of(small_pages, ids) == {
            user_id: DELETED_AT + timedelta(seconds=offset) for offset, user_id in enumerate(ids)
        }
        assert small_pages.remove(ids) == 5

        assert entries_of(small_pages, ids) == {}
        assert not {str(user_id) for user_id in ids} & set(small_pages.names())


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
def test_an_entry_never_recorded_or_removed_after_the_listing_reads_as_none(
    ledger: DeletionLedger, user_ids: list[uuid.UUID]
) -> None:
    """Task 7 review Minor 1: an entry removed between the listing and its read (a purge running
    meanwhile) reads as None, so a reader skips it rather than fail."""
    user_id = uuid.uuid4()
    user_ids.append(user_id)
    ledger.record(user_id, DELETED_AT)
    assert str(user_id) in ledger.names()

    ledger.remove([user_id])

    assert ledger.entry(str(user_id)) is None
    assert ledger.entry(str(uuid.uuid4())) is None


@pytest.mark.db
@pytest.mark.parametrize(
    "body",
    [
        b'{"deleted_at": "yesterday"}',
        b'{"deleted_at": "2026-12-20T09:30:15"}',  # no zone
        b"{}",
        b'{"deleted_at": "2026-12-20T09:30:15+00:00", "email": "x"}',
        b"not json",
    ],
    ids=["time not a time", "naive time", "no time", "extra field", "not json"],
)
def test_an_entry_with_a_body_of_another_shape_fails_its_read(
    ledger: DeletionLedger, stack: Stack, body: bytes
) -> None:
    """Nothing this app writes has that shape: reading the entry fails (`BadBody`) rather than
    guess a time (the jobs count it `failed` and go on). The listing still names it."""
    object_name = str(uuid.uuid4())
    put_blob(stack, object_name, body, bucket=LEDGER_BUCKET, content_type="application/json")
    try:
        assert object_name in ledger.names()
        with pytest.raises(StorageError) as caught:
            ledger.entry(object_name)
    finally:
        delete_blob(stack, object_name, bucket=LEDGER_BUCKET)
    assert caught.value.code == "BadBody"
    assert object_name not in str(caught.value)


@pytest.mark.parametrize(
    "name",
    ["not-a-user-id", str(uuid.uuid4()).upper(), uuid.uuid4().hex, f"{uuid.uuid4()}/x"],
    ids=["not a uuid", "uppercase", "no hyphens", "nested"],
)
def test_an_entry_named_otherwise_is_refused_before_any_request(name: str) -> None:
    """Only `str(uuid)` names are entries (the ledger writes no other): anything else is
    refused (`ValueError`, naming nothing) before a request is sent, as a read and as a user
    id."""
    with httpx.Client(timeout=2) as http:
        ledger = DeletionLedger(UNREACHABLE_URL, SecretStr(FAKE_KEY), http)
        with pytest.raises(ValueError, match="named for a user id") as caught:
            ledger.entry(name)
    assert name not in str(caught.value)
    with pytest.raises(ValueError, match="named for a user id"):
        entry_user_id(name)


def test_entry_user_id_reads_a_user_id_name() -> None:
    user_id = uuid.uuid4()
    assert entry_user_id(str(user_id)) == user_id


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
