"""`app.db.rebuild` (M2c-1 spec 7.8 and 7.11) and the order delete it shares with
`app.db.item_deletion`, against the real database as the API role.

Orders are seeded the way uploads leave them (`seed_order`): real snapshots under the user's own
key, and sealed fixture PDFs in the local Storage bucket.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from tests.db_harness import Stack, TestUser, admin_rows
from tests.order_support import (
    COMBINED,
    COMBINED_NEEDS_REVIEW,
    MERCHANT_ONLY,
    child_sums,
    children_sources,
    invoice_row,
    order_row,
    order_totals,
    outcome_of,
    seed_merchant,
    seed_order,
    seed_order_id,
)
from tests.upload_support import Uploader

from app.config import Settings
from app.db.corrections import OrderChanges, correct_order
from app.db.errors import InvoiceProcessing, NotFound
from app.db.item_deletion import delete_locked_order, plan_invoice_deletion
from app.db.order_children import OrderPart
from app.db.pool import Conn, read_committed_transaction
from app.db.profiles import lock_live_profile
from app.db.rebuild import (
    Candidate,
    NextSource,
    OrderState,
    fits_order,
    read_order_state,
    rebuild_candidates,
    rebuild_order,
    replay_snapshot,
)
from app.parsers.models import FileKind
from app.storage import InvoiceStore

pytestmark = pytest.mark.db


def state_of(conn: Conn, user: TestUser, order_id: uuid.UUID) -> OrderState:
    state = read_order_state(conn, user.id, order_id)
    assert state is not None
    return state


def now() -> datetime:
    return datetime.now(UTC)


# --- candidates ----------------------------------------------------------------------------


def test_candidates_rank_combined_then_parsed_then_earliest(
    stack: Stack,
    stack_settings: Settings,
    store: InvoiceStore,
    uploader: Uploader,
    api_conn: Conn,
) -> None:
    user = uploader()
    names = (MERCHANT_ONLY, COMBINED_NEEDS_REVIEW, MERCHANT_ONLY, COMBINED)
    seeded = seed_order(stack, stack_settings, store, user, names)
    first_mo, combined_review, second_mo, combined = seeded.invoice_ids
    state = state_of(api_conn, user, seeded.order_id)

    candidates = rebuild_candidates(api_conn, user.id, state, uuid.uuid4(), now())

    assert [c.invoice_id for c in candidates] == [combined, combined_review, first_mo, second_mo]
    assert all(c.pdf_path is not None for c in candidates)
    # Only the needs-review parse is out of the conflict check.
    assert [c.comparable for c in candidates] == [True, False, True, True]
    # Excluding one leaves the others in the same order.
    without = rebuild_candidates(api_conn, user.id, state, combined, now())
    assert [c.invoice_id for c in without] == [combined_review, first_mo, second_mo]
    # Excluding none lists them all (the re-parse's use).
    assert rebuild_candidates(api_conn, user.id, state, None, now()) == candidates


def test_candidates_skip_invoices_with_neither_snapshot_nor_held_pdf(
    stack: Stack,
    stack_settings: Settings,
    store: InvoiceStore,
    uploader: Uploader,
    api_conn: Conn,
) -> None:
    user = uploader()
    seeded = seed_order(stack, stack_settings, store, user)
    combined, merchant_only = seeded.invoice_ids
    state = state_of(api_conn, user, seeded.order_id)
    [candidate] = rebuild_candidates(api_conn, user.id, state, combined, now())
    assert candidate.invoice_id == merchant_only and candidate.has_snapshot

    admin_rows(
        stack,
        "delete from public.invoice_snapshots where invoice_id = %s returning invoice_id",
        (merchant_only,),
    )
    [pdf_only] = rebuild_candidates(api_conn, user.id, state, combined, now())
    assert pdf_only == Candidate(
        merchant_only,
        has_snapshot=False,
        pdf_path=pdf_only.pdf_path,
        comparable=True,
        part=OrderPart.MAIN,
        file_kind=FileKind.PDF,
    )
    assert pdf_only.pdf_path is not None

    # The PDF's retention ended: nothing can rebuild the order any more.
    assert rebuild_candidates(api_conn, user.id, state, combined, now() + timedelta(days=31)) == []


# --- replay and rebuild --------------------------------------------------------------------


def test_replay_snapshot_gives_the_ingested_invoice(
    stack: Stack,
    stack_settings: Settings,
    store: InvoiceStore,
    uploader: Uploader,
    api_conn: Conn,
) -> None:
    user = uploader()
    seeded = seed_order(stack, stack_settings, store, user)
    _, merchant_only = seeded.invoice_ids
    ingested = outcome_of(MERCHANT_ONLY, seed_merchant(), seed_order_id()).invoice
    assert ingested is not None

    replayed = replay_snapshot(api_conn, user.id, merchant_only, seeded.key)

    assert replayed is not None
    without_confidence = {"confidence"}
    assert replayed.model_dump(exclude=without_confidence) == ingested.model_dump(
        exclude=without_confidence
    )
    assert fits_order(replayed, state_of(api_conn, user, seeded.order_id), OrderPart.MAIN)
    # A snapshot that is gone replays to nothing.
    assert replay_snapshot(api_conn, user.id, uuid.uuid4(), seeded.key) is None


def test_rebuild_order_clears_corrected_at_and_takes_every_field(
    stack: Stack,
    stack_settings: Settings,
    store: InvoiceStore,
    uploader: Uploader,
    api_conn: Conn,
) -> None:
    user = uploader()
    seeded = seed_order(stack, stack_settings, store, user)
    combined, merchant_only = seeded.invoice_ids
    order_id = seeded.order_id
    correct_order(
        api_conn,
        user_id=user.id,
        order_id=order_id,
        changes=OrderChanges(order={"merchant_name_raw": "Mine"}),
        now=now(),
    )
    assert order_row(stack, order_id)["corrected_at"] is not None
    invoice = replay_snapshot(api_conn, user.id, merchant_only, seeded.key)
    assert invoice is not None and invoice.merchant is not None
    state = state_of(api_conn, user, order_id)

    with read_committed_transaction(api_conn):
        lock_live_profile(api_conn, user.id)
        rebuild_order(
            api_conn,
            user_id=user.id,
            state=state,
            source=NextSource(merchant_only, invoice, peers=()),
        )

    order = order_row(stack, order_id)
    assert order["corrected_at"] is None
    assert order["merchant_name_raw"] == invoice.merchant.name_raw
    assert order["completeness"] == "merchant_only"
    assert children_sources(stack, order_id) == {str(merchant_only)}
    assert order_totals(stack, order_id) == child_sums(stack, order_id)
    assert str(combined) not in children_sources(stack, order_id)


def test_rebuild_order_refuses_an_invoice_of_another_order(
    stack: Stack,
    stack_settings: Settings,
    store: InvoiceStore,
    uploader: Uploader,
    api_conn: Conn,
) -> None:
    user = uploader()
    seeded = seed_order(stack, stack_settings, store, user)
    _, merchant_only = seeded.invoice_ids
    other = outcome_of(MERCHANT_ONLY, seed_merchant(), "1234567890").invoice
    assert other is not None
    state = state_of(api_conn, user, seeded.order_id)
    assert not fits_order(other, state, OrderPart.MAIN)

    with pytest.raises(ValueError), read_committed_transaction(api_conn):
        rebuild_order(
            api_conn,
            user_id=user.id,
            state=state,
            source=NextSource(merchant_only, other, peers=()),
        )


# --- the shared order delete ---------------------------------------------------------------


def test_delete_locked_order_of_a_missing_order_is_not_found_and_records_nothing(
    stack: Stack, uploader: Uploader, api_conn: Conn
) -> None:
    user = uploader()
    request_id = f"test-{uuid.uuid4()}"

    with pytest.raises(NotFound), read_committed_transaction(api_conn):
        delete_locked_order(
            api_conn, user_id=user.id, order_id=uuid.uuid4(), subject="s", request_id=request_id
        )

    events = admin_rows(
        stack, "select id from public.security_events where request_id = %s", (request_id,)
    )
    assert events == []


# --- fix round 1 -------------------------------------------------------------------------------


def test_plan_refuses_an_invoice_being_processed(
    stack: Stack, uploader: Uploader, api_conn: Conn
) -> None:
    user = uploader()
    invoice_id = invoice_row(stack, user)

    with pytest.raises(InvoiceProcessing):
        plan_invoice_deletion(api_conn, user.id, invoice_id)
    with pytest.raises(NotFound):
        plan_invoice_deletion(api_conn, user.id, uuid.uuid4())


def test_rebuild_from_a_source_without_merchant_clears_the_merchant(
    stack: Stack,
    stack_settings: Settings,
    store: InvoiceStore,
    uploader: Uploader,
    api_conn: Conn,
) -> None:
    """A rebuild takes every field from its new source, a missing merchant too (ingest, by
    contrast, keeps the known merchant)."""
    user = uploader()
    seeded = seed_order(stack, stack_settings, store, user)
    _, merchant_only = seeded.invoice_ids
    assert order_row(stack, seeded.order_id)["merchant_id"] is not None
    replayed = replay_snapshot(api_conn, user.id, merchant_only, seeded.key)
    assert replayed is not None
    without_merchant = replayed.model_copy(update={"merchant": None})
    state = state_of(api_conn, user, seeded.order_id)

    with read_committed_transaction(api_conn):
        lock_live_profile(api_conn, user.id)
        rebuild_order(
            api_conn,
            user_id=user.id,
            state=state,
            source=NextSource(merchant_only, without_merchant, peers=()),
        )

    order = order_row(stack, seeded.order_id)
    assert (order["merchant_id"], order["merchant_name_raw"]) == (None, None)
    assert order["merchant_city"] is None
