"""`app.db.reparse.apply_reparse` against the real database as the API role: ruling F16(b).
The new source and the comparable peers must fit the order; any other invoice (one whose new
parse needs review) only has to name the order's ID. Parses are made directly here, so a parse
with missing fields is easy to build; the job's own tests use real snapshots and PDFs.
"""

from __future__ import annotations

import uuid

import pytest
from tests.db_harness import Stack, connect_as_api
from tests.order_support import (
    COMBINED,
    MERCHANT_ONLY,
    SeededOrder,
    children_sources,
    invoice_state,
    outcome_of,
    seed_merchant,
    seed_order,
    seed_order_id,
)
from tests.upload_support import Uploader

from app.config import Settings
from app.db.order_children import OrderPart
from app.db.pool import read_committed_transaction
from app.db.rebuild import read_order_state
from app.db.reparse import Reparsed, ReparseResult, apply_reparse
from app.parsers.models import ParsedInvoice, ReviewReason
from app.storage import InvoiceStore

pytestmark = pytest.mark.db


def parsed(name: str, order_id: str, **changes: object) -> ParsedInvoice:
    invoice = outcome_of(name, seed_merchant(), order_id, **changes).invoice
    assert invoice is not None
    return invoice


def needs_review_without_date(order_id: str) -> ParsedInvoice:
    """A new parse that lost the order's date: needs review, not comparable, no order facts."""
    return parsed(
        MERCHANT_ONLY,
        order_id,
        ordered_at=None,
        ordered_at_precision=None,
        review_reasons=[ReviewReason.MISSING_FIELD],
    )


def apply(stack: Stack, order: SeededOrder, user_id: uuid.UUID, other: ParsedInvoice) -> str:
    """Applies a fitting combined source and `other` for the merchant-only invoice."""
    combined, merchant_only = order.invoice_ids
    source = parsed(COMBINED, seed_order_id())
    with connect_as_api(stack) as conn:
        state = read_order_state(conn, user_id, order.order_id)
        assert state is not None
        with read_committed_transaction(conn):
            result = apply_reparse(
                conn,
                user_id=user_id,
                state=state,
                parses=[
                    Reparsed(combined, OrderPart.MAIN, source),
                    Reparsed(merchant_only, OrderPart.MAIN, other),
                ],
                key=order.key,
            )
    return result.value


def test_a_needs_review_parse_of_another_order_is_no_fit(
    stack: Stack, stack_settings: Settings, store: InvoiceStore, uploader: Uploader
) -> None:
    user = uploader()
    order = seed_order(stack, stack_settings, store, user)
    _, merchant_only = order.invoice_ids
    before = invoice_state(stack, merchant_only)

    result = apply(stack, order, user.id, needs_review_without_date("9999999999"))

    assert result == ReparseResult.NO_FIT.value
    assert invoice_state(stack, merchant_only) == before


def test_a_needs_review_parse_of_the_order_with_missing_fields_is_reparsed(
    stack: Stack, stack_settings: Settings, store: InvoiceStore, uploader: Uploader
) -> None:
    user = uploader()
    order = seed_order(stack, stack_settings, store, user)
    combined, merchant_only = order.invoice_ids

    result = apply(stack, order, user.id, needs_review_without_date(seed_order_id()))

    assert result == ReparseResult.REPARSED.value
    row = invoice_state(stack, merchant_only)
    assert (row["status"], row["review_reasons"]) == ("needs_review", ["missing_field"])
    assert children_sources(stack, order.order_id) == {str(combined)}
