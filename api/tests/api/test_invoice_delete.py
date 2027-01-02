"""`DELETE /v1/invoices/{id}`: the user deletes one invoice (M2c-1 spec 7.8 and 7.11).

Orders are seeded as uploads leave them (`seed_order`: real snapshots under the user's key and
sealed fixture PDFs in the local Storage bucket). The clock and the fault hooks are the only
fakes.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.api.support import assert_error, security_event_subjects
from tests.db_harness import Stack, TestUser, admin_rows, auth_headers, connect_as_api
from tests.order_support import (
    COMBINED,
    COMBINED_OTHER_TOTALS,
    MERCHANT_ONLY,
    TOING_BILLS,
    TOING_DELIVERY,
    TOING_EMAIL,
    TOING_FEE,
    TOING_FOOD,
    SeededOrder,
    child_sums,
    children_sources,
    count_for_user,
    drop_snapshot,
    invoice_row,
    order_row,
    order_totals,
    outcome_of,
    reseal_snapshot,
    run_ingest,
    seed_merchant,
    seed_order,
    seed_order_id,
    snapshot_of_seed_order,
)
from tests.upload_support import PARSED_PDF, Uploader, created, store_of, stored_blobs, upload

from app.api import invoice_deletion
from app.api import upload as upload_flow
from app.config import Settings
from app.db.order_children import source_rank
from app.parsers.pipeline import ErrorCode, ParseOutcome
from app.parsers.sandbox import SandboxLimits
from app.storage import storage_path

pytestmark = pytest.mark.db

# The wire values, written out on purpose (not imported): stored security events and their
# readers use the names, so renaming one must fail these tests.
INVOICE_DELETED_EVENT = "invoice_deleted"
ORDER_DELETED_EVENT = "order_deleted"


def delete_invoice(client: TestClient, user: TestUser, invoice_id: uuid.UUID) -> httpx.Response:
    return client.delete(f"/v1/invoices/{invoice_id}", headers=auth_headers(user))


@pytest.fixture
def seeded(
    stack: Stack, stack_settings: Settings, api_app: FastAPI, api_client: TestClient
) -> Callable[[TestUser], SeededOrder]:
    """`seeded(user, names=...)`: the user's order from those fixtures; by default a combined
    invoice (the source) and a merchant-only one."""
    del api_client  # entered first: the store is opened by the app's lifespan

    def make(user: TestUser, names: tuple[str, ...] = (COMBINED, MERCHANT_ONLY)) -> SeededOrder:
        return seed_order(stack, stack_settings, store_of(api_app), user, names)

    return make


def invoice_ids_of(stack: Stack, user: TestUser) -> set[uuid.UUID]:
    rows = admin_rows(stack, "select id from public.invoices where user_id = %s", (user.id,))
    return {row[0] for row in rows}


def assert_rebuilt_from(stack: Stack, seeded_order: SeededOrder, source: uuid.UUID) -> None:
    order_id = seeded_order.order_id
    assert children_sources(stack, order_id) == {str(source)}
    assert order_row(stack, order_id)["completeness"] == "merchant_only"
    assert order_totals(stack, order_id) == child_sums(stack, order_id)


# --- the golden paths ----------------------------------------------------------------------


def test_delete_non_source_keeps_order_and_children(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    before = order_row(stack, order.order_id)

    r = delete_invoice(api_client, user, merchant_only)

    assert r.status_code == 204
    assert r.content == b""
    assert r.headers["cache-control"] == "no-store"
    assert invoice_ids_of(stack, user) == {combined}
    assert order_row(stack, order.order_id) == before
    assert children_sources(stack, order.order_id) == {str(combined)}
    [subject] = security_event_subjects(stack, INVOICE_DELETED_EVENT, r)
    assert subject is not None
    assert security_event_subjects(stack, ORDER_DELETED_EVENT, r) == []


def test_delete_source_rebuilds_from_next_snapshot(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids

    r = delete_invoice(api_client, user, combined)

    assert r.status_code == 204
    assert invoice_ids_of(stack, user) == {merchant_only}
    assert_rebuilt_from(stack, order, merchant_only)
    assert len(security_event_subjects(stack, INVOICE_DELETED_EVENT, r)) == 1
    assert security_event_subjects(stack, ORDER_DELETED_EVENT, r) == []


def test_delete_source_rebuilds_from_held_pdf_without_snapshot(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    drop_snapshot(stack, merchant_only)

    r = delete_invoice(api_client, user, combined)

    assert r.status_code == 204
    assert invoice_ids_of(stack, user) == {merchant_only}
    assert_rebuilt_from(stack, order, merchant_only)
    assert len(security_event_subjects(stack, INVOICE_DELETED_EVENT, r)) == 1


def test_delete_source_without_rebuildable_invoice_deletes_order(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    """No snapshot, and the PDF's 30 days are over (backdated: the clock stays, so the test
    user's token does too)."""
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    drop_snapshot(stack, merchant_only)
    admin_rows(
        stack,
        "update public.invoices set pdf_expires_at = now() - interval '1 day'"
        " where id = %s returning id",
        (merchant_only,),
    )

    r = delete_invoice(api_client, user, combined)

    assert r.status_code == 204
    assert count_for_user(stack, "orders", user) == 0
    assert invoice_ids_of(stack, user) == set()
    # Both invoices' blobs went with the order.
    assert stored_blobs(stack, user) == []
    assert len(security_event_subjects(stack, INVOICE_DELETED_EVENT, r)) == 1
    assert len(security_event_subjects(stack, ORDER_DELETED_EVENT, r)) == 1


def test_a_next_source_whose_blob_is_gone_is_skipped(
    stack: Stack,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    seeded: Callable[..., SeededOrder],
) -> None:
    """A held PDF missing from Storage cannot rebuild the order: with nothing else, it goes."""
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    drop_snapshot(stack, merchant_only)
    [path] = [p for p in stored_blobs(stack, user) if str(merchant_only) in p]
    store_of(api_app).delete(path)

    r = delete_invoice(api_client, user, combined)

    assert r.status_code == 204
    assert count_for_user(stack, "orders", user) == 0


def test_delete_source_of_corrected_order_rebuilds_and_keeps_audit(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    correction = api_client.patch(
        f"/v1/orders/{order.order_id}",
        json={"merchant_name_raw": "Mine"},
        headers=auth_headers(user),
    )
    assert correction.status_code == 200

    r = delete_invoice(api_client, user, combined)

    assert r.status_code == 204
    row = order_row(stack, order.order_id)
    assert row["corrected_at"] is None
    assert row["merchant_name_raw"] == seed_merchant().name_raw
    assert_rebuilt_from(stack, order, merchant_only)
    assert count_for_user(stack, "order_corrections", user) == 1


def test_removed_invoice_blob_is_deleted_after_commit(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    assert len(stored_blobs(stack, user)) == 2

    assert delete_invoice(api_client, user, merchant_only).status_code == 204

    [kept] = stored_blobs(stack, user)
    assert str(combined) in kept


# --- refusals ------------------------------------------------------------------------------


def test_processing_invoice_is_409_invoice_processing(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    invoice_id = invoice_row(stack, user)

    assert_error(delete_invoice(api_client, user, invoice_id), 409, "invoice_processing")
    assert invoice_ids_of(stack, user) == {invoice_id}


def test_delete_another_users_invoice_is_404(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    owner, stranger = uploader(), uploader()
    order = seeded(owner)
    combined, _ = order.invoice_ids

    foreign = delete_invoice(api_client, stranger, combined)
    missing = delete_invoice(api_client, owner, uuid.uuid4())

    assert_error(foreign, 404, "not_found")
    assert_error(missing, 404, "not_found")
    assert foreign.json()["error"]["message"] == missing.json()["error"]["message"]
    assert invoice_ids_of(stack, owner) == set(order.invoice_ids)
    assert security_event_subjects(stack, INVOICE_DELETED_EVENT, foreign) == []


def test_parse_queue_full_is_429_and_changes_nothing(
    stack: Stack,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    seeded: Callable[..., SeededOrder],
) -> None:
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    drop_snapshot(stack, merchant_only)
    gate = api_app.state.upload_gate
    taken = 0
    while gate.try_enter():
        taken += 1
    try:
        r = delete_invoice(api_client, user, combined)
    finally:
        for _ in range(taken):
            gate.leave()

    assert_error(r, 429, "rate_limited")
    assert invoice_ids_of(stack, user) == set(order.invoice_ids)


def test_a_parse_that_may_pass_is_500_and_never_deletes_the_order(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    seeded: Callable[..., SeededOrder],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    drop_snapshot(stack, merchant_only)

    def timed_out(_pdf: bytes, _limits: SandboxLimits) -> ParseOutcome:
        return ParseOutcome.failed(ErrorCode.PDF_UNPROCESSABLE)

    monkeypatch.setattr(upload_flow, "parse_pdf_sandboxed", timed_out)

    assert_error(delete_invoice(api_client, user, combined), 500, "internal_error")
    assert invoice_ids_of(stack, user) == set(order.invoice_ids)
    assert children_sources(stack, order.order_id) == {str(combined)}


# --- races ---------------------------------------------------------------------------------


@pytest.mark.parametrize(("changes", "status"), [(1, 204), (2, 409)])
def test_order_changed_before_apply_retries_once_then_409(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    seeded: Callable[..., SeededOrder],
    monkeypatch: pytest.MonkeyPatch,
    changes: int,
    status: int,
) -> None:
    """Between the plan and its apply, an upload adds one more invoice to the order."""
    user = uploader()
    order = seeded(user)
    _, merchant_only = order.invoice_ids
    added: list[uuid.UUID] = []

    def another_upload(point: str) -> None:
        assert point == "before_apply"
        if len(added) == changes:
            return
        invoice_id = invoice_row(stack, user)
        outcome = outcome_of(MERCHANT_ONLY, seed_merchant(), seed_order_id())
        with connect_as_api(stack) as conn:
            run_ingest(conn, user, invoice_id, outcome, order.key)
        added.append(invoice_id)

    monkeypatch.setattr(invoice_deletion, "inject_fault", another_upload)

    r = delete_invoice(api_client, user, merchant_only)

    if status == 204:
        assert r.status_code == 204
        assert merchant_only not in invoice_ids_of(stack, user)
    else:
        assert_error(r, 409, "invoice_processing")
        assert merchant_only in invoice_ids_of(stack, user)
        assert security_event_subjects(stack, INVOICE_DELETED_EVENT, r) == []
    assert set(added) <= invoice_ids_of(stack, user)


def test_failed_invoice_reclaimed_before_apply_is_409(
    stack: Stack, api_client: TestClient, uploader: Uploader, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pre-flight F6: an orderless failed invoice that an upload claims again between the plan
    and its apply is not deleted under the live upload."""
    user = uploader()
    invoice_id = invoice_row(stack, user, status="failed")

    def reclaim(_point: str) -> None:
        admin_rows(
            stack,
            "update public.invoices set status = 'processing', error_code = null,"
            " uploaded_at = now() where id = %s returning id",
            (invoice_id,),
        )

    monkeypatch.setattr(invoice_deletion, "inject_fault", reclaim)

    assert_error(delete_invoice(api_client, user, invoice_id), 409, "invoice_processing")
    assert invoice_ids_of(stack, user) == {invoice_id}


def test_duplicate_upload_racing_invoice_delete_answers_409(
    stack: Stack, api_client: TestClient, uploader: Uploader, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The duplicate's claim found the row; it is deleted before the stored result is read."""
    user = uploader()
    first = created(api_client, user)

    def deleted_meanwhile(point: str) -> None:
        if point == "stored_result":
            admin_rows(
                stack,
                "delete from public.orders where id = %s returning id",
                (first["order_id"],),
            )

    monkeypatch.setattr(upload_flow, "inject_fault", deleted_meanwhile)

    assert_error(upload(api_client, user, PARSED_PDF), 409, "upload_in_progress")


def test_seeded_pdf_paths_are_the_invoices_own(
    stack: Stack, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    """The helper's own check: each seeded invoice names the blob put at its path."""
    user = uploader()
    order = seeded(user)
    rows = admin_rows(
        stack,
        "select id, storage_path, uploaded_at from public.invoices where user_id = %s",
        (user.id,),
    )
    assert {path for (_, path, _) in rows} == set(stored_blobs(stack, user))
    assert all(path == storage_path(user.id, i, at) for (i, path, at) in rows)
    assert {i for (i, _, _) in rows} == set(order.invoice_ids)


# --- fix round 1 -------------------------------------------------------------------------------


def review_of(stack: Stack, invoice_id: uuid.UUID) -> tuple[str, list[str], float]:
    [(status, reasons, confidence)] = admin_rows(
        stack,
        "select status::text, review_reasons::text[], confidence from public.invoices"
        " where id = %s",
        (invoice_id,),
    )
    return status, reasons, confidence


def test_rebuild_from_a_flagged_invoice_clears_its_flag_and_rechecks_the_others(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    """A is the combined source, B a combined invoice that disagrees with A (flagged), C a
    merchant-only one that agrees with A. Deleting A rebuilds from B (the M2b ranking): B is
    no longer flagged, C is flagged against B, and a later parsed upload is still checked."""
    user = uploader()
    order = seeded(user, (COMBINED, COMBINED_OTHER_TOTALS, MERCHANT_ONLY))
    a, b, c = order.invoice_ids
    # B's snapshot prints the seeded order's ID, so B can rebuild it.
    reseal_snapshot(stack, user, b, order.key, snapshot_of_seed_order(COMBINED_OTHER_TOTALS))
    assert review_of(stack, b)[:2] == ("needs_review", ["conflicting_invoice"])
    assert review_of(stack, c)[:2] == ("parsed", [])

    assert delete_invoice(api_client, user, a).status_code == 204

    assert children_sources(stack, order.order_id) == {str(b)}
    fresh = outcome_of(COMBINED_OTHER_TOTALS, seed_merchant(), seed_order_id()).invoice
    assert fresh is not None
    assert review_of(stack, b) == ("parsed", [], fresh.confidence)
    status, reasons, confidence = review_of(stack, c)
    assert (status, reasons) == ("needs_review", ["conflicting_invoice"])
    assert confidence < fresh.confidence
    later = invoice_row(stack, user)
    outcome = outcome_of(COMBINED, seed_merchant(), seed_order_id())
    with connect_as_api(stack) as conn:
        result = run_ingest(conn, user, later, outcome, order.key)
    assert result.review_reasons == ["conflicting_invoice"]
    assert children_sources(stack, order.order_id) == {str(b)}


def test_delete_last_invoice_of_an_order_without_children_deletes_the_order(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    """Controller ruling (M1): an order whose last invoice goes is not left empty."""
    user = uploader()
    order = seeded(user, (MERCHANT_ONLY,))
    [only] = order.invoice_ids
    for table in ("order_items", "order_charges"):
        admin_rows(
            stack,
            f"delete from public.{table} where order_id = %s returning id",  # noqa: S608
            (order.order_id,),
        )

    r = delete_invoice(api_client, user, only)

    assert r.status_code == 204
    assert count_for_user(stack, "orders", user) == 0
    assert stored_blobs(stack, user) == []
    assert len(security_event_subjects(stack, INVOICE_DELETED_EVENT, r)) == 1
    assert len(security_event_subjects(stack, ORDER_DELETED_EVENT, r)) == 1


def test_a_candidate_of_another_order_is_skipped_for_the_next(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    """The second combined invoice ranks first, but its snapshot and PDF print the combined
    fixture's own order ID: it is skipped, and the merchant-only invoice rebuilds the order."""
    user = uploader()
    order = seeded(user, (COMBINED, COMBINED, MERCHANT_ONLY))
    first, second, merchant_only = order.invoice_ids
    assert source_rank("combined", "parsed") > source_rank("merchant_only", "parsed")

    assert delete_invoice(api_client, user, first).status_code == 204

    assert invoice_ids_of(stack, user) == {second, merchant_only}
    assert_rebuilt_from(stack, order, merchant_only)


def test_a_snapshot_of_another_order_falls_back_to_the_held_pdf(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    other_order = outcome_of(COMBINED, None, "1234567890")
    assert other_order.snapshot is not None
    reseal_snapshot(stack, user, merchant_only, order.key, other_order.snapshot.to_json().encode())

    assert delete_invoice(api_client, user, combined).status_code == 204

    assert invoice_ids_of(stack, user) == {merchant_only}
    assert_rebuilt_from(stack, order, merchant_only)


@pytest.mark.parametrize(
    "snapshot",
    [
        pytest.param(b"not a snapshot", id="unknown_format"),
        pytest.param(b'{"schema_version": 1, "producer": null, "pages": []}', id="parse_fails"),
    ],
)
def test_a_snapshot_that_fails_to_replay_is_500_and_changes_nothing(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    seeded: Callable[..., SeededOrder],
    snapshot: bytes,
) -> None:
    """A parser regression must never make a source delete drop the order (review M4)."""
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    reseal_snapshot(stack, user, merchant_only, order.key, snapshot)

    assert_error(delete_invoice(api_client, user, combined), 500, "internal_error")

    assert invoice_ids_of(stack, user) == set(order.invoice_ids)
    assert children_sources(stack, order.order_id) == {str(combined)}


# --- an order billed in several PDFs ------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "completeness"),
    [(TOING_FOOD, "fees_only"), (TOING_DELIVERY, "merchant_only"), (TOING_FEE, "complete")],
)
def test_deleting_one_bill_takes_only_its_part_out(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    seeded: Callable[..., SeededOrder],
    name: str,
    completeness: str,
) -> None:
    user = uploader()
    order = seeded(user, TOING_BILLS)
    bills = dict(zip(TOING_BILLS, order.invoice_ids, strict=True))
    deleted = bills.pop(name)

    assert delete_invoice(api_client, user, deleted).status_code == 204

    row = order_row(stack, order.order_id)
    assert children_sources(stack, order.order_id) == {str(bill) for bill in bills.values()}
    assert order_totals(stack, order.order_id) == child_sums(stack, order.order_id)
    assert (row["completeness"], row["brand"]) == (completeness, "toing")
    merchant = (row["merchant_id"], row["merchant_name_raw"], row["merchant_city"])
    if name == TOING_FOOD:
        assert merchant == (None, None, None)
    else:
        assert None not in merchant


def test_the_order_goes_with_its_last_bill(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    user = uploader()
    order = seeded(user, TOING_BILLS)
    for left, bill in zip((1, 1, 0), order.invoice_ids, strict=True):
        assert delete_invoice(api_client, user, bill).status_code == 204
        assert count_for_user(stack, "orders", user) == left
    assert count_for_user(stack, "invoices", user) == 0


def test_a_deleted_bill_is_replaced_by_another_copy_of_it(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    """The food bill's lines, which the user corrected, stay corrected."""
    user = uploader()
    order = seeded(user, (TOING_FOOD, TOING_DELIVERY, TOING_DELIVERY))
    food, delivery, copy = order.invoice_ids
    admin_rows(
        stack,
        "update public.orders set corrected_at = now() where id = %s returning id",
        (order.order_id,),
    )
    before = order_row(stack, order.order_id)

    assert delete_invoice(api_client, user, delivery).status_code == 204

    assert order_row(stack, order.order_id) == before
    assert children_sources(stack, order.order_id) == {str(food), str(copy)}


@pytest.mark.parametrize("email_at", [0, 3])
def test_deleting_the_email_brings_every_bill_back(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    seeded: Callable[..., SeededOrder],
    email_at: int,
) -> None:
    bills_only = uploader()
    expected = order_row(stack, seeded(bills_only, TOING_BILLS).order_id)
    user = uploader()
    names = [*TOING_BILLS]
    names.insert(email_at, TOING_EMAIL)
    order = seeded(user, tuple(names))
    bills = list(order.invoice_ids)
    email = bills.pop(email_at)
    assert children_sources(stack, order.order_id) == {str(email)}

    assert delete_invoice(api_client, user, email).status_code == 204

    row = order_row(stack, order.order_id)
    assert children_sources(stack, order.order_id) == {str(bill) for bill in bills}
    assert order_totals(stack, order.order_id) == child_sums(stack, order.order_id)
    for field in ("grand_total", "completeness", "brand", "merchant_id", "merchant_city"):
        assert row[field] == expected[field], field


def test_without_the_food_bill_the_fees_are_left(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    user = uploader()
    order = seeded(user, (TOING_EMAIL, TOING_DELIVERY))
    email, delivery = order.invoice_ids
    assert delete_invoice(api_client, user, email).status_code == 204
    assert children_sources(stack, order.order_id) == {str(delivery)}
    assert order_row(stack, order.order_id)["completeness"] == "fees_only"


def test_deleting_one_of_two_emails_or_a_bill_changes_nothing(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    user = uploader()
    order = seeded(user, (TOING_EMAIL, TOING_EMAIL, *TOING_BILLS))
    first, second, food, *_ = order.invoice_ids
    total = order_row(stack, order.order_id)["grand_total"]
    for deleted in (food, first):
        assert delete_invoice(api_client, user, deleted).status_code == 204
        assert order_row(stack, order.order_id)["grand_total"] == total
    assert children_sources(stack, order.order_id) == {str(second)}


def test_an_order_with_only_its_email_goes_with_it(
    stack: Stack, api_client: TestClient, uploader: Uploader, seeded: Callable[..., SeededOrder]
) -> None:
    user = uploader()
    order = seeded(user, (TOING_EMAIL,))
    assert delete_invoice(api_client, user, order.invoice_ids[0]).status_code == 204
    assert count_for_user(stack, "orders", user) == 0
