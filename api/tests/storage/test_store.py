"""`InvoiceStore` against the real local Storage API (no mocks), plus its no-network parts.

Objects live at random `{user_id}/{invoice_id}/{attempt}` paths; every test deletes what it
stored.
"""

from __future__ import annotations

import io
import json
import os
import secrets
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta, timezone

import httpx
import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from tests.db_harness import Stack
from tests.upload_support import delete_blob, put_blob

from app.crypto.envelope import InvoiceBlob, invoice_aad, seal
from app.parsers import limits
from app.parsers.sandbox import DEFAULT_LIMITS
from app.storage import (
    BUCKET,
    MAX_OBJECT_BYTES,
    MAX_PDF_BYTES,
    InvoiceStore,
    StorageError,
    delete_blobs_best_effort,
    storage_path,
)
from app.storage import bucket as bucket_module
from app.storage import store as store_module

# A made-up key, random per run, so a leak into a message or repr is unmistakable.
FAKE_KEY = f"sb_secret_{secrets.token_urlsafe(24)}"
UNREACHABLE_URL = "http://127.0.0.1:1"  # nothing listens on port 1

# An upload attempt's claim token (its invoice row's uploaded_at).
CLAIMED_AT = datetime(2026, 12, 14, 9, 30, 15, 123456, tzinfo=UTC)
IST = timezone(timedelta(hours=5, minutes=30))

# A function that returns a fresh object path and deletes the object after the test.
type NewPath = Callable[[], str]


@pytest.fixture
def new_path(store: InvoiceStore) -> Iterator[NewPath]:
    paths: list[str] = []

    def make() -> str:
        path = storage_path(uuid.uuid4(), uuid.uuid4(), CLAIMED_AT)
        paths.append(path)
        return path

    try:
        yield make
    finally:
        for path in paths:
            store.delete(path)


def _sealed(size: int = 1000) -> bytes:
    """Ciphertext as the upload pipeline stores it: never starts with %PDF."""
    ids = (uuid.uuid4(), uuid.uuid4(), uuid.uuid4())
    return seal(os.urandom(32), os.urandom(size), invoice_aad(InvoiceBlob.PDF, *ids))


# --- paths and limits (no network) ---------------------------------------------------------


def test_storage_path_is_user_invoice_then_attempt() -> None:
    """The attempt segment is the claim token in UTC, to the microsecond, whatever its zone."""
    user_id, invoice_id = uuid.uuid4(), uuid.uuid4()
    in_ist = CLAIMED_AT.astimezone(IST)
    expected = f"{user_id}/{invoice_id}/20261214T093015123456Z"
    assert storage_path(user_id, invoice_id, CLAIMED_AT) == expected
    assert storage_path(user_id, invoice_id, in_ist) == expected
    on_the_second = CLAIMED_AT.replace(microsecond=0)
    assert storage_path(user_id, invoice_id, on_the_second).endswith("/20261214T093015000000Z")


def test_each_attempt_has_its_own_path() -> None:
    """A re-claim moves the claim token, so a retry never shares an object with an earlier
    attempt, even one microsecond apart."""
    user_id, invoice_id = uuid.uuid4(), uuid.uuid4()
    later = CLAIMED_AT + timedelta(microseconds=1)
    assert storage_path(user_id, invoice_id, CLAIMED_AT) != storage_path(user_id, invoice_id, later)


def test_storage_path_refuses_a_naive_claim_token() -> None:
    with pytest.raises(ValueError, match="aware"):
        storage_path(uuid.uuid4(), uuid.uuid4(), CLAIMED_AT.replace(tzinfo=None))


def test_object_limit_is_the_pdf_cap_plus_the_seal_overhead() -> None:
    assert BUCKET == "invoices"
    assert MAX_PDF_BYTES == 5 * 1024 * 1024
    assert MAX_OBJECT_BYTES == MAX_PDF_BYTES + 32


def test_the_pdf_cap_is_the_parser_sandboxs_cap() -> None:
    """One source for the 5 MiB cap: the upload cap, the sandbox's and the bucket's agree."""
    assert MAX_PDF_BYTES is limits.MAX_PDF_BYTES
    assert DEFAULT_LIMITS.max_bytes == MAX_PDF_BYTES


@pytest.mark.db
def test_the_bucket_limit_in_the_database_is_max_object_bytes(stack: Stack) -> None:
    """Pins the SQL literal in the bucket migration to the Python constant."""
    with psycopg.connect(stack.postgres_url) as admin:
        [(limit,)] = admin.execute(
            "select file_size_limit from storage.buckets where id = %s", (BUCKET,)
        ).fetchall()
    assert limit == MAX_OBJECT_BYTES


@pytest.mark.parametrize(
    "path",
    [
        "",
        "not-a-path",
        f"{uuid.uuid4()}",
        f"{uuid.uuid4()}/{uuid.uuid4()}",  # the shape before per-attempt paths
        f"{uuid.uuid4()}/{uuid.uuid4()}/extra",
        f"{uuid.uuid4()}/{uuid.uuid4()}/20261214T093015123456",  # no Z
        f"{uuid.uuid4()}/{uuid.uuid4()}/20261214T093015Z",  # no microseconds
        f"{uuid.uuid4()}/{uuid.uuid4()}/20261214T093015123456Z/x",
        f"{uuid.uuid4()}/{uuid.uuid4()}/../20261214T093015123456Z",
        f"../{uuid.uuid4()}",
        f"{uuid.uuid4()}/../{uuid.uuid4()}",
        f"{uuid.uuid4()}/{uuid.uuid4()}/20261214T093015123456Z?x=1",
    ],
)
def test_a_path_not_built_by_storage_path_is_refused(path: str) -> None:
    """Checked before any request, so nothing is sent (the URL is unreachable anyway)."""
    with httpx.Client() as http:
        invoice_store = InvoiceStore(UNREACHABLE_URL, SecretStr(FAKE_KEY), http)
        with pytest.raises(ValueError, match="storage_path"):
            invoice_store.put(path, b"x")
        with pytest.raises(ValueError, match="storage_path"):
            invoice_store.get(path)
        with pytest.raises(ValueError, match="storage_path"):
            invoice_store.delete(path)


def test_repr_hides_the_key_and_url() -> None:
    with httpx.Client() as http:
        invoice_store = InvoiceStore(UNREACHABLE_URL, SecretStr(FAKE_KEY), http)
        for text in (repr(invoice_store), str(invoice_store)):
            assert FAKE_KEY not in text
            assert "127.0.0.1" not in text
            assert "invoices" in text


def test_a_transport_failure_is_a_storage_error_naming_nothing_secret() -> None:
    path = storage_path(uuid.uuid4(), uuid.uuid4(), CLAIMED_AT)
    with httpx.Client(timeout=2) as http:
        invoice_store = InvoiceStore(UNREACHABLE_URL, SecretStr(FAKE_KEY), http)
        with pytest.raises(StorageError) as caught:
            invoice_store.put(path, b"x")
    message = str(caught.value)
    assert message.startswith("storage put failed")
    assert caught.value.status_code is None
    for secret in (FAKE_KEY, "127.0.0.1", path):
        assert secret not in message
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__


# --- the real local Storage (db) -----------------------------------------------------------


@pytest.mark.db
def test_put_get_delete_round_trip(store: InvoiceStore, new_path: NewPath) -> None:
    path = new_path()
    blob = _sealed()
    store.put(path, blob)
    assert store.get(path) == blob
    store.delete(path)
    with pytest.raises(StorageError) as caught:
        store.get(path)
    assert caught.value.code == "NoSuchKey"


@pytest.mark.db
def test_delete_missing_is_ok(store: InvoiceStore) -> None:
    path = storage_path(uuid.uuid4(), uuid.uuid4(), CLAIMED_AT)
    store.delete(path)
    store.delete(path)


@pytest.mark.db
def test_delete_raises_on_any_error_but_a_missing_object(stack: Stack) -> None:
    """Only NoSuchKey counts as already gone: a refused delete must not pass as done, or a
    cleanup would silently leave the blob behind."""
    with httpx.Client(timeout=10) as http:
        wrong_key = InvoiceStore(stack.api_url, SecretStr(FAKE_KEY), http)
        with pytest.raises(StorageError) as caught:
            wrong_key.delete(storage_path(uuid.uuid4(), uuid.uuid4(), CLAIMED_AT))
    assert caught.value.code == "AccessDenied"


@pytest.mark.db
def test_put_existing_path_fails(store: InvoiceStore, new_path: NewPath) -> None:
    path = new_path()
    original = _sealed()
    store.put(path, original)
    with pytest.raises(StorageError) as caught:
        store.put(path, _sealed())
    assert caught.value.code == "KeyAlreadyExists"
    assert store.get(path) == original  # no silent overwrite


@pytest.mark.db
def test_storage_errors_carry_no_key_url_path_or_body(
    store: InvoiceStore, new_path: NewPath, stack: Stack
) -> None:
    path = new_path()
    store.put(path, b"FSA1 body text")
    with pytest.raises(StorageError) as caught:
        store.put(path, b"FSA1 body text")
    message = str(caught.value)
    assert message == "storage put failed with HTTP 400 (KeyAlreadyExists)"
    for secret in (stack.service_role_key, stack.api_url, path, "body text", "already exists"):
        assert secret not in message
        assert secret not in repr(caught.value)


@pytest.mark.db
def test_anon_cannot_read_stored_object(
    store: InvoiceStore, new_path: NewPath, stack: Stack
) -> None:
    path = new_path()
    blob = _sealed()
    store.put(path, blob)
    url = f"{stack.api_url}/storage/v1/object"
    anon = {"apikey": stack.publishable_key, "Authorization": f"Bearer {stack.publishable_key}"}
    for response in (
        httpx.get(f"{url}/{BUCKET}/{path}", headers=anon),
        httpx.get(f"{url}/authenticated/{BUCKET}/{path}", headers=anon),
        httpx.get(f"{url}/public/{BUCKET}/{path}"),
    ):
        assert response.status_code in (400, 404)
        assert blob not in response.content


@pytest.mark.db
def test_bucket_accepts_ciphertext_only_under_the_pdf_content_type(
    store: InvoiceStore, new_path: NewPath, stack: Stack
) -> None:
    """Pins the content-type decision: Storage checks the declared type against the bucket's
    allow-list (application/pdf) and never inspects the bytes. So ciphertext uploads as
    application/pdf, and application/octet-stream is refused."""
    blob = _sealed()
    assert not blob.startswith(b"%PDF")
    path = new_path()
    store.put(path, blob)
    assert store.get(path) == blob
    refused = httpx.post(
        f"{stack.api_url}/storage/v1/object/{BUCKET}/{new_path()}",
        content=blob,
        headers={
            "apikey": stack.service_role_key,
            "Authorization": f"Bearer {stack.service_role_key}",
            "content-type": "application/octet-stream",
        },
    )
    assert refused.status_code in (400, 415)
    assert refused.json()["code"] == "InvalidMimeType"


@pytest.mark.db
def test_bucket_takes_a_sealed_5_mib_pdf_and_nothing_larger(
    store: InvoiceStore, new_path: NewPath
) -> None:
    """A 5 MiB PDF (the upload cap) is MAX_OBJECT_BYTES once sealed; one byte more is refused."""
    largest = new_path()
    store.put(largest, bytes(MAX_OBJECT_BYTES))
    assert len(store.get(largest)) == MAX_OBJECT_BYTES
    with pytest.raises(StorageError) as caught:
        store.put(new_path(), bytes(MAX_OBJECT_BYTES + 1))
    assert caught.value.code == "EntityTooLarge"


@pytest.mark.db
def test_the_app_lifespan_opens_a_working_store(
    api_app: FastAPI, api_client: TestClient, new_path: NewPath
) -> None:
    del api_client  # entering it ran the lifespan
    app_store = api_app.state.invoice_store
    assert isinstance(app_store, InvoiceStore)
    path = new_path()
    app_store.put(path, b"FSA1")
    assert app_store.get(path) == b"FSA1"


@pytest.mark.db
def test_delete_blobs_best_effort_deletes_each_and_survives_a_failure(
    store: InvoiceStore,
    new_path: NewPath,
    monkeypatch: pytest.MonkeyPatch,
    log_output: io.StringIO,
) -> None:
    """A path Storage refuses to delete is logged (no path) and the others still go."""
    first, refused, last = new_path(), new_path(), new_path()
    for path in (first, refused, last):
        store.put(path, _sealed())
    working_delete = store.delete

    def delete_refusing_one(path: str) -> None:
        if path == refused:
            raise StorageError("delete", 503, "SlowDown")
        working_delete(path)

    monkeypatch.setattr(store, "delete", delete_refusing_one)

    delete_blobs_best_effort(store, [first, refused, last])

    for gone in (first, last):
        with pytest.raises(StorageError) as caught:
            store.get(gone)
        assert caught.value.code == "NoSuchKey"
    assert store.get(refused)
    [record] = [json.loads(line) for line in log_output.getvalue().splitlines()]
    assert record["message"] == "invoice blob delete failed"
    assert (record["operation"], record["status"], record["code"]) == ("delete", 503, "SlowDown")
    assert refused not in log_output.getvalue()


# --- deleting a user's prefix (DELETE /v1/me step 4) ----------------------------------------


def _put_attempts(store: InvoiceStore, user_id: uuid.UUID, invoices: int, attempts: int) -> None:
    """Puts `attempts` objects (one per upload attempt) for each of `invoices` invoices."""
    for _ in range(invoices):
        invoice_id = uuid.uuid4()
        for attempt in range(attempts):
            claimed_at = CLAIMED_AT + timedelta(microseconds=attempt)
            store.put(storage_path(user_id, invoice_id, claimed_at), _sealed(10))


@pytest.mark.db
def test_delete_user_prefix_removes_every_attempt(
    store: InvoiceStore, new_path: NewPath, stack: Stack
) -> None:
    user_id = uuid.uuid4()
    _put_attempts(store, user_id, invoices=2, attempts=2)
    other = new_path()
    store.put(other, _sealed(10))

    assert store.delete_user_prefix(user_id) == 4

    assert _names_under(stack, user_id) == []
    assert store.get(other)  # another user's object survives
    assert store.delete_user_prefix(user_id) == 0


@pytest.mark.db
def test_delete_user_prefix_pages_through_the_listing(
    store: InvoiceStore, stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    """More objects than one page holds: every page is listed and deleted in batches."""
    monkeypatch.setattr(store, "page_size", 2)
    user_id = uuid.uuid4()
    _put_attempts(store, user_id, invoices=5, attempts=1)

    assert store.delete_user_prefix(user_id) == 5

    assert _names_under(stack, user_id) == []


def test_delete_user_prefix_refuses_a_name_outside_the_prefix() -> None:
    """A listed name outside `{user_id}/` is never deleted (Storage would have to misbehave for
    it to be listed: a prefix delete must never reach another user's objects)."""
    user_id = uuid.uuid4()
    own = storage_path(user_id, uuid.uuid4(), CLAIMED_AT)
    for foreign in (storage_path(uuid.uuid4(), uuid.uuid4(), CLAIMED_AT), str(user_id)):
        with pytest.raises(ValueError, match="outside"):
            store_module._names_under_prefix([own, foreign], user_id)  # pyright: ignore[reportPrivateUsage]
    assert store_module._names_under_prefix([own], user_id) == [own]  # pyright: ignore[reportPrivateUsage]


@pytest.mark.db
def test_delete_user_prefix_raises_when_storage_refuses(stack: Stack) -> None:
    with httpx.Client(timeout=10) as http:
        wrong_key = InvoiceStore(stack.api_url, SecretStr(FAKE_KEY), http)
        with pytest.raises(StorageError) as caught:
            wrong_key.delete_user_prefix(uuid.uuid4())
    assert str(caught.value).startswith("storage list failed")
    assert caught.value.status_code is not None


def test_delete_user_prefix_transport_failure_names_nothing_secret() -> None:
    user_id = uuid.uuid4()
    with httpx.Client(timeout=2) as http:
        invoice_store = InvoiceStore(UNREACHABLE_URL, SecretStr(FAKE_KEY), http)
        with pytest.raises(StorageError) as caught:
            invoice_store.delete_user_prefix(user_id)
    message = str(caught.value)
    assert message == "storage list failed: no response"
    for secret in (FAKE_KEY, "127.0.0.1", str(user_id)):
        assert secret not in message


@pytest.mark.parametrize(
    "body",
    [
        {"objects": []},  # no hasNext: never read as "no more pages"
        {"objects": [{"id": "x"}], "hasNext": False},
        {"objects": [{"name": "x", "created_at": "2026-12-20T09:21:55"}], "hasNext": False},
        {"hasNext": False},
        [],
    ],
    ids=["no hasNext", "object without name", "naive created_at", "no objects", "not an object"],
)
def test_a_list_page_of_another_shape_is_a_storage_error(body: object) -> None:
    """A Storage answer of another shape fails the listing rather than ending it early: a prefix
    delete must never report success with objects left."""
    response = httpx.Response(200, json=body)
    with pytest.raises(StorageError) as caught:
        bucket_module.parsed_body(bucket_module._LIST_PAGE, response, "list")  # pyright: ignore[reportPrivateUsage]
    assert (caught.value.status_code, caught.value.code) == (200, "BadBody")


def _names_under(stack: Stack, user_id: uuid.UUID) -> list[str]:
    """The object names under the user's prefix, read from the database (not the store)."""
    with psycopg.connect(stack.postgres_url) as admin:
        rows = admin.execute(
            "select name from storage.objects where bucket_id = %s and name like %s",
            (BUCKET, f"{user_id}/%"),
        ).fetchall()
    return [name for (name,) in rows]


# --- attempt times and the whole-bucket listing (sweep-orphans) -----------------------------


def test_attempt_time_is_the_inverse_of_storage_path() -> None:
    for claimed_at in (CLAIMED_AT, CLAIMED_AT.astimezone(IST), CLAIMED_AT.replace(microsecond=0)):
        path = storage_path(uuid.uuid4(), uuid.uuid4(), claimed_at)
        assert store_module.is_storage_path(path)
        assert store_module.attempt_time(path) == claimed_at


@pytest.mark.parametrize(
    "name",
    [
        "",
        "notes.txt",
        f"{uuid.uuid4()}/{uuid.uuid4()}",
        f"{uuid.uuid4()}/{uuid.uuid4()}/20261214T093015123456",
        f"{uuid.uuid4()}/{uuid.uuid4()}/20261214T093015123456Z/extra",
        f"x{uuid.uuid4()}/{uuid.uuid4()}/20261214T093015123456Z",
    ],
)
def test_attempt_time_is_none_for_any_other_shape(name: str) -> None:
    assert not store_module.is_storage_path(name)
    assert store_module.attempt_time(name) is None


def test_attempt_time_is_none_for_a_path_shape_that_is_no_real_time() -> None:
    """The shape allows month 13; such a name is still the path shape, but has no time."""
    name = f"{uuid.uuid4()}/{uuid.uuid4()}/20261399T250000000000Z"
    assert store_module.is_storage_path(name)
    assert store_module.attempt_time(name) is None


@pytest.mark.db
def test_list_all_lists_every_object_of_any_shape_with_its_creation_time(
    store: InvoiceStore, new_path: NewPath, stack: Stack
) -> None:
    path = new_path()
    store.put(path, _sealed(10))
    stray = f"stray-{uuid.uuid4()}/notes"
    put_blob(stack, stray)
    try:
        listed = {item.name: item for item in store.list_all()}
    finally:
        delete_blob(stack, stray)

    for name in (path, stray):
        created_at = listed[name].created_at
        assert created_at is not None
        assert abs(datetime.now(UTC) - created_at) < timedelta(minutes=5)


@pytest.mark.db
def test_list_all_pages_through_the_bucket(
    store: InvoiceStore, stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store, "page_size", 2)
    user_id = uuid.uuid4()
    _put_attempts(store, user_id, invoices=3, attempts=1)
    try:
        names = {item.name for item in store.list_all()}
        assert set(_names_under(stack, user_id)) <= names
    finally:
        store.delete_user_prefix(user_id)


@pytest.mark.db
def test_delete_paths_deletes_in_batches_and_is_idempotent(
    store: InvoiceStore, stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store, "page_size", 2)
    user_id = uuid.uuid4()
    _put_attempts(store, user_id, invoices=3, attempts=1)
    paths = _names_under(stack, user_id)

    assert store.delete_paths(paths) == 3

    assert _names_under(stack, user_id) == []
    assert store.delete_paths(paths) == 0  # already gone: not an error, not counted
    assert store.delete_paths([]) == 0


def test_delete_paths_refuses_a_name_of_another_shape_before_deleting() -> None:
    """Nothing is sent: the client points nowhere, so any request would fail differently."""
    with httpx.Client(timeout=2) as http:
        invoice_store = InvoiceStore(UNREACHABLE_URL, SecretStr(FAKE_KEY), http)
        with pytest.raises(ValueError, match="storage_path"):
            invoice_store.delete_paths([storage_path(uuid.uuid4(), uuid.uuid4(), CLAIMED_AT), "x"])
