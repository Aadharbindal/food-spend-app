"""`app.db.inbound_addresses`: one address an account, found by its word."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from tests.db_harness import Stack, TestUser, admin_rows, tombstone
from tests.upload_support import Uploader

from app.db import inbound_addresses as addresses
from app.db.pool import Conn, read_committed_transaction
from app.db.profiles import Tombstoned

pytestmark = pytest.mark.db

NOW = datetime(2027, 1, 2, 12, tzinfo=UTC)
LINK = "https://mail.google.com/mail/vf-made-up"
NOTICE = "test"


def give(conn: Conn, user: TestUser, word: str, now: datetime = NOW) -> None:
    with read_committed_transaction(conn):
        addresses.replace_address(conn, user.id, word, now)


def test_a_new_word_takes_the_place_of_the_old(
    stack: Stack, api_conn: Conn, uploader: Uploader
) -> None:
    user = uploader()
    give(api_conn, user, f"first-{user.id}")
    addresses.note_order(api_conn, user.id, NOW)
    give(api_conn, user, f"second-{user.id}", NOW + timedelta(hours=1))
    assert addresses.account_of_word(api_conn, f"first-{user.id}", NOTICE) is None
    found = addresses.account_of_word(api_conn, f"second-{user.id}", NOTICE)
    assert found == addresses.InboundAccount(user.id, consented=True)
    address = addresses.read_address(api_conn, user.id, NOW)
    assert address == addresses.InboundAddress(NOW + timedelta(hours=1), None, None)
    [(stored,)] = admin_rows(
        stack,
        "select to_jsonb(a)::text from public.inbound_addresses a where user_id = %s",
        (user.id,),
    )
    assert "second" not in stored


def test_an_account_that_did_not_accept_the_notice_is_told_apart(
    api_conn: Conn, uploader: Uploader
) -> None:
    user = uploader()
    give(api_conn, user, str(user.id))
    found = addresses.account_of_word(api_conn, str(user.id), "a later notice")
    assert found == addresses.InboundAccount(user.id, consented=False)


def test_an_account_being_deleted_has_no_address(
    stack: Stack, api_conn: Conn, uploader: Uploader
) -> None:
    user = uploader()
    give(api_conn, user, str(user.id))
    tombstone(stack, user)
    assert addresses.account_of_word(api_conn, str(user.id), NOTICE) is None
    with pytest.raises(Tombstoned):
        give(api_conn, user, "another")


def test_a_link_to_confirm_is_shown_for_a_day(api_conn: Conn, uploader: Uploader) -> None:
    user = uploader()
    give(api_conn, user, str(user.id))
    addresses.keep_confirm_link(api_conn, user.id, LINK, NOW)
    day = addresses.CONFIRM_LINK_KEPT

    def shown(now: datetime) -> str | None:
        address = addresses.read_address(api_conn, user.id, now)
        assert address is not None
        return address.confirm_url

    assert shown(NOW + day - timedelta(seconds=1)) == LINK
    assert shown(NOW + day) is None
    addresses.clear_expired_confirm_links(api_conn, NOW + day - timedelta(seconds=1))
    assert shown(NOW) == LINK
    assert addresses.count_expired_confirm_links(api_conn, NOW + day) >= 1
    assert addresses.clear_expired_confirm_links(api_conn, NOW + day) >= 1
    assert shown(NOW) is None


def test_an_order_ends_the_wait_for_the_link(api_conn: Conn, uploader: Uploader) -> None:
    user = uploader()
    give(api_conn, user, str(user.id))
    addresses.keep_confirm_link(api_conn, user.id, LINK, NOW)
    addresses.note_order(api_conn, user.id, NOW)
    address = addresses.read_address(api_conn, user.id, NOW)
    assert address == addresses.InboundAddress(NOW, NOW, None)


def test_removing_an_address_twice_is_fine(api_conn: Conn, uploader: Uploader) -> None:
    user = uploader()
    give(api_conn, user, str(user.id))
    assert addresses.remove_address(api_conn, user.id)
    assert not addresses.remove_address(api_conn, user.id)
    assert addresses.read_address(api_conn, user.id, NOW) is None
