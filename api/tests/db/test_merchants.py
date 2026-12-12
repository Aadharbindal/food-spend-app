"""`upsert_merchant` and the name rule (ruling R21) against the real database, as the API role.

Merchants are shared rows that outlive the test users, so every test keys its merchants on fresh
random identifiers and the `merchant_key` fixture deletes them (and their reports) afterwards.
"""

from __future__ import annotations

import random
import string
import threading
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import psycopg
import pytest
from tests.db_harness import (
    MakeUser,
    Stack,
    TestUser,
    connect_as_api,
    wait_until_blocked_on_a_lock,
)

from app.db.merchants import normalise_merchant_name, upsert_merchant
from app.db.pool import Conn
from app.parsers.models import Merchant, Platform

PLATFORM = Platform.ZOMATO
# Rajasthan's GST state code; `random_gstin` keeps it so the derived state is known.
GSTIN_STATE = "Rajasthan"


def random_gstin() -> str:
    """A well-formed GSTIN (app.parsers.gst.GSTIN_PATTERN) for state code 08, never reused."""
    letters = "".join(random.choices(string.ascii_uppercase, k=5))  # noqa: S311 - test data
    digits = "".join(random.choices(string.digits, k=4))  # noqa: S311 - test data
    return f"08{letters}{digits}A1Z5"


def random_fssai() -> str:
    return "".join(random.choices(string.digits, k=14))  # noqa: S311 - test data


def merchant(
    name: str, *, gstin: str | None = None, fssai: str | None = None, city: str | None = None
) -> Merchant:
    # The parser's own state is deliberately wrong: upsert_merchant derives it from the GSTIN.
    return Merchant(name_raw=name, gstin=gstin, fssai=fssai, city=city, state="Parser State")


# `merchant_key()` -> (gstin, fssai) for a merchant keyed on a fresh GSTIN; `merchant_key(
# gstin=False)` -> (None, fssai) for an unregistered one. Both are cleaned up after the test.
type MerchantKey = Callable[..., tuple[str | None, str]]


def _admin_rows(stack: Stack, query: str, params: tuple[Any, ...]) -> list[tuple[Any, ...]]:
    """Committed rows, read as the superuser on another connection."""
    with psycopg.connect(stack.postgres_url) as admin:
        return admin.execute(query, params).fetchall()  # pyright: ignore[reportArgumentType]


@pytest.fixture
def merchant_key(stack: Stack) -> Iterator[MerchantKey]:
    gstins: list[str] = []
    fssais: list[str] = []

    def make(*, gstin: bool = True) -> tuple[str | None, str]:
        key_gstin = random_gstin() if gstin else None
        if key_gstin is not None:
            gstins.append(key_gstin)
        fssais.append(fssai := random_fssai())
        return key_gstin, fssai

    try:
        yield make
    finally:
        # Reports first: their merchant foreign key is ON DELETE RESTRICT.
        with psycopg.connect(stack.postgres_url) as admin:
            admin.execute(
                "delete from public.merchant_name_reports where merchant_id in"
                " (select id from public.merchants where gstin = any(%s) or fssai = any(%s))",
                (gstins, fssais),
            )
            admin.execute(
                "delete from public.merchants where gstin = any(%s) or fssai = any(%s)",
                (gstins, fssais),
            )


def _upsert(conn: Conn, user: TestUser, printed: Merchant) -> uuid.UUID | None:
    """One upsert in a transaction of its own, committed (as the ingest transaction would)."""
    with conn.transaction():
        return upsert_merchant(conn, PLATFORM, printed, user.id)


def _upsert_on_own_connection(stack: Stack, user: TestUser, printed: Merchant) -> uuid.UUID | None:
    with connect_as_api(stack) as own_conn:
        return _upsert(own_conn, user, printed)


def _merchant_row(stack: Stack, merchant_id: uuid.UUID | None) -> tuple[Any, ...]:
    [row] = _admin_rows(
        stack,
        "select platform::text, name_raw, gstin, fssai, city, state from public.merchants"
        " where id = %s",
        (merchant_id,),
    )
    return row


def _name_raw(stack: Stack, merchant_id: uuid.UUID | None) -> str | None:
    return _merchant_row(stack, merchant_id)[1]


def _reports(stack: Stack, merchant_id: uuid.UUID | None) -> list[tuple[Any, ...]]:
    return _admin_rows(
        stack,
        "select user_id, name_normalised from public.merchant_name_reports"
        " where merchant_id = %s order by name_normalised, user_id",
        (merchant_id,),
    )


# --- normalise_merchant_name ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("Biryani  Blues", "biryani blues"),
        ("  BIRYANI\tBlues\n", "biryani blues"),
        ("Biryani Blues", "biryani blues"),  # a no-break space is whitespace too
        ("Café Mocha", "café mocha"),  # decomposed e + acute -> NFC
        ("CAFÉ MOCHA", "café mocha"),
        ("Straße Grill", "strasse grill"),  # casefold, not lower
        (" \t\n ", ""),
    ],
)
def test_normalise_merchant_name(printed: str, expected: str) -> None:
    assert normalise_merchant_name(printed) == expected


# --- upsert_merchant (database) ------------------------------------------------------------


@pytest.mark.db
def test_same_gstin_reuses_merchant(
    stack: Stack, api_conn: Conn, make_user: MakeUser, merchant_key: MerchantKey
) -> None:
    gstin, fssai = merchant_key()
    first = _upsert(api_conn, make_user(), merchant("Cafe One", gstin=gstin, fssai=fssai))
    # Same GSTIN, another FSSAI and name: still the same merchant.
    second = _upsert(api_conn, make_user(), merchant("Cafe Two", gstin=gstin, fssai=random_fssai()))
    assert first is not None
    assert first == second
    assert _merchant_row(stack, first) == ("zomato", None, gstin, fssai, None, GSTIN_STATE)


@pytest.mark.db
def test_fssai_key_when_unregistered(
    stack: Stack, api_conn: Conn, make_user: MakeUser, merchant_key: MerchantKey
) -> None:
    _, fssai = merchant_key(gstin=False)
    first = _upsert(api_conn, make_user(), merchant("Dhaba", fssai=fssai, city="Jaipur"))
    second = _upsert(api_conn, make_user(), merchant("Dhaba", fssai=fssai))
    assert first is not None
    assert first == second
    # No GSTIN, so no state; city is never taken from the invoice.
    assert _merchant_row(stack, first) == ("zomato", "Dhaba", None, fssai, None, None)


@pytest.mark.db
def test_a_registered_merchant_is_not_the_unregistered_one_with_its_fssai(
    api_conn: Conn, make_user: MakeUser, merchant_key: MerchantKey
) -> None:
    """The FSSAI key only applies without a GSTIN (the partial unique indexes agree)."""
    gstin, fssai = merchant_key()
    unregistered = _upsert(api_conn, make_user(), merchant("Dhaba", fssai=fssai))
    registered = _upsert(api_conn, make_user(), merchant("Dhaba", gstin=gstin, fssai=fssai))
    assert None not in (unregistered, registered)
    assert unregistered != registered


@pytest.mark.db
def test_no_key_returns_none(stack: Stack, api_conn: Conn, make_user: MakeUser) -> None:
    user = make_user()
    assert _upsert(api_conn, user, merchant("Street Stall")) is None
    assert (
        _admin_rows(
            stack, "select 1 from public.merchant_name_reports where user_id = %s", (user.id,)
        )
        == []
    )


@pytest.mark.db
def test_state_from_gstin(
    stack: Stack, api_conn: Conn, make_user: MakeUser, merchant_key: MerchantKey
) -> None:
    gstin, _ = merchant_key()
    merchant_id = _upsert(api_conn, make_user(), merchant("Cafe", gstin=gstin))
    assert _merchant_row(stack, merchant_id)[5] == GSTIN_STATE


@pytest.mark.db
def test_name_published_only_after_two_users(
    stack: Stack, api_conn: Conn, make_user: MakeUser, merchant_key: MerchantKey
) -> None:
    gstin, _ = merchant_key()
    first, second, third = make_user(), make_user(), make_user()

    merchant_id = _upsert(api_conn, first, merchant("Biryani Blues", gstin=gstin))
    assert _name_raw(stack, merchant_id) is None

    # The same user reporting again is still one user.
    _upsert(api_conn, first, merchant("Biryani Blues", gstin=gstin))
    assert _name_raw(stack, merchant_id) is None

    # A second user with a different name: no two users agree yet.
    _upsert(api_conn, second, merchant("Blues Kitchen", gstin=gstin))
    assert _name_raw(stack, merchant_id) is None

    # A third user printing the first one's name differently: the printed name of the report
    # that reached 2 users is published as printed.
    _upsert(api_conn, third, merchant("BIRYANI  blues", gstin=gstin))
    assert _name_raw(stack, merchant_id) == "BIRYANI  blues"

    # Never overwritten afterwards, even when another name reaches 2 users.
    _upsert(api_conn, first, merchant("Blues Kitchen", gstin=gstin))
    assert _name_raw(stack, merchant_id) == "BIRYANI  blues"


@pytest.mark.db
def test_a_later_report_replaces_the_users_earlier_one(
    stack: Stack, api_conn: Conn, make_user: MakeUser, merchant_key: MerchantKey
) -> None:
    gstin, _ = merchant_key()
    first, second = make_user(), make_user()
    merchant_id = _upsert(api_conn, first, merchant("Old Name", gstin=gstin))
    _upsert(api_conn, first, merchant("New Name", gstin=gstin))
    assert _reports(stack, merchant_id) == [(first.id, "new name")]

    # The replaced name no longer counts: a second user reporting it publishes nothing.
    _upsert(api_conn, second, merchant("Old Name", gstin=gstin))
    assert _name_raw(stack, merchant_id) is None


@pytest.mark.db
def test_a_blank_name_is_not_reported(
    stack: Stack, api_conn: Conn, make_user: MakeUser, merchant_key: MerchantKey
) -> None:
    """A name that normalises to '' has nothing to count: the merchant is still keyed and the
    ingest goes on, without a report."""
    gstin, _ = merchant_key()
    merchant_id = _upsert(api_conn, make_user(), merchant(" \t ", gstin=gstin))
    assert merchant_id is not None
    assert _reports(stack, merchant_id) == []


@pytest.mark.db
def test_upsert_does_not_commit(
    stack: Stack, api_conn: Conn, make_user: MakeUser, merchant_key: MerchantKey
) -> None:
    """It joins the caller's transaction: a rollback leaves no merchant and no report."""
    gstin, _ = merchant_key()
    user = make_user()
    with api_conn.transaction(force_rollback=True):
        merchant_id = upsert_merchant(api_conn, PLATFORM, merchant("Cafe", gstin=gstin), user.id)
        assert merchant_id is not None
    assert _admin_rows(stack, "select 1 from public.merchants where gstin = %s", (gstin,)) == []


@pytest.mark.db
def test_upsert_refuses_a_connection_outside_a_transaction(
    api_conn: Conn, make_user: MakeUser, merchant_key: MerchantKey
) -> None:
    """In autocommit each statement would commit alone and the row lock that orders concurrent
    reports would end at once."""
    gstin, _ = merchant_key()
    with pytest.raises(RuntimeError, match="READ COMMITTED transaction"):
        upsert_merchant(api_conn, PLATFORM, merchant("Cafe", gstin=gstin), make_user().id)


@pytest.mark.db
def test_upsert_refuses_a_repeatable_read_transaction(
    api_conn: Conn, make_user: MakeUser, merchant_key: MerchantKey
) -> None:
    """Under REPEATABLE READ the count would read the transaction's first snapshot and miss a
    report committed while it waited on the lock."""
    gstin, _ = merchant_key()
    with api_conn.transaction(force_rollback=True):
        api_conn.execute("set transaction isolation level repeatable read")
        with pytest.raises(RuntimeError, match="READ COMMITTED transaction"):
            upsert_merchant(api_conn, PLATFORM, merchant("Cafe", gstin=gstin), make_user().id)


# --- concurrency ---------------------------------------------------------------------------


@pytest.mark.db
def test_concurrent_first_reports_make_one_merchant_and_publish(
    stack: Stack, make_user: MakeUser, merchant_key: MerchantKey
) -> None:
    """Two users ingest the same new merchant at the same time, on two connections."""
    gstin, _ = merchant_key()
    users = [make_user(), make_user()]
    start = threading.Barrier(2)

    def ingest(user: TestUser) -> uuid.UUID | None:
        # Both connections are open before the barrier, so the two calls really overlap.
        with connect_as_api(stack) as own_conn:
            start.wait()
            return _upsert(own_conn, user, merchant("Cafe Mocha", gstin=gstin))

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = executor.map(ingest, users)

    assert first is not None
    assert first == second
    assert _admin_rows(stack, "select 1 from public.merchants where gstin = %s", (gstin,)) == [(1,)]
    assert _name_raw(stack, first) == "Cafe Mocha"


@pytest.mark.db
@pytest.mark.parametrize("first_commits", [True, False], ids=["commit", "rollback"])
def test_a_second_ingest_of_a_new_merchant_waits_for_the_first(
    stack: Stack,
    api_conn: Conn,
    make_user: MakeUser,
    merchant_key: MerchantKey,
    first_commits: bool,
) -> None:
    """The second insert waits on the first one's uncommitted merchant row: it reuses that row
    (and publishes the name) if the first commits, and makes its own if the first rolls back."""
    gstin, _ = merchant_key()
    first_user, second_user = make_user(), make_user()
    printed = merchant("Cafe Mocha", gstin=gstin)
    with ThreadPoolExecutor(max_workers=1) as executor:
        with api_conn.transaction(force_rollback=not first_commits):
            first = upsert_merchant(api_conn, PLATFORM, printed, first_user.id)
            second_future = executor.submit(_upsert_on_own_connection, stack, second_user, printed)
            wait_until_blocked_on_a_lock(stack, "%insert into public.merchants%")
        second = second_future.result()

    assert (first == second) is first_commits
    assert _name_raw(stack, second) == ("Cafe Mocha" if first_commits else None)


@pytest.mark.db
def test_a_concurrent_report_of_the_same_name_is_counted(
    stack: Stack, api_conn: Conn, make_user: MakeUser, merchant_key: MerchantKey
) -> None:
    """The race the row lock closes: on an existing merchant, two users report the same name in
    overlapping transactions. Without the lock each would count only its own report and leave
    the name null; with it the second waits for the first to commit, then counts both."""
    gstin, _ = merchant_key()
    printed = merchant("Cafe Mocha", gstin=gstin)
    merchant_id = _upsert(api_conn, make_user(), merchant("Someone Else", gstin=gstin))
    first_user, second_user = make_user(), make_user()
    with ThreadPoolExecutor(max_workers=1) as executor:
        with api_conn.transaction():
            upsert_merchant(api_conn, PLATFORM, printed, first_user.id)
            second_future = executor.submit(_upsert_on_own_connection, stack, second_user, printed)
            wait_until_blocked_on_a_lock(stack, "%from public.merchants%for no key update%")
        assert second_future.result() == merchant_id

    assert _name_raw(stack, merchant_id) == "Cafe Mocha"
