"""`PATCH /v1/orders/{id}`: the user corrects their order (M2c-1 spec 7.4).

Orders are made by ingesting the synthetic fixtures straight into the local database (test
setup, `tests/order_support.py`); the race test uploads through the API instead. The clock and
the upload's parse and fault hooks are the only fakes.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import fields
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from tests.api.support import assert_error
from tests.db_harness import (
    LOCK_WAIT_SECONDS,
    MakeUser,
    Stack,
    TestUser,
    admin_rows,
    auth_headers,
    tombstone,
    wait_until_blocked_on_a_lock,
)
from tests.fake_clock import FakeClock, frozen_now
from tests.order_support import (
    COMBINED,
    MERCHANT_ONLY,
    charges_of,
    child_sums,
    children_sources,
    count_for_user,
    ingested_order,
    items_of,
    new_order_id,
    order_row,
    order_totals,
    outcome_of,
)
from tests.upload_support import Uploader, other_bytes, upload

from app.api import upload as flow
from app.api.routers.orders import (
    MAX_LINES_PER_PATCH,
    ChargeOut,
    ChargePatch,
    ItemOut,
    ItemPatch,
    OrderOut,
    OrderPatch,
)
from app.db.corrections import CHARGE_FIELDS, ITEM_FIELDS, MAX_AMOUNT_PAISE, ORDER_FIELDS
from app.db.orders import ChargeView, ItemView, OrderView
from app.db.pool import Conn
from app.db.rate_limit import BUCKETS
from app.parsers.models import Merchant
from app.parsers.pipeline import ParseOutcome

ParseStub = Callable[[Callable[[bytes], ParseOutcome]], None]


def order_url(order_id: uuid.UUID | str) -> str:
    return f"/v1/orders/{order_id}"


def patch_order(
    client: TestClient, user: TestUser, order_id: uuid.UUID | str, body: dict[str, Any]
) -> httpx.Response:
    return client.patch(order_url(order_id), json=body, headers=auth_headers(user))


def corrections_of(stack: Stack, user: TestUser) -> int:
    return count_for_user(stack, "order_corrections", user)


@pytest.fixture
def make_order(
    stack: Stack, api_conn: Conn, printed_merchant: Callable[[], Merchant]
) -> Callable[[TestUser], uuid.UUID]:
    """`make_order(user)`: a new order of the user, as ingesting the combined fixture leaves it
    (one item, a discount, a fee and its taxes)."""

    def make(user: TestUser) -> uuid.UUID:
        outcome = outcome_of(COMBINED, printed_merchant(), new_order_id())
        order_id, _ = ingested_order(stack, api_conn, user, outcome)
        return order_id

    return make


def first_charge(stack: Stack, order_id: uuid.UUID, kind: str) -> dict[str, Any]:
    return next(c for c in charges_of(stack, order_id) if c["kind"] == kind)


# --- the golden path -----------------------------------------------------------------------


@pytest.mark.db
def test_patch_answers_the_corrected_order(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_order: Callable[[TestUser], uuid.UUID],
    clock: FakeClock,
) -> None:
    now = frozen_now(clock)
    user = uploader()
    order_id = make_order(user)
    [item] = items_of(stack, order_id)
    discount = first_charge(stack, order_id, "discount")

    r = patch_order(
        api_client,
        user,
        order_id,
        {
            "merchant_name_raw": "My Dosa Place",
            "items": [
                {"id": item["id"], "quantity": 0.5, "line_total": 12000, "variant_raw": None}
            ],
            "charges": [{"id": discount["id"], "amount": -1000}],
        },
    )

    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    body = r.json()
    assert set(body) == set(OrderOut.model_fields)
    assert body["id"] == str(order_id)
    assert body["merchant_name_raw"] == "My Dosa Place"
    assert datetime.fromisoformat(body["corrected_at"]) == now
    [out_item] = body["items"]
    assert (out_item["id"], out_item["quantity"], out_item["line_total"]) == (
        item["id"],
        "0.5",
        12000,
    )
    assert out_item["variant_raw"] is None
    assert out_item["raw_name"] == item["raw_name"]  # left out, so unchanged
    out_discount = next(c for c in body["charges"] if c["id"] == discount["id"])
    assert out_discount["amount"] == -1000
    totals = order_totals(stack, order_id)
    assert {name: body[name] for name in totals} == totals == child_sums(stack, order_id)
    assert corrections_of(stack, user) == 5


@pytest.mark.db
def test_unchanged_patch_answers_the_order_and_writes_nothing(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_order: Callable[[TestUser], uuid.UUID],
) -> None:
    user = uploader()
    order_id = make_order(user)
    [item] = items_of(stack, order_id)

    r = patch_order(api_client, user, order_id, {"items": [{"id": item["id"], "quantity": 1}]})

    assert r.status_code == 200
    assert r.json()["corrected_at"] is None
    assert corrections_of(stack, user) == 0


def test_response_and_request_models_match_the_database_layer() -> None:
    """The answer lists exactly the view's columns, and the body exactly the correctable
    fields, so the API and `app.db` cannot drift apart."""
    for out, view in ((OrderOut, OrderView), (ItemOut, ItemView), (ChargeOut, ChargeView)):
        assert list(out.model_fields) == [field.name for field in fields(view)]
    for patch, correctable in (
        (OrderPatch, (*ORDER_FIELDS, "items", "charges")),
        (ItemPatch, ("id", *ITEM_FIELDS)),
        (ChargePatch, ("id", *CHARGE_FIELDS)),
    ):
        assert tuple(patch.model_fields) == correctable


# --- refusals ------------------------------------------------------------------------------


@pytest.mark.db
def test_patch_another_users_order_is_404(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_order: Callable[[TestUser], uuid.UUID],
) -> None:
    owner, stranger = uploader(), uploader()
    order_id = make_order(owner)
    before = order_row(stack, order_id)

    theirs = patch_order(api_client, stranger, order_id, {"merchant_name_raw": "Mine now"})
    missing = patch_order(api_client, stranger, uuid.uuid4(), {"merchant_name_raw": "Mine now"})

    for r in (theirs, missing):
        assert_error(r, 404, "not_found")
    assert theirs.json()["error"]["message"] == missing.json()["error"]["message"]
    assert order_row(stack, order_id) == before
    assert corrections_of(stack, owner) == corrections_of(stack, stranger) == 0


@pytest.mark.db
def test_a_line_of_another_order_is_404(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_order: Callable[[TestUser], uuid.UUID],
) -> None:
    user = uploader()
    order_id, other_id = make_order(user), make_order(user)
    [other_item] = items_of(stack, other_id)

    r = patch_order(
        api_client,
        user,
        order_id,
        {"merchant_name_raw": "Changed", "items": [{"id": other_item["id"], "quantity": 2}]},
    )

    assert_error(r, 404, "not_found")
    assert corrections_of(stack, user) == 0


@pytest.mark.db
@pytest.mark.parametrize(
    "body",
    [
        {"grand_total": 0},
        {"items": [{"id": str(uuid.uuid4()), "line_no": 3}]},
        {"charges": [{"id": str(uuid.uuid4()), "label_raw": "Fee"}]},
    ],
    ids=["order", "item", "charge"],
)
def test_unknown_key_is_422(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_order: Callable[[TestUser], uuid.UUID],
    body: dict[str, Any],
) -> None:
    user = uploader()
    order_id = make_order(user)

    assert_error(patch_order(api_client, user, order_id, body), 422, "validation_error")
    assert corrections_of(stack, user) == 0


def item_body(field: str, value: object) -> dict[str, Any]:
    return {"items": [{"id": str(uuid.uuid4()), field: value}]}


def charge_body(field: str, value: object) -> dict[str, Any]:
    return {"charges": [{"id": str(uuid.uuid4()), field: value}]}


# Bodies the model refuses whatever the order holds (the IDs need not exist). The amount
# above the maximum and the float amount have their own tests below.
INVALID_BODIES = {
    "line_total_above_max": item_body("line_total", MAX_AMOUNT_PAISE + 1),
    "negative_line_total": item_body("line_total", -1),
    "charge_below_min": charge_body("amount", -MAX_AMOUNT_PAISE - 1),
    "charge_above_max": charge_body("amount", MAX_AMOUNT_PAISE + 1),
    "float_amount": charge_body("amount", 10.0),
    "string_amount": charge_body("amount", "100"),
    "zero_quantity": item_body("quantity", 0),
    "quantity_too_precise": item_body("quantity", "1.0001"),
    "quantity_nan": item_body("quantity", "NaN"),
    "is_veg_as_number": item_body("is_veg", 1),
    "unknown_kind": charge_body("kind", "gift"),
    "empty_name": item_body("raw_name", ""),
    "name_too_long": item_body("raw_name", "x" * 501),
    "merchant_too_long": {"merchant_name_raw": "x" * 201},
    "naive_time": {"ordered_at": "2026-12-01T10:00:00"},
    "null_time": {"ordered_at": None},
    "null_name": item_body("raw_name", None),
    "null_quantity": item_body("quantity", None),
    "null_unit_price": item_body("unit_price", None),
    "null_line_total": item_body("line_total", None),
    "null_kind": charge_body("kind", None),
    "null_amount": charge_body("amount", None),
    "item_without_id": {"items": [{"raw_name": "No id"}]},
    "too_many_items": {
        "items": [{"id": str(uuid.uuid4())} for _ in range(MAX_LINES_PER_PATCH + 1)]
    },
    "too_many_charges": {
        "charges": [{"id": str(uuid.uuid4())} for _ in range(MAX_LINES_PER_PATCH + 1)]
    },
}


@pytest.mark.db
@pytest.mark.parametrize("body", INVALID_BODIES.values(), ids=INVALID_BODIES.keys())
def test_invalid_value_is_422(
    api_client: TestClient, uploader: Uploader, body: dict[str, Any]
) -> None:
    """Refused by the body's model, before any order is looked up."""
    r = patch_order(api_client, uploader(), uuid.uuid4(), body)

    assert_error(r, 422, "validation_error")


@pytest.mark.db
def test_amount_above_max_is_422(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_order: Callable[[TestUser], uuid.UUID],
) -> None:
    user = uploader()
    order_id = make_order(user)
    [item] = items_of(stack, order_id)
    body = {"items": [{"id": item["id"], "unit_price": MAX_AMOUNT_PAISE + 1}]}

    assert_error(patch_order(api_client, user, order_id, body), 422, "validation_error")
    at_max = {"items": [{"id": item["id"], "unit_price": MAX_AMOUNT_PAISE}]}
    assert patch_order(api_client, user, order_id, at_max).status_code == 200


@pytest.mark.db
def test_float_amount_is_422(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_order: Callable[[TestUser], uuid.UUID],
) -> None:
    user = uploader()
    order_id = make_order(user)
    [item] = items_of(stack, order_id)

    r = patch_order(api_client, user, order_id, {"items": [{"id": item["id"], "unit_price": 10.5}]})

    assert_error(r, 422, "validation_error")
    assert corrections_of(stack, user) == 0


@pytest.mark.db
def test_correction_text_with_nul_or_surrogate_is_422(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_order: Callable[[TestUser], uuid.UUID],
) -> None:
    user = uploader()
    order_id = make_order(user)
    [item] = items_of(stack, order_id)

    nul_merchant = patch_order(api_client, user, order_id, {"merchant_name_raw": "a\x00b"})
    nul_name = patch_order(
        api_client, user, order_id, {"items": [{"id": item["id"], "raw_name": "a\x00b"}]}
    )
    # A lone surrogate cannot be encoded by httpx's JSON encoder, so the body is sent raw.
    raw = '{"items": [{"id": "%s", "variant_raw": "\\ud800"}]}' % item["id"]  # noqa: UP031 - raw JSON
    surrogate = api_client.patch(
        order_url(order_id),
        content=raw.encode(),
        headers={**auth_headers(user), "Content-Type": "application/json"},
    )

    for r in (nul_merchant, nul_name, surrogate):
        assert_error(r, 422, "validation_error")
    assert corrections_of(stack, user) == 0


@pytest.mark.db
def test_a_line_listed_twice_is_422(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_order: Callable[[TestUser], uuid.UUID],
) -> None:
    user = uploader()
    order_id = make_order(user)
    [item] = items_of(stack, order_id)
    fee = first_charge(stack, order_id, "tax")
    twice_item = {"items": [{"id": item["id"], "quantity": 2}, {"id": item["id"], "quantity": 3}]}
    twice_charge = {"charges": [{"id": fee["id"], "amount": 1}, {"id": fee["id"], "amount": 2}]}

    for body in (twice_item, twice_charge):
        assert_error(patch_order(api_client, user, order_id, body), 422, "validation_error")
    assert corrections_of(stack, user) == 0


@pytest.mark.db
def test_correction_refused_by_a_table_check_is_422_and_writes_nothing(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_order: Callable[[TestUser], uuid.UUID],
) -> None:
    """The parser's arithmetic rule does not bind a correction, but the table checks do: a
    discount is never positive (spec 7.4)."""
    user = uploader()
    order_id = make_order(user)
    discount = first_charge(stack, order_id, "discount")
    before = order_row(stack, order_id), charges_of(stack, order_id)

    r = patch_order(
        api_client,
        user,
        order_id,
        {"merchant_name_raw": "Changed", "charges": [{"id": discount["id"], "amount": 100}]},
    )

    assert_error(r, 422, "validation_error")
    assert corrections_of(stack, user) == 0
    assert (order_row(stack, order_id), charges_of(stack, order_id)) == before


# --- guards --------------------------------------------------------------------------------


@pytest.mark.db
def test_patch_requires_consent(
    stack: Stack,
    api_client: TestClient,
    make_user: MakeUser,
    make_order: Callable[[TestUser], uuid.UUID],
) -> None:
    user = make_user()  # signed in, no consent
    admin_rows(  # a profile without consent can still own an order (consent was withdrawn)
        stack, "insert into public.profiles (id) values (%s) returning id", (user.id,)
    )
    order_id = make_order(user)
    before = order_row(stack, order_id)

    r = patch_order(api_client, user, order_id, {"merchant_name_raw": "Changed"})

    assert_error(r, 403, "consent_required")
    assert order_row(stack, order_id) == before


@pytest.mark.db
def test_patch_by_a_tombstoned_user_is_401(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_order: Callable[[TestUser], uuid.UUID],
) -> None:
    user = uploader()
    order_id = make_order(user)
    tombstone(stack, user)

    r = patch_order(api_client, user, order_id, {"merchant_name_raw": "Changed"})

    assert_error(r, 401, "unauthorized")
    assert corrections_of(stack, user) == 0


@pytest.mark.db
def test_patch_rate_limited_after_60(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    make_order: Callable[[TestUser], uuid.UUID],
) -> None:
    assert BUCKETS["correction"] == (60, timedelta(hours=1))
    user = uploader()
    order_id = make_order(user)
    # 60 calls already counted in the current window (faked through the row).
    admin_rows(
        stack,
        "insert into public.rate_limits (user_id, bucket, window_start, count)"
        " values (%s, 'correction', now(), 60) returning count",
        (user.id,),
    )

    r = patch_order(api_client, user, order_id, {"merchant_name_raw": "Changed"})

    assert_error(r, 429, "rate_limited")
    assert corrections_of(stack, user) == 0


# --- concurrency ---------------------------------------------------------------------------


@pytest.mark.db
def test_correction_waits_for_an_upload_of_the_same_order(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    printed_merchant: Callable[[], Merchant],
    parse_stub: ParseStub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The exact interleaving, made deterministic by the profile lock:

    1. A merchant-only invoice of the order is uploaded; its item is the line the PATCH names.
    2. A combined invoice of the same order (better ranked) is uploaded and stalls at ingest
       fault point `order`, holding the profile lock.
    3. The PATCH waits on that lock in `lock_live_profile`.
    4. The upload resumes: its ingest replaces the order's children and commits.
    5. The PATCH gets the lock, reads the order's lines in a fresh snapshot, does not find the
       line it names, and answers 404 having written nothing.
    """
    user = uploader()
    merchant, external_id = printed_merchant(), new_order_id()
    parse_stub(lambda _pdf: outcome_of(MERCHANT_ONLY, merchant, external_id))
    first = upload(api_client, user, other_bytes("merchant-only"))
    assert first.status_code == 201
    order_id = uuid.UUID(first.json()["order_id"])
    [old_item] = items_of(stack, order_id)

    parse_stub(lambda _pdf: outcome_of(COMBINED, merchant, external_id))
    reached, resume = threading.Event(), threading.Event()

    def stall(point: str) -> None:
        if point == "order":
            reached.set()
            assert resume.wait(LOCK_WAIT_SECONDS)

    monkeypatch.setattr(flow, "inject_fault", stall)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            second = executor.submit(upload, api_client, user, other_bytes("combined"))
            assert reached.wait(LOCK_WAIT_SECONDS)
            body = {"items": [{"id": old_item["id"], "quantity": 2}]}
            patch = executor.submit(patch_order, api_client, user, order_id, body)
            wait_until_blocked_on_a_lock(stack, "%from public.profiles%for no key update%")
            resume.set()
            second_response, patch_response = second.result(), patch.result()
    finally:
        resume.set()

    assert second_response.status_code == 201
    assert second_response.json()["status"] == "parsed"
    assert children_sources(stack, order_id) == {second_response.json()["invoice_id"]}
    assert_error(patch_response, 404, "not_found")
    assert corrections_of(stack, user) == 0
    assert order_row(stack, order_id)["corrected_at"] is None
    assert order_totals(stack, order_id) == child_sums(stack, order_id)
