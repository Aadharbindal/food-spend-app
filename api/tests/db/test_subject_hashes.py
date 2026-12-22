"""`record_subject_hash` and the account's hash windows (M2c-2 spec 5.5), against the real
database as the API role: a window opens when the account records an address and closes when
the account records another one or another account records the same one."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import pytest
from tests.db_harness import MakeUser, Stack, TestUser, admin_rows, give_consent, new_test_email

from app.config import Settings
from app.db.pool import Conn
from app.db.subject_hashes import account_hashes, has_subject_hash, record_subject_hash
from app.identity import subject_hash

pytestmark = pytest.mark.db


def _windows(stack: Stack, user_id: uuid.UUID) -> list[tuple[Any, ...]]:
    """The account's windows, oldest first: (subject hash, first seen, last seen or None)."""
    return admin_rows(
        stack,
        "select subject_hash, first_seen_at, last_seen_at from public.account_subject_hashes"
        " where user_id = %s order by first_seen_at",
        (user_id,),
    )


def _record(conn: Conn, settings: Settings, user: TestUser, email: str) -> str:
    """Records `email` for `user` (one transaction, as the API runs it) and answers its hash."""
    kid, hashed = subject_hash(settings, email)
    record_subject_hash(conn, user.id, hashed, kid)
    return hashed


@pytest.fixture
def account(stack: Stack, stack_settings: Settings, make_user: MakeUser) -> TestUser:
    """A user whose profile has an empty history."""
    user = make_user()
    give_consent(stack, stack_settings, user, with_history=False)
    return user


def test_recording_opens_one_window_and_again_changes_nothing(
    stack: Stack, stack_settings: Settings, api_conn: Conn, account: TestUser
) -> None:
    x = _record(api_conn, stack_settings, account, account.email)
    first = _windows(stack, account.id)

    _record(api_conn, stack_settings, account, account.email)

    assert [(hashed, last) for hashed, _, last in first] == [(x, None)]
    assert _windows(stack, account.id) == first
    assert account_hashes(api_conn, account.id) == {x}
    assert has_subject_hash(api_conn, account.id, frozenset({x}))
    assert not has_subject_hash(api_conn, account.id, frozenset({"0" * 64}))


def test_a_new_address_closes_the_accounts_other_window_where_its_own_opens(
    stack: Stack, stack_settings: Settings, api_conn: Conn, account: TestUser
) -> None:
    x = _record(api_conn, stack_settings, account, account.email)
    y = _record(api_conn, stack_settings, account, new_test_email())

    [(old, _, closed_at), (new, opened_at, still_open)] = _windows(stack, account.id)

    assert (old, new) == (x, y)
    assert isinstance(closed_at, datetime)
    assert closed_at == opened_at
    assert still_open is None


def test_recording_an_address_closes_every_other_accounts_window_for_it(
    stack: Stack, stack_settings: Settings, api_conn: Conn, make_user: MakeUser
) -> None:
    """The address moved to another account: the former holder's window for it ends where the
    new holder's begins. The former holder's other windows are left alone."""
    users = [make_user() for _ in range(3)]
    former, bystander, holder = users
    for user in users:
        give_consent(stack, stack_settings, user, with_history=False)
    shared = new_test_email()
    _record(api_conn, stack_settings, former, shared)
    _record(api_conn, stack_settings, bystander, bystander.email)

    _record(api_conn, stack_settings, holder, shared)

    [(_, _, former_closed)] = _windows(stack, former.id)
    [(_, holder_opened, holder_open)] = _windows(stack, holder.id)
    [(_, _, bystander_open)] = _windows(stack, bystander.id)
    assert former_closed == holder_opened
    assert holder_open is None
    assert bystander_open is None


def test_an_address_held_again_opens_a_new_window(
    stack: Stack, stack_settings: Settings, api_conn: Conn, account: TestUser
) -> None:
    """x, then y, then x again: the gap belongs to whoever held x then, so the first window for
    x stays closed and a new one opens."""
    other = new_test_email()
    x = _record(api_conn, stack_settings, account, account.email)
    y = _record(api_conn, stack_settings, account, other)
    _record(api_conn, stack_settings, account, account.email)

    windows = _windows(stack, account.id)

    assert [(hashed, last is None) for hashed, _, last in windows] == [
        (x, False),
        (y, False),
        (x, True),
    ]
    assert windows[0][2] == windows[1][1]
    assert windows[1][2] == windows[2][1]
    assert account_hashes(api_conn, account.id) == {x, y}
