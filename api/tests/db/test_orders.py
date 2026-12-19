"""`read_order`: one of the user's orders with its lines, read as the user (row-level security
applies on top of the `user_id` predicate)."""

from __future__ import annotations

import uuid
from collections.abc import Callable

import pytest
from tests.db_harness import Stack
from tests.order_support import (
    COMBINED,
    charges_of,
    ingested_order,
    items_of,
    new_order_id,
    order_row,
    outcome_of,
)
from tests.upload_support import Uploader

from app.db.orders import read_order
from app.db.pool import Conn
from app.parsers.models import ChargeKind, LineKind, Merchant

pytestmark = pytest.mark.db


def test_read_order_answers_the_order_with_its_lines(
    stack: Stack, api_conn: Conn, uploader: Uploader, printed_merchant: Callable[[], Merchant]
) -> None:
    user = uploader()
    outcome = outcome_of(COMBINED, printed_merchant(), new_order_id())
    order_id, _ = ingested_order(stack, api_conn, user, outcome)

    order = read_order(api_conn, user.caller(), order_id)

    assert order is not None
    stored = order_row(stack, order_id)
    assert (order.id, order.grand_total, order.corrected_at) == (
        order_id,
        stored["grand_total"],
        None,
    )
    assert [str(item.id) for item in order.items] == [i["id"] for i in items_of(stack, order_id)]
    assert {str(charge.id) for charge in order.charges} == {
        c["id"] for c in charges_of(stack, order_id)
    }
    # The kinds are the parser's enums, not the rows' text.
    assert [type(item.line_kind) for item in order.items] == [LineKind]
    assert {type(charge.kind) for charge in order.charges} == {ChargeKind}


def test_read_order_of_another_user_or_none_is_none(
    stack: Stack, api_conn: Conn, uploader: Uploader, printed_merchant: Callable[[], Merchant]
) -> None:
    owner, stranger = uploader(), uploader()
    outcome = outcome_of(COMBINED, printed_merchant(), new_order_id())
    order_id, _ = ingested_order(stack, api_conn, owner, outcome)

    assert read_order(api_conn, stranger.caller(), order_id) is None
    assert read_order(api_conn, owner.caller(), uuid.uuid4()) is None
