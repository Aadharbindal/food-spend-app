"""`ingest` (M2 design 7.3) against the real database, as the API role.

Outcomes come from the synthetic fixture PDFs through `parse_document`; a test only swaps in its
own order ID and a merchant with fresh identifiers (see `merchant_key`), so tests never share an
order or a merchant. Each test owns its user, profile and invoice rows.
"""

from __future__ import annotations

import os
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from tests.db_harness import (
    LOCK_WAIT_SECONDS,
    InjectedFault,
    MakeUser,
    MerchantKey,
    Stack,
    TestUser,
    admin_rows,
    connect_as_api,
    give_consent,
    wait_until_blocked_on_a_lock,
)

from app.crypto.envelope import InvoiceBlob, invoice_aad, open_sealed
from app.crypto.keys import UserKey
from app.db.ingest import FAULT_POINTS, ClaimLost, IngestResult, Tombstoned, ingest
from app.db.pool import Conn
from app.parsers.document import SNAPSHOT_SCHEMA_VERSION, ExtractedDocument, load_document
from app.parsers.models import (
    LineKind,
    Merchant,
    ParsedInvoice,
    ParsedItem,
    ReviewReason,
)
from app.parsers.pipeline import ErrorCode, ParseOutcome, SnapshotStatus, parse_document
from app.parsers.registry import default_registry
from app.parsers.timeutil import IST, Precision
from app.parsers.validation import compute_confidence
from app.storage import storage_path

SYNTH = Path(__file__).resolve().parents[1] / "fixtures" / "synth"
NOW = datetime(2026, 12, 13, 10, 30, tzinfo=UTC)
# When the upload claimed the invoice row (its uploaded_at), the attempt's token.
CLAIMED_AT = NOW - timedelta(seconds=5)
# Fixtures by what they are (see tests/fixtures/synth/specs.py).
COMBINED = "zomato_single_item"  # parsed; same merchant-table totals as MERCHANT_ONLY
COMBINED_OTHER_TOTALS = "zomato_packaging_charge"  # parsed; other merchant-table totals
COMBINED_NEEDS_REVIEW = "zomato_unknown_charge_label"
MERCHANT_ONLY = "zomato_merchant_only"  # parsed


@cache
def fixture_outcome(name: str) -> ParseOutcome:
    return parse_document(load_document((SYNTH / f"{name}.pdf").read_bytes()), default_registry())


def outcome_of(name: str, merchant: Merchant | None, order_id: str, **changes: Any) -> ParseOutcome:
    """The fixture's outcome for this test's order and merchant, with any other invoice fields
    changed (and validated, so a missing field must carry ``missing_field``)."""
    base = fixture_outcome(name)
    assert base.invoice is not None
    fields = base.invoice.model_dump() | {
        "external_order_id": order_id,
        "merchant": None if merchant is None else merchant.model_dump(),
        **changes,
    }
    invoice = ParsedInvoice.model_validate(fields)
    assert base.snapshot_status is not None
    return ParseOutcome.from_invoice(invoice, base.snapshot, base.snapshot_status)


def new_order_id() -> str:
    return str(uuid.uuid4().int % 10**10)


@pytest.fixture
def printed_merchant(merchant_key: MerchantKey) -> Callable[[], Merchant]:
    """``printed_merchant()``: a merchant as printed, keyed on fresh identifiers."""

    def make() -> Merchant:
        gstin, fssai = merchant_key()
        return Merchant(name_raw="Test Kitchen", gstin=gstin, fssai=fssai, city=None, state=None)

    return make


@pytest.fixture
def user(stack: Stack, make_user: MakeUser) -> TestUser:
    """A user with a consented profile, as the upload route requires."""
    created = make_user()
    give_consent(stack, created)
    return created


@pytest.fixture
def key() -> UserKey:
    # ingest only seals with the key it is given; where the key comes from is Task 5's concern.
    return UserKey(dek_id=uuid.uuid4(), dek=os.urandom(32))


def invoice_row(
    stack: Stack,
    user: TestUser,
    *,
    status: str = "processing",
    claimed_at: datetime = CLAIMED_AT,
) -> uuid.UUID:
    """A fresh invoice row as the upload route leaves it before ingest: ``processing``, claimed
    at ``claimed_at``. Another status (with a retryable error when failed) is a row that this
    attempt does not hold."""
    error_code = ErrorCode.PDF_UNPROCESSABLE.value if status == "failed" else None
    [(invoice_id,)] = admin_rows(
        stack,
        "insert into public.invoices (user_id, sha256, status, error_code, uploaded_at)"
        " values (%s, %s, %s, %s, %s) returning id",
        (user.id, os.urandom(32).hex(), status, error_code, claimed_at),
    )
    return invoice_id


def run_ingest(
    conn: Conn,
    user: TestUser,
    invoice_id: uuid.UUID,
    outcome: ParseOutcome,
    key: UserKey,
    fault: Callable[[str], None] = lambda _: None,
) -> IngestResult:
    """One ingest in a READ COMMITTED transaction of its own, committed unless it raises."""
    with conn.transaction():
        return ingest(
            conn,
            user_id=user.id,
            invoice_id=invoice_id,
            outcome=outcome,
            key=key,
            storage_path=storage_path(user.id, invoice_id, CLAIMED_AT),
            now=NOW,
            claimed_at=CLAIMED_AT,
            fault=fault,
        )


def invoice_state(stack: Stack, invoice_id: uuid.UUID) -> dict[str, Any]:
    [row] = admin_rows(
        stack,
        "select to_jsonb(i) from public.invoices i where id = %s",
        (invoice_id,),
    )
    return row[0]


def order_row(stack: Stack, order_id: uuid.UUID | None) -> dict[str, Any]:
    [row] = admin_rows(stack, "select to_jsonb(o) from public.orders o where id = %s", (order_id,))
    return row[0]


def items_of(stack: Stack, order_id: uuid.UUID | None) -> list[dict[str, Any]]:
    rows = admin_rows(
        stack,
        "select to_jsonb(i) from public.order_items i where order_id = %s order by line_no",
        (order_id,),
    )
    return [row[0] for row in rows]


def charges_of(stack: Stack, order_id: uuid.UUID | None) -> list[dict[str, Any]]:
    rows = admin_rows(
        stack,
        "select to_jsonb(c) from public.order_charges c where order_id = %s order by created_at",
        (order_id,),
    )
    return [row[0] for row in rows]


def children_sources(stack: Stack, order_id: uuid.UUID | None) -> set[str]:
    rows = [*items_of(stack, order_id), *charges_of(stack, order_id)]
    return {row["source_invoice_id"] for row in rows}


def count_for_user(stack: Stack, table: str, user: TestUser) -> int:
    [(count,)] = admin_rows(
        stack,
        f"select count(*) from public.{table} where user_id = %s",  # noqa: S608 - fixed names
        (user.id,),
    )
    return count


def with_addon_and_combo_component(outcome: ParseOutcome) -> ParseOutcome:
    """The outcome with an add-on and a combo component under its first item. The add-on is
    paid for (the grand total grows by its price); the combo component is informational."""
    invoice = outcome.invoice
    assert invoice is not None
    parent = invoice.items[0].line_no
    next_line = max(item.line_no for item in invoice.items) + 1
    addon = ParsedItem(
        line_no=next_line,
        line_kind=LineKind.ADDON,
        parent_line_no=parent,
        raw_name="Extra Cheese",
        variant_raw=None,
        is_veg=True,
        quantity=Decimal(1),
        quantity_unit=None,
        unit_price=2500,
        line_total=2500,
    )
    component = addon.model_copy(
        update={
            "line_no": next_line + 1,
            "line_kind": LineKind.COMBO_COMPONENT,
            "raw_name": "Coke",
            "unit_price": 4000,
            "line_total": 4000,
        }
    )
    assert invoice.grand_total is not None
    changed = invoice.model_copy(
        update={
            "items": [*invoice.items, addon, component],
            "grand_total": invoice.grand_total + addon.line_total,
        }
    )
    return ParseOutcome.from_invoice(changed, outcome.snapshot, SnapshotStatus.STORED)


# --- one invoice -----------------------------------------------------------------------------


@pytest.mark.db
def test_parsed_invoice_creates_order_children_snapshot(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
) -> None:
    order_id = new_order_id()
    outcome = with_addon_and_combo_component(
        outcome_of(COMBINED_OTHER_TOTALS, printed_merchant(), order_id)
    )
    invoice = outcome.invoice
    assert invoice is not None and invoice.merchant is not None
    invoice_id = invoice_row(stack, user)

    result = run_ingest(api_conn, user, invoice_id, outcome, key)

    assert result.status == "parsed"
    assert result.review_reasons == []
    assert result.order_id is not None
    order = order_row(stack, result.order_id)
    [(merchant_id,)] = admin_rows(
        stack, "select id from public.merchants where gstin = %s", (invoice.merchant.gstin,)
    )
    assert order["user_id"] == str(user.id)
    assert order["external_order_id"] == order_id
    assert order["merchant_id"] == str(merchant_id)
    assert order["merchant_name_raw"] == "Test Kitchen"
    assert order["completeness"] == "complete"
    assert order["ordered_at_precision"] == "date"
    assert datetime.fromisoformat(order["ordered_at"]) == invoice.ordered_at

    items = items_of(stack, result.order_id)
    charges = charges_of(stack, result.order_id)
    assert [item["line_no"] for item in items] == [item.line_no for item in invoice.items]
    assert len(charges) == len(invoice.charges)
    assert children_sources(stack, result.order_id) == {str(invoice_id)}
    by_line = {item["line_no"]: item for item in items}
    for parsed in invoice.items:
        stored = by_line[parsed.line_no]
        assert (stored["raw_name"], stored["line_total"]) == (parsed.raw_name, parsed.line_total)
        parent = None if parsed.parent_line_no is None else by_line[parsed.parent_line_no]["id"]
        assert stored["parent_item_id"] == parent

    # Totals equal the sums over the stored children (a combo component is informational).
    counted = [i for i in items if i["line_kind"] != LineKind.COMBO_COMPONENT.value]
    item_total = sum(item["line_total"] for item in counted)
    discount_total = sum(c["amount"] for c in charges if c["kind"] == "discount")
    tax_total = sum(c["amount"] for c in charges if c["kind"] == "tax")
    fee_total = sum(c["amount"] for c in charges if c["kind"] not in ("discount", "tax"))
    assert (
        order["item_total"],
        order["discount_total"],
        order["fee_total"],
        order["tax_total"],
        order["grand_total"],
    ) == (
        item_total,
        discount_total,
        fee_total,
        tax_total,
        item_total + discount_total + fee_total + tax_total,
    )
    assert order["grand_total"] == invoice.grand_total
    assert discount_total < 0 < tax_total and fee_total > 0

    state = invoice_state(stack, invoice_id)
    assert {
        name: state[name]
        for name in (
            "status",
            "error_code",
            "platform",
            "doc_kind",
            "external_order_id",
            "parser_version",
            "layout_fingerprint",
            "confidence",
            "review_reasons",
            "snapshot_status",
            "order_id",
            "storage_path",
        )
    } == {
        "status": "parsed",
        "error_code": None,
        "platform": "zomato",
        "doc_kind": "combined",
        "external_order_id": order_id,
        "parser_version": invoice.parser_version,
        "layout_fingerprint": invoice.layout_fingerprint,
        "confidence": invoice.confidence,
        "review_reasons": [],
        "snapshot_status": "stored",
        "order_id": str(result.order_id),
        "storage_path": storage_path(user.id, invoice_id, CLAIMED_AT),
    }
    assert datetime.fromisoformat(state["pdf_expires_at"]) == NOW + timedelta(days=30)
    assert admin_rows(
        stack, "select last_active_at from public.profiles where id = %s", (user.id,)
    ) == [(NOW,)]
    assert admin_rows(
        stack,
        "select name_normalised from public.merchant_name_reports where user_id = %s",
        (user.id,),
    ) == [("test kitchen",)]
    assert admin_rows(
        stack,
        "select user_id, schema_version from public.invoice_snapshots where invoice_id = %s",
        (invoice_id,),
    ) == [(user.id, SNAPSHOT_SCHEMA_VERSION)]


@pytest.mark.db
def test_snapshot_decrypts_to_the_same_document(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
) -> None:
    outcome = outcome_of(COMBINED, printed_merchant(), new_order_id())
    invoice_id = invoice_row(stack, user)

    run_ingest(api_conn, user, invoice_id, outcome, key)

    [(ciphertext,)] = admin_rows(
        stack,
        "select ciphertext from public.invoice_snapshots where invoice_id = %s",
        (invoice_id,),
    )
    assert outcome.snapshot is not None
    assert outcome.snapshot.to_json().encode() not in ciphertext
    # The AAD binds the snapshot to its invoice, its user and the user's DEK, as a snapshot.
    snapshot_aad = invoice_aad(InvoiceBlob.SNAPSHOT, invoice_id, user.id, key.dek_id)
    plaintext = open_sealed(key.dek, ciphertext, snapshot_aad)
    # The stored document is the v1 snapshot JSON (coordinates rounded), byte for byte.
    assert plaintext == outcome.snapshot.to_json().encode()
    assert ExtractedDocument.from_json(plaintext.decode()).to_json() == outcome.snapshot.to_json()


@pytest.mark.db
@pytest.mark.parametrize(
    "snapshot_status",
    [status for status in SnapshotStatus if status is not SnapshotStatus.STORED],
)
def test_no_snapshot_row_when_outcome_has_none(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
    snapshot_status: SnapshotStatus,
) -> None:
    stored = outcome_of(COMBINED, printed_merchant(), new_order_id())
    assert stored.invoice is not None
    outcome = ParseOutcome.from_invoice(stored.invoice, None, snapshot_status)
    invoice_id = invoice_row(stack, user)

    result = run_ingest(api_conn, user, invoice_id, outcome, key)

    assert result.status == "parsed"
    assert invoice_state(stack, invoice_id)["snapshot_status"] == snapshot_status.value
    assert count_for_user(stack, "invoice_snapshots", user) == 0


@pytest.mark.db
@pytest.mark.parametrize(
    ("status", "claimed_at"),
    [
        ("failed", CLAIMED_AT),  # marked failed meanwhile
        ("parsed", CLAIMED_AT),  # finished by another attempt
        ("processing", CLAIMED_AT + timedelta(minutes=3)),  # claimed again by a later upload
    ],
    ids=["failed", "finished", "claimed_again"],
)
def test_ingest_refuses_a_row_this_attempt_no_longer_holds(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
    status: str,
    claimed_at: datetime,
) -> None:
    """The claim's uploaded_at is the attempt's token: a late attempt writes nothing over a row
    that another attempt claimed or finished, and its transaction rolls back."""
    if status == "parsed":
        invoice_id = invoice_row(stack, user)
        run_ingest(api_conn, user, invoice_id, outcome_of(COMBINED, printed_merchant(), "1"), key)
    else:
        invoice_id = invoice_row(stack, user, status=status, claimed_at=claimed_at)
    before = invoice_state(stack, invoice_id)
    orders_before = count_for_user(stack, "orders", user)

    with pytest.raises(ClaimLost):
        run_ingest(api_conn, user, invoice_id, outcome_of(COMBINED, printed_merchant(), "2"), key)

    assert invoice_state(stack, invoice_id) == before
    assert count_for_user(stack, "orders", user) == orders_before


@pytest.mark.db
def test_no_pdf_kept_means_no_expiry(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
) -> None:
    invoice_id = invoice_row(stack, user)
    with api_conn.transaction():
        ingest(
            api_conn,
            user_id=user.id,
            invoice_id=invoice_id,
            outcome=outcome_of(COMBINED, printed_merchant(), new_order_id()),
            key=key,
            storage_path=None,
            now=NOW,
            claimed_at=CLAIMED_AT,
        )

    state = invoice_state(stack, invoice_id)
    assert (state["storage_path"], state["pdf_expires_at"]) == (None, None)


@pytest.mark.db
@pytest.mark.parametrize(
    "printed",
    [Merchant(name_raw="Street Cart", gstin=None, fssai=None, city=None, state=None), None],
    ids=["no_gstin_or_fssai", "no_merchant"],
)
def test_an_unkeyed_merchant_keeps_only_its_printed_name(
    stack: Stack, api_conn: Conn, user: TestUser, key: UserKey, printed: Merchant | None
) -> None:
    invoice_id = invoice_row(stack, user)

    result = run_ingest(api_conn, user, invoice_id, outcome_of(COMBINED, printed, "7"), key)

    order = order_row(stack, result.order_id)
    name = None if printed is None else printed.name_raw
    assert (order["merchant_id"], order["merchant_name_raw"]) == (None, name)
    assert count_for_user(stack, "merchant_name_reports", user) == 0


@pytest.mark.db
@pytest.mark.parametrize(
    "missing",
    [
        {"external_order_id": ""},
        {"ordered_at": None, "ordered_at_precision": None},
        {"grand_total": None},
    ],
    ids=["order_id", "ordered_at", "grand_total"],
)
def test_invoice_without_order_id_date_or_total_creates_no_order(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
    missing: dict[str, Any],
) -> None:
    outcome = outcome_of(
        COMBINED,
        printed_merchant(),
        new_order_id(),
        review_reasons=[ReviewReason.MISSING_FIELD],
        **missing,
    )
    invoice_id = invoice_row(stack, user)

    result = run_ingest(api_conn, user, invoice_id, outcome, key)

    assert result == IngestResult(
        status="needs_review", review_reasons=["missing_field"], order_id=None
    )
    assert count_for_user(stack, "orders", user) == 0
    state = invoice_state(stack, invoice_id)
    assert (state["status"], state["review_reasons"], state["order_id"]) == (
        "needs_review",
        ["missing_field"],
        None,
    )


# --- several invoices of one order -----------------------------------------------------------


@pytest.mark.db
@pytest.mark.parametrize(
    ("worse", "better"),
    [
        (MERCHANT_ONLY, COMBINED),  # doc kind: combined over merchant-only
        (COMBINED_NEEDS_REVIEW, COMBINED),  # status: parsed over needs_review
        (MERCHANT_ONLY, COMBINED_NEEDS_REVIEW),  # doc kind ranks before status
    ],
    ids=["doc_kind", "status", "doc_kind_first"],
)
def test_better_ranked_invoice_replaces_children(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
    worse: str,
    better: str,
) -> None:
    merchant, order_id = printed_merchant(), new_order_id()
    first_id, second_id = invoice_row(stack, user), invoice_row(stack, user)

    first = run_ingest(api_conn, user, first_id, outcome_of(worse, merchant, order_id), key)
    second_outcome = outcome_of(better, merchant, order_id)
    second = run_ingest(api_conn, user, second_id, second_outcome, key)

    assert second.order_id == first.order_id is not None
    assert second.status == second_outcome.status
    assert children_sources(stack, first.order_id) == {str(second_id)}
    assert second_outcome.invoice is not None
    assert len(items_of(stack, first.order_id)) == len(second_outcome.invoice.items)
    order = order_row(stack, first.order_id)
    assert order["completeness"] == "complete"
    assert order["grand_total"] == second_outcome.invoice.grand_total
    # The replaced invoice stays an invoice of the order.
    assert invoice_state(stack, first_id)["order_id"] == str(first.order_id)


@pytest.mark.db
def test_a_better_source_without_a_merchant_keeps_the_known_merchant(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
) -> None:
    """A combined invoice whose header did not read outranks a parsed merchant-only one and
    becomes the source, but it prints no merchant: the order keeps the one it knew."""
    merchant, order_id = printed_merchant(), new_order_id()
    first_id, second_id = invoice_row(stack, user), invoice_row(stack, user)
    first = run_ingest(api_conn, user, first_id, outcome_of(MERCHANT_ONLY, merchant, order_id), key)
    before = order_row(stack, first.order_id)
    no_merchant = outcome_of(
        COMBINED, None, order_id, review_reasons=[ReviewReason.MISSING_FIELD], confidence=0.7
    )

    second = run_ingest(api_conn, user, second_id, no_merchant, key)

    assert second.order_id == first.order_id
    assert children_sources(stack, first.order_id) == {str(second_id)}
    after = order_row(stack, first.order_id)
    assert after["completeness"] == "complete"
    assert (after["merchant_id"], after["merchant_name_raw"]) == (
        before["merchant_id"],
        before["merchant_name_raw"],
    )
    assert before["merchant_id"] is not None


@pytest.mark.db
@pytest.mark.parametrize("unkeyed_first", [True, False], ids=["unkeyed_first", "keyed_first"])
def test_an_unkeyed_merchant_alone_does_not_make_invoices_conflict(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
    unkeyed_first: bool,
) -> None:
    """A merchant printed with neither GSTIN nor FSSAI has no id, so there is nothing to compare:
    two parsed invoices of one order that agree on everything else do not conflict. The better
    one becomes the source, and the order keeps the merchant it knows (the coalesce rule)."""
    keyed = printed_merchant()
    unkeyed = Merchant(name_raw="Test Kitchen", gstin=None, fssai=None, city=None, state=None)
    first_merchant, second_merchant = (unkeyed, keyed) if unkeyed_first else (keyed, unkeyed)
    order_id = new_order_id()
    first_id, second_id = invoice_row(stack, user), invoice_row(stack, user)
    first_outcome = outcome_of(MERCHANT_ONLY, first_merchant, order_id)
    second_outcome = outcome_of(COMBINED, second_merchant, order_id)
    assert (first_outcome.status, second_outcome.status) == ("parsed", "parsed")

    first = run_ingest(api_conn, user, first_id, first_outcome, key)
    second = run_ingest(api_conn, user, second_id, second_outcome, key)

    assert second == IngestResult(status="parsed", review_reasons=[], order_id=first.order_id)
    assert children_sources(stack, first.order_id) == {str(second_id)}
    assert order_row(stack, first.order_id)["merchant_id"] is not None


@pytest.mark.db
@pytest.mark.parametrize(
    ("first_name", "second_name"),
    [
        (COMBINED, MERCHANT_ONLY),
        (COMBINED, COMBINED_NEEDS_REVIEW),
        (COMBINED_NEEDS_REVIEW, MERCHANT_ONLY),
        (COMBINED, COMBINED),  # a tie keeps the first
    ],
    ids=["doc_kind", "status", "doc_kind_first", "tie"],
)
def test_worse_ranked_invoice_replaces_nothing(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
    first_name: str,
    second_name: str,
) -> None:
    merchant, order_id = printed_merchant(), new_order_id()
    first_id, second_id = invoice_row(stack, user), invoice_row(stack, user)
    first_outcome = outcome_of(first_name, merchant, order_id)
    second_outcome = outcome_of(second_name, merchant, order_id)

    first = run_ingest(api_conn, user, first_id, first_outcome, key)
    order_before = order_row(stack, first.order_id)
    second = run_ingest(api_conn, user, second_id, second_outcome, key)

    assert second.order_id == first.order_id is not None
    assert second.status == second_outcome.status
    assert children_sources(stack, first.order_id) == {str(first_id)}
    assert order_row(stack, first.order_id) == order_before
    assert invoice_state(stack, second_id)["order_id"] == str(first.order_id)


@pytest.mark.db
def test_an_order_without_children_takes_the_next_invoice_as_source(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
) -> None:
    """An invoice with no lines leaves its order without a source, so the next invoice of the
    order becomes the source whatever its rank (here a worse-ranked one)."""
    merchant, order_id = printed_merchant(), new_order_id()
    empty = outcome_of(COMBINED, merchant, order_id, items=[], charges=[], grand_total=0)
    first_id, second_id = invoice_row(stack, user), invoice_row(stack, user)

    first = run_ingest(api_conn, user, first_id, empty, key)
    assert order_row(stack, first.order_id)["grand_total"] == 0
    second = run_ingest(
        api_conn, user, second_id, outcome_of(MERCHANT_ONLY, merchant, order_id), key
    )

    assert second.order_id == first.order_id
    assert children_sources(stack, first.order_id) == {str(second_id)}
    assert order_row(stack, first.order_id)["completeness"] == "merchant_only"


def _other_day(invoice: ParsedInvoice) -> dict[str, Any]:
    assert invoice.ordered_at is not None
    return {"ordered_at": invoice.ordered_at + timedelta(days=1)}


@pytest.mark.db
@pytest.mark.parametrize("disagreement", ["ordered_at", "merchant", "merchant_table_totals"])
def test_conflicting_parsed_invoice_is_flagged(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
    disagreement: str,
) -> None:
    """The second invoice ranks higher (combined over merchant-only) but disagrees with the
    source on a field both print, so it is flagged and replaces nothing."""
    merchant, order_id = printed_merchant(), new_order_id()
    first_id, second_id = invoice_row(stack, user), invoice_row(stack, user)
    first = run_ingest(api_conn, user, first_id, outcome_of(MERCHANT_ONLY, merchant, order_id), key)
    order_before = order_row(stack, first.order_id)
    base = fixture_outcome(COMBINED).invoice
    assert base is not None
    second_outcome = {
        "ordered_at": lambda: outcome_of(COMBINED, merchant, order_id, **_other_day(base)),
        "merchant": lambda: outcome_of(COMBINED, printed_merchant(), order_id),
        "merchant_table_totals": lambda: outcome_of(COMBINED_OTHER_TOTALS, merchant, order_id),
    }[disagreement]()
    assert second_outcome.status == "parsed"

    second = run_ingest(api_conn, user, second_id, second_outcome, key)

    assert second == IngestResult(
        status="needs_review", review_reasons=["conflicting_invoice"], order_id=first.order_id
    )
    state = invoice_state(stack, second_id)
    assert (state["status"], state["review_reasons"], state["order_id"]) == (
        "needs_review",
        ["conflicting_invoice"],
        str(first.order_id),
    )
    assert state["confidence"] == compute_confidence([ReviewReason.CONFLICTING_INVOICE])
    assert children_sources(stack, first.order_id) == {str(first_id)}
    assert order_row(stack, first.order_id) == order_before


@pytest.mark.db
def test_a_dated_invoice_does_not_conflict_with_a_timed_one_of_the_same_day(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
) -> None:
    """A date-only invoice agrees with a timed one printed for any minute of that IST day; the
    better-ranked one then becomes the source and the order takes its time."""
    merchant, order_id = printed_merchant(), new_order_id()
    base = fixture_outcome(COMBINED).invoice
    assert base is not None and base.ordered_at is not None
    late_evening = base.ordered_at.astimezone(IST).replace(hour=23, minute=59)
    timed = {"ordered_at": late_evening, "ordered_at_precision": Precision.MINUTE}
    first_id, second_id = invoice_row(stack, user), invoice_row(stack, user)

    first = run_ingest(api_conn, user, first_id, outcome_of(MERCHANT_ONLY, merchant, order_id), key)
    second = run_ingest(
        api_conn, user, second_id, outcome_of(COMBINED, merchant, order_id, **timed), key
    )

    assert second.status == "parsed"
    assert children_sources(stack, first.order_id) == {str(second_id)}
    order = order_row(stack, first.order_id)
    assert datetime.fromisoformat(order["ordered_at"]) == late_evening
    assert order["ordered_at_precision"] == "minute"


@pytest.mark.db
def test_two_timed_invoices_a_minute_apart_conflict(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
) -> None:
    merchant, order_id = printed_merchant(), new_order_id()
    base = fixture_outcome(COMBINED).invoice
    assert base is not None and base.ordered_at is not None
    at = base.ordered_at.astimezone(IST).replace(hour=20)
    first_id, second_id = invoice_row(stack, user), invoice_row(stack, user)

    for invoice_id, minute in ((first_id, 0), (second_id, 1)):
        timed = {"ordered_at": at.replace(minute=minute), "ordered_at_precision": Precision.MINUTE}
        result = run_ingest(
            api_conn, user, invoice_id, outcome_of(COMBINED, merchant, order_id, **timed), key
        )

    assert result.review_reasons == ["conflicting_invoice"]


# --- refusals and atomicity ------------------------------------------------------------------


@pytest.mark.db
@pytest.mark.parametrize("profile", ["tombstoned", "missing"])
def test_tombstoned_user_ingest_raises(
    stack: Stack,
    api_conn: Conn,
    make_user: MakeUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
    profile: str,
) -> None:
    """A tombstoned user (account deletion in progress), or one with no profile, gets nothing."""
    owner = make_user()
    if profile == "tombstoned":
        admin_rows(
            stack,
            "insert into public.profiles (id, tombstoned_at) values (%s, now()) returning id",
            (owner.id,),
        )
    invoice_id = invoice_row(stack, owner)
    before = invoice_state(stack, invoice_id)

    with pytest.raises(Tombstoned):
        run_ingest(api_conn, owner, invoice_id, outcome_of(COMBINED, printed_merchant(), "1"), key)

    assert invoice_state(stack, invoice_id) == before
    assert count_for_user(stack, "orders", owner) == 0


@pytest.mark.db
def test_ingest_refuses_a_connection_outside_a_transaction(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
) -> None:
    """Outside a transaction every statement would commit on its own: no atomicity."""
    with pytest.raises(RuntimeError, match="READ COMMITTED"):
        ingest(
            api_conn,
            user_id=user.id,
            invoice_id=invoice_row(stack, user),
            outcome=outcome_of(COMBINED, printed_merchant(), "1"),
            key=key,
            storage_path=None,
            now=NOW,
            claimed_at=CLAIMED_AT,
        )


def test_ingest_refuses_a_failed_outcome() -> None:
    """A failed parse is recorded by the route; it has no invoice to ingest."""
    failed = ParseOutcome.failed(ErrorCode.PDF_UNPROCESSABLE)
    with pytest.raises(ValueError, match="failed"):
        ingest(
            None,  # type: ignore[arg-type] - refused before the connection is used
            user_id=uuid.uuid4(),
            invoice_id=uuid.uuid4(),
            outcome=failed,
            key=UserKey(dek_id=uuid.uuid4(), dek=os.urandom(32)),
            storage_path=None,
            now=NOW,
            claimed_at=CLAIMED_AT,
        )


def test_fault_points_name_the_steps_in_order() -> None:
    # The upload route's tests (and any caller's) inject faults by these names.
    assert FAULT_POINTS == ("merchant", "order", "children", "totals", "snapshot")


@pytest.mark.db
@pytest.mark.parametrize("fault_point", FAULT_POINTS)
def test_fault_rolls_back_everything(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
    fault_point: str,
) -> None:
    outcome = outcome_of(COMBINED, printed_merchant(), new_order_id())
    invoice_id = invoice_row(stack, user)
    before = invoice_state(stack, invoice_id)
    seen: list[str] = []

    def fail_at(name: str) -> None:
        seen.append(name)
        if name == fault_point:
            raise InjectedFault(name)

    with pytest.raises(InjectedFault):
        run_ingest(api_conn, user, invoice_id, outcome, key, fault=fail_at)

    assert seen == list(FAULT_POINTS[: FAULT_POINTS.index(fault_point) + 1])
    assert invoice_state(stack, invoice_id) == before
    for table in ("orders", "order_items", "order_charges", "invoice_snapshots"):
        assert count_for_user(stack, table, user) == 0, table
    assert count_for_user(stack, "merchant_name_reports", user) == 0
    assert admin_rows(
        stack, "select last_active_at from public.profiles where id = %s", (user.id,)
    ) == [(None,)]


@pytest.mark.db
def test_every_fault_point_is_reached_in_order(
    stack: Stack,
    api_conn: Conn,
    user: TestUser,
    key: UserKey,
    printed_merchant: Callable[[], Merchant],
) -> None:
    """Also on a path that skips steps (no order): every point is still called, in order."""
    seen: list[str] = []
    outcome = outcome_of(
        COMBINED, printed_merchant(), "", review_reasons=[ReviewReason.MISSING_FIELD]
    )

    run_ingest(api_conn, user, invoice_row(stack, user), outcome, key, fault=seen.append)

    assert seen == list(FAULT_POINTS)


# --- concurrency -----------------------------------------------------------------------------


@pytest.mark.db
def test_two_ingests_by_one_user_run_one_after_the_other(
    stack: Stack, user: TestUser, key: UserKey, printed_merchant: Callable[[], Merchant]
) -> None:
    """Two concurrent ingests by one user must not deadlock on the profile row. The first holds
    its transaction open (after the tombstone check) until the second waits on a lock on the
    profile; then both must finish. Had the check taken FOR SHARE, the second would get past it,
    wait on its own `last_active_at` update, and the first's update would then deadlock."""
    first_id, second_id = invoice_row(stack, user), invoice_row(stack, user)
    # Different merchants, so neither waits on the other's merchant row lock.
    outcomes = [outcome_of(COMBINED, printed_merchant(), new_order_id()) for _ in range(2)]
    first_holds_profile = threading.Event()

    def hold_until_the_second_waits(name: str) -> None:
        if name == "merchant":
            first_holds_profile.set()
            wait_until_blocked_on_a_lock(stack, "%public.profiles%")

    with connect_as_api(stack) as first_conn, connect_as_api(stack) as second_conn:

        def first() -> IngestResult:
            return run_ingest(
                first_conn, user, first_id, outcomes[0], key, fault=hold_until_the_second_waits
            )

        def second() -> IngestResult:
            assert first_holds_profile.wait(LOCK_WAIT_SECONDS)
            return run_ingest(second_conn, user, second_id, outcomes[1], key)

        with ThreadPoolExecutor(max_workers=2) as executor:
            first_result, second_result = executor.submit(first), executor.submit(second)
            results = [first_result.result(), second_result.result()]

    assert [result.status for result in results] == ["parsed", "parsed"]
    assert count_for_user(stack, "orders", user) == 2
