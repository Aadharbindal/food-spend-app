"""DEK wrapping (no database) and `get_or_create_user_key` against the real database."""

from __future__ import annotations

import base64
import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from pydantic import SecretStr
from tests.db_harness import MakeUser, Stack, connect_as_api, wait_until_blocked_on_a_lock

from app.config import Settings
from app.crypto import keys
from app.crypto.envelope import DecryptError, open_sealed, seal
from app.crypto.keys import (
    UserKey,
    can_rewrap_user_key,
    get_or_create_user_key,
    get_user_key,
    rewrap_user_key,
    unwrap_dek,
    wrap_dek,
)
from app.db.pool import Conn

MASTER = os.urandom(32)
DEK = os.urandom(32)
USER_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
OTHER_USER_ID = uuid.UUID("44444444-4444-4444-8444-444444444444")


# --- wrapping (no database) ----------------------------------------------------------------


def test_wrap_round_trip() -> None:
    wrapped = wrap_dek(MASTER, "m1", DEK, USER_ID)
    assert DEK not in wrapped
    assert unwrap_dek(MASTER, "m1", wrapped, USER_ID) == DEK


def test_wrap_aad_is_dek_user_and_kid() -> None:
    # Pins the wrap AAD: a wrapped DEK opens with the documented AAD and the master key.
    wrapped = wrap_dek(MASTER, "m1", DEK, USER_ID)
    blob_aad = f"dek|{USER_ID}|m1".encode()
    assert open_sealed(MASTER, wrapped, blob_aad) == DEK


@pytest.mark.parametrize(
    ("master", "kid", "user_id"),
    [
        (os.urandom(32), "m1", USER_ID),  # another master key
        (MASTER, "m2", USER_ID),  # wrapped under another kid
        (MASTER, "m1", OTHER_USER_ID),  # another user's row
    ],
    ids=["master", "kid", "user"],
)
def test_unwrap_with_anything_else_fails(master: bytes, kid: str, user_id: uuid.UUID) -> None:
    wrapped = wrap_dek(MASTER, "m1", DEK, USER_ID)
    with pytest.raises(DecryptError):
        unwrap_dek(master, kid, wrapped, user_id)


def test_unwrap_refuses_a_dek_of_the_wrong_length() -> None:
    short = seal(MASTER, b"k" * 16, f"dek|{USER_ID}|m1".encode())
    with pytest.raises(DecryptError):
        unwrap_dek(MASTER, "m1", short, USER_ID)


def test_wrap_refuses_a_dek_of_the_wrong_length() -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        wrap_dek(MASTER, "m1", b"k" * 16, USER_ID)


def test_user_key_repr_hides_the_dek() -> None:
    key = UserKey(dek_id=USER_ID, dek=DEK)
    for text in (repr(key), str(key)):
        assert str(USER_ID) in text
        assert DEK.hex() not in text
        assert repr(DEK) not in text
        assert "dek=" not in text


# --- get_or_create_user_key (database) -----------------------------------------------------


def _key_text() -> SecretStr:
    return SecretStr(base64.b64encode(os.urandom(32)).decode())


@pytest.fixture
def keyring(stack_settings: Settings) -> Settings:
    """Stack settings with a two-key master keyring, `k1` active."""
    return stack_settings.model_copy(
        update={
            "invoice_master_keys": {"k1": _key_text(), "k2": _key_text()},
            "active_master_kid": "k1",
        }
    )


def _get_on_own_connection(stack: Stack, settings: Settings, user_id: uuid.UUID) -> UserKey:
    with connect_as_api(stack) as own_conn:
        return get_or_create_user_key(own_conn, settings, user_id)


def _rows(stack: Stack, user_id: uuid.UUID) -> list[tuple[uuid.UUID, bytes, str]]:
    """The user's committed user_keys rows, read as the superuser on another connection."""
    with psycopg.connect(stack.postgres_url) as admin:
        return [
            (dek_id, bytes(wrapped), kid)
            for dek_id, wrapped, kid in admin.execute(
                "select dek_id, wrapped_dek, master_key_id from public.user_keys"
                " where user_id = %s",
                (user_id,),
            )
        ]


@pytest.mark.db
def test_get_or_create_creates_once_then_returns_the_same_key(
    stack: Stack, api_conn: Conn, keyring: Settings, make_user: MakeUser
) -> None:
    user = make_user()
    first = get_or_create_user_key(api_conn, keyring, user.id)
    second = get_or_create_user_key(api_conn, keyring, user.id)
    assert first == second
    assert len(first.dek) == 32
    [(dek_id, wrapped, kid)] = _rows(stack, user.id)
    assert (dek_id, kid) == (first.dek_id, "k1")
    assert first.dek not in wrapped


@pytest.mark.db
def test_users_get_different_keys(api_conn: Conn, keyring: Settings, make_user: MakeUser) -> None:
    first = get_or_create_user_key(api_conn, keyring, make_user().id)
    second = get_or_create_user_key(api_conn, keyring, make_user().id)
    assert first.dek_id != second.dek_id
    assert first.dek != second.dek


@pytest.mark.db
def test_unwrap_with_old_master_kid(
    stack: Stack, api_conn: Conn, keyring: Settings, make_user: MakeUser
) -> None:
    old_user = make_user()
    created = get_or_create_user_key(api_conn, keyring, old_user.id)
    rotated = keyring.model_copy(update={"active_master_kid": "k2"})
    # The existing key still opens under its own kid, and is not re-wrapped.
    assert get_or_create_user_key(api_conn, rotated, old_user.id) == created
    assert [kid for _, _, kid in _rows(stack, old_user.id)] == ["k1"]
    # A new user's key is wrapped under the new active kid.
    new_user = make_user()
    get_or_create_user_key(api_conn, rotated, new_user.id)
    assert [kid for _, _, kid in _rows(stack, new_user.id)] == ["k2"]


@pytest.mark.db
def test_a_kid_missing_from_the_keyring_is_named_without_key_material(
    api_conn: Conn, keyring: Settings, make_user: MakeUser
) -> None:
    user = make_user()
    get_or_create_user_key(api_conn, keyring, user.id)
    k2 = keyring.invoice_master_keys["k2"]
    without_k1 = keyring.model_copy(
        update={"invoice_master_keys": {"k2": k2}, "active_master_kid": "k2"}
    )
    with pytest.raises(LookupError, match="'k1'") as caught:
        get_or_create_user_key(api_conn, without_k1, user.id)
    assert k2.get_secret_value() not in str(caught.value)


@pytest.mark.db
def test_concurrent_get_or_create_makes_one_key(
    stack: Stack, keyring: Settings, make_user: MakeUser
) -> None:
    user = make_user()
    start = threading.Barrier(2)

    def create() -> UserKey:
        # Both connections are open before the barrier, so the two calls really overlap
        # instead of one finishing while the other is still connecting.
        with connect_as_api(stack) as own_conn:
            start.wait()
            return get_or_create_user_key(own_conn, keyring, user.id)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = [future.result() for future in [executor.submit(create) for _ in "ab"]]
    assert first == second
    assert len(_rows(stack, user.id)) == 1


@pytest.mark.db
@pytest.mark.parametrize("first_commits", [True, False], ids=["commit", "rollback"])
def test_get_or_create_inside_a_caller_transaction(
    stack: Stack, api_conn: Conn, keyring: Settings, make_user: MakeUser, first_commits: bool
) -> None:
    """Under READ COMMITTED a second caller waits for the first one's uncommitted row: it gets
    that key if the first commits, and makes its own if the first rolls back."""
    user = make_user()
    with ThreadPoolExecutor(max_workers=1) as executor:
        with api_conn.transaction(force_rollback=not first_commits):
            first = get_or_create_user_key(api_conn, keyring, user.id)
            second_future = executor.submit(_get_on_own_connection, stack, keyring, user.id)
            wait_until_blocked_on_a_lock(stack, "%insert into public.user_keys%")
        second = second_future.result()
    [(dek_id, _, _)] = _rows(stack, user.id)
    assert dek_id == second.dek_id
    assert (first == second) is first_commits


@pytest.mark.db
def test_get_user_key_never_creates_one(
    stack: Stack, api_conn: Conn, keyring: Settings, make_user: MakeUser
) -> None:
    user = make_user()

    assert get_user_key(api_conn, keyring, user.id) is None
    assert _rows(stack, user.id) == []
    created = get_or_create_user_key(api_conn, keyring, user.id)
    assert get_user_key(api_conn, keyring, user.id) == created


@pytest.mark.db
def test_get_or_create_names_a_key_row_gone_after_the_insert(
    api_conn: Conn, keyring: Settings, make_user: MakeUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fault injection: the insert keeps no row, as when the user is deleted right after it
    (the row cascades away). The error says so; nothing is unpacked from a missing row."""
    monkeypatch.setattr(
        keys,
        "_INSERT",
        "insert into public.user_keys (user_id, wrapped_dek, master_key_id)"
        " select %s, %s, %s where false",
    )

    with pytest.raises(LookupError, match="no key row"):
        get_or_create_user_key(api_conn, keyring, make_user().id)


# --- rewrap_user_key (database) --------------------------------------------------------------


@pytest.mark.db
def test_rewrap_moves_a_key_to_the_active_kid_keeping_its_dek_and_id(
    stack: Stack, api_conn: Conn, keyring: Settings, make_user: MakeUser
) -> None:
    user = make_user()
    created = get_or_create_user_key(api_conn, keyring, user.id)
    [(_, wrapped, _)] = _rows(stack, user.id)
    rotated = keyring.model_copy(update={"active_master_kid": "k2"})
    # The dry-run check agrees and writes nothing; without k1 it raises as the re-wrap would.
    assert can_rewrap_user_key(api_conn, rotated, user.id) is True
    assert _rows(stack, user.id)[0][2] == "k1"
    k2_keys = {"k2": keyring.invoice_master_keys["k2"]}
    with pytest.raises(LookupError, match="'k1'"):
        can_rewrap_user_key(
            api_conn, rotated.model_copy(update={"invoice_master_keys": k2_keys}), user.id
        )

    with api_conn.transaction():
        assert rewrap_user_key(api_conn, rotated, user.id) is True

    [(dek_id, rewrapped, kid)] = _rows(stack, user.id)
    assert (dek_id, kid) == (created.dek_id, "k2")
    assert rewrapped != wrapped
    # Only k2 is needed now, and it opens the same DEK.
    k2_only = rotated.model_copy(
        update={"invoice_master_keys": {"k2": keyring.invoice_master_keys["k2"]}}
    )
    assert get_user_key(api_conn, k2_only, user.id) == created
    # Already on the active kid: nothing to do, nothing written.
    with api_conn.transaction():
        assert rewrap_user_key(api_conn, rotated, user.id) is False
    assert can_rewrap_user_key(api_conn, rotated, user.id) is False
    assert _rows(stack, user.id) == [(dek_id, rewrapped, kid)]


@pytest.mark.db
def test_rewrap_of_a_user_without_a_key_does_nothing(
    stack: Stack, api_conn: Conn, keyring: Settings, make_user: MakeUser
) -> None:
    user = make_user()
    with api_conn.transaction():
        assert rewrap_user_key(api_conn, keyring, user.id) is False
    assert _rows(stack, user.id) == []
