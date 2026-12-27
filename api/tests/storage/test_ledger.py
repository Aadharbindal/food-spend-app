"""`DeletionLedger` against the real local Storage API (no mocks), plus its no-network parts.
The rules every backend must keep also run as the vault's user over `FakeVault` (`backend`).

Entries are named for random user ids that belong to no account; every test removes what it
recorded. Other tests' entries may be in the bucket meanwhile, so each test looks only at its
own ids.
"""

from __future__ import annotations

import json
import secrets
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from functools import partial

import httpx
import pytest
from pydantic import SecretStr
from tests.db_harness import Stack, admin_rows
from tests.fake_clock import FakeClock
from tests.upload_support import put_blob
from tests.vault_fake import VAULT_URL, FakeVault, vault_settings

from app.config import Settings, secret_key_headers
from app.storage import (
    LEDGER_BUCKET,
    DeletionLedger,
    LedgerEntry,
    StorageError,
    SupabaseLedgerObjects,
    entry_user_id,
    open_deletion_ledger,
)
from app.storage.bucket import Credential
from app.storage.vault import VaultSession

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


def _with(key: str) -> Credential:
    return partial(secret_key_headers, SecretStr(key))


def unreachable_ledger(http: httpx.Client) -> DeletionLedger:
    return DeletionLedger(SupabaseLedgerObjects(UNREACHABLE_URL, _with(FAKE_KEY), http))


@dataclass
class Backend:
    """One place the ledger can live. `write_raw` stores a body the ledger would not write.
    Entries of the `ids` are removed after the test."""

    ledger: DeletionLedger
    write_raw: Callable[[str, bytes], None]
    ids: list[uuid.UUID] = field(default_factory=list[uuid.UUID])

    def new_id(self) -> uuid.UUID:
        self.ids.append(uuid.uuid4())
        return self.ids[-1]


@pytest.fixture(params=[pytest.param("supabase", marks=pytest.mark.db), "vault"])
def backend(request: pytest.FixtureRequest) -> Iterator[Backend]:
    if request.param == "vault":
        vault, clock = FakeVault(), FakeClock()
        http = vault.client()
        session = VaultSession(vault_settings(), http, clock)
        objects = SupabaseLedgerObjects(VAULT_URL, session.headers, http)
        yield Backend(
            DeletionLedger(objects),
            lambda name, body: vault.objects.update({f"{LEDGER_BUCKET}/{name}": body}),
        )
        return
    stack: Stack = request.getfixturevalue("stack")

    def write_raw(name: str, body: bytes) -> None:
        put_blob(stack, name, body, bucket=LEDGER_BUCKET, content_type="application/json")

    made = Backend(request.getfixturevalue("ledger"), write_raw)
    try:
        yield made
    finally:
        made.ledger.remove(made.ids)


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


def test_ledger_record_is_idempotent(backend: Backend) -> None:
    """Recording a deletion again (a retried `DELETE /v1/me`, `finish-deletions`, or a replay's
    new tombstone) is a put-if-absent: no error, still one entry, and the first time stays, so a
    replay never extends the entry's retention."""
    user_id, ledger = backend.new_id(), backend.ledger

    ledger.record(user_id, DELETED_AT)
    ledger.record(user_id, DELETED_AT.astimezone(IST))  # the same instant, in another zone
    ledger.record(user_id, DELETED_AT + timedelta(days=1))  # a later deletion of the same id

    assert entries_of(ledger, backend.ids) == {user_id: DELETED_AT}
    assert ledger.names().count(str(user_id)) == 1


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
    size, mimetype = stored_body(stack, user_id)
    assert mimetype == "application/json"
    assert size <= 256  # the bucket's file_size_limit


@pytest.mark.db
def test_ledger_lists_every_page(stack: Stack, user_ids: list[uuid.UUID]) -> None:
    """More entries than one page holds (a page of 2 here): every page is listed, and the
    remove goes in batches of the page size. Other tests' entries may be listed too, so only
    these ids are looked for."""
    ids = [uuid.uuid4() for _ in range(5)]
    user_ids.extend(ids)
    with httpx.Client(timeout=30) as http:
        small_pages = DeletionLedger(
            SupabaseLedgerObjects(stack.api_url, _with(stack.service_role_key), http, page_size=2)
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


def test_ledger_remove_is_idempotent(backend: Backend) -> None:
    kept, removed, ledger = backend.new_id(), backend.new_id(), backend.ledger
    ledger.record(kept, DELETED_AT)
    ledger.record(removed, DELETED_AT)

    assert ledger.remove([removed]) == 1

    assert entries_of(ledger, backend.ids) == {kept: DELETED_AT}
    assert ledger.remove([removed]) == 0  # already gone: not an error, not counted
    assert ledger.remove([]) == 0


def test_an_entry_never_recorded_or_removed_after_the_listing_reads_as_none(
    backend: Backend,
) -> None:
    """Task 7 review Minor 1: an entry removed between the listing and its read (a purge running
    meanwhile) reads as None, so a reader skips it rather than fail."""
    user_id, ledger = backend.new_id(), backend.ledger
    ledger.record(user_id, DELETED_AT)
    assert str(user_id) in ledger.names()

    ledger.remove([user_id])

    assert ledger.entry(str(user_id)) is None
    assert ledger.entry(str(uuid.uuid4())) is None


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
    backend: Backend, body: bytes
) -> None:
    """Nothing this app writes has that shape: reading the entry fails (`BadBody`) rather than
    guess a time (the jobs count it `failed` and go on). The listing still names it."""
    object_name = str(backend.new_id())
    backend.write_raw(object_name, body)
    assert object_name in backend.ledger.names()
    with pytest.raises(StorageError) as caught:
        backend.ledger.entry(object_name)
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
        ledger = unreachable_ledger(http)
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
        wrong_key = DeletionLedger(SupabaseLedgerObjects(stack.api_url, _with(FAKE_KEY), http))
        with pytest.raises(StorageError) as caught:
            wrong_key.record(user_id, DELETED_AT)
    assert str(caught.value).startswith("storage put failed with HTTP")
    for secret in (FAKE_KEY, str(user_id)):
        assert secret not in str(caught.value)


# --- no network ----------------------------------------------------------------------------


def test_record_refuses_a_time_without_a_zone() -> None:
    with httpx.Client(timeout=2) as http:
        ledger = unreachable_ledger(http)
        with pytest.raises(ValueError, match="timezone-aware"):
            ledger.record(uuid.uuid4(), DELETED_AT.replace(tzinfo=None))


def test_a_transport_failure_names_nothing_secret() -> None:
    user_id = uuid.uuid4()
    with httpx.Client(timeout=2) as http:
        ledger = unreachable_ledger(http)
        assert FAKE_KEY not in repr(ledger)
        assert repr(ledger) == "DeletionLedger(SupabaseLedgerObjects(bucket='deletion-ledger'))"
        with pytest.raises(StorageError) as caught:
            ledger.record(user_id, DELETED_AT)
    assert str(caught.value) == "storage put failed: no response"
    assert caught.value.__cause__ is None


def test_ledger_entry_is_a_user_id_and_a_time() -> None:
    entry = LedgerEntry(uuid.uuid4(), DELETED_AT)
    assert (entry.user_id.version, entry.deleted_at) == (4, DELETED_AT)


@pytest.mark.db
def test_the_ledger_lives_where_the_settings_say(stack_settings: Settings) -> None:
    """With a vault, an entry goes there; the local stack keeps its own."""
    elsewhere = vault_settings().model_copy(update={"url": UNREACHABLE_URL})
    hosted = stack_settings.model_copy(update={"vault": elsewhere})
    with (
        open_deletion_ledger(hosted) as ledger,
        pytest.raises(StorageError, match="sign-in failed: no response"),
    ):
        ledger.names()
    with open_deletion_ledger(stack_settings) as ledger:
        assert ledger.entry(str(uuid.uuid4())) is None
