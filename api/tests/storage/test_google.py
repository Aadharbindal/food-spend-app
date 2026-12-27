"""`GoogleBucket` and `MetadataToken` against `FakeGoogle` (its docstring says what that proves)."""

from datetime import timedelta

import httpx
import pytest
from tests.fake_clock import FakeClock, frozen_now
from tests.google_fake import BUCKET, TOKEN, FakeGoogle

from app.storage import StorageError
from app.storage.google import GoogleBucket, MetadataToken

METADATA, STORAGE = "metadata.google.internal", "storage.googleapis.com"
NAME = "daily/2026-12-27.dump"


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle(page_size=2)


def bucket_of(google: FakeGoogle) -> GoogleBucket:
    return GoogleBucket(BUCKET, google.client(), lambda: TOKEN)


def test_put_new_is_conditional(google: FakeGoogle) -> None:
    bucket = bucket_of(google)
    assert bucket.put_new(NAME, b"first", "application/json") is True
    assert bucket.put_new(NAME, b"second", "application/json") is False
    assert google.objects == {NAME: b"first"}
    assert google.requests[0].url.params["ifGenerationMatch"] == "0"
    assert google.requests[0].headers["Content-Type"] == "application/json"


def test_names_follow_every_page(google: FakeGoogle) -> None:
    google.objects = {name: b"" for name in "abcde"}
    assert bucket_of(google).names() == list("abcde")
    assert google.count(STORAGE) == 3


def test_an_empty_bucket_lists_nothing(google: FakeGoogle) -> None:
    assert bucket_of(google).names() == []


def test_a_missing_object_reads_as_none(google: FakeGoogle) -> None:
    google.objects[NAME] = b"body"
    bucket = bucket_of(google)
    assert bucket.read(NAME) == b"body"
    assert bucket.read("other") is None


def test_remove_counts_only_what_was_there(google: FakeGoogle) -> None:
    google.objects = {NAME: b"", "kept": b""}
    assert bucket_of(google).remove([NAME, "gone"]) == 1
    assert list(google.objects) == ["kept"]


@pytest.mark.parametrize("body", [b"{}", b"not json", b'{"kind": "storage#object"}'])
def test_a_listing_of_another_shape_fails_rather_than_looks_empty(body: bytes) -> None:
    http = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=body)))
    with pytest.raises(StorageError) as caught:
        GoogleBucket(BUCKET, http, lambda: TOKEN).names()
    assert caught.value.code == "BadBody"


def test_the_token_is_reused_then_refreshed(google: FakeGoogle, clock: FakeClock) -> None:
    frozen_now(clock)
    token = MetadataToken(google.client(), clock)
    assert token() == TOKEN
    clock.advance(timedelta(seconds=3299))
    assert token() == TOKEN
    assert google.count(METADATA) == 1
    clock.advance(timedelta(seconds=2))
    token()
    assert google.count(METADATA) == 2


def _refused(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"no route to {request.url}")


def test_an_error_carries_no_name_token_or_body(google: FakeGoogle, clock: FakeClock) -> None:
    google.fail_with = 503
    down = httpx.Client(transport=httpx.MockTransport(_refused))
    odd = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, text=TOKEN)))
    bucket = bucket_of(google)
    offline = GoogleBucket(BUCKET, down, lambda: TOKEN)
    attempts = {
        "storage put failed with HTTP 503": lambda: bucket.put_new(NAME, b"private", "text/plain"),
        "storage list failed with HTTP 503": bucket.names,
        "storage get failed with HTTP 503": lambda: bucket.read(NAME),
        "storage delete failed with HTTP 503": lambda: bucket.remove([NAME]),
        "storage get failed: no response": lambda: offline.read(NAME),
        "storage token failed: no response": MetadataToken(down, clock),
        "storage token failed with HTTP 200 (BadBody)": MetadataToken(odd, clock),
    }
    for message, attempt in attempts.items():
        with pytest.raises(StorageError) as caught:
            attempt()
        assert str(caught.value) == message
        assert caught.value.__cause__ is None
    assert TOKEN not in repr(bucket)
