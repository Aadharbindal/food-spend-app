"""Orders made the way ingest makes them, and the tests' view of what they hold.

Outcomes come from the synthetic fixture PDFs through `parse_document`; a test swaps in its own
order ID and merchant (`printed_merchant` in `tests/conftest.py`), so tests never share an order
or a merchant. Used by the ingest, correction, rebuild and order and invoice route tests.

`seed_order` makes an order the way real uploads leave it: each invoice ingested with the
user's own key (so its snapshot opens) and its sealed fixture PDF in Storage at its path.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from tests.db_harness import Stack, TestUser, admin_rows, connect_as_api

from app.config import Settings
from app.crypto.envelope import InvoiceBlob, invoice_aad, seal
from app.crypto.keys import UserKey, get_or_create_user_key
from app.db.ingest import IngestResult, ingest
from app.db.pool import Conn
from app.parsers.document import load_document
from app.parsers.models import LineKind, Merchant, ParsedInvoice
from app.parsers.pipeline import ErrorCode, ParseOutcome, parse_document
from app.parsers.registry import default_registry
from app.storage import InvoiceStore, storage_path

SYNTH = Path(__file__).resolve().parent / "fixtures" / "synth"
NOW = datetime(2026, 12, 13, 10, 30, tzinfo=UTC)
# How long ingest honours a claim (by the database clock): the `stale_processing_seconds` default.
STALE_AFTER = timedelta(seconds=Settings.model_fields["stale_processing_seconds"].default)
# Fixtures by what they are (see tests/fixtures/synth/specs.py).
COMBINED = "zomato_single_item"  # parsed; same merchant-table totals as MERCHANT_ONLY
COMBINED_OTHER_TOTALS = "zomato_packaging_charge"  # parsed; other merchant-table totals
COMBINED_NEEDS_REVIEW = "zomato_unknown_charge_label"
MERCHANT_ONLY = "zomato_merchant_only"  # parsed
# The three bills of one Toing order (same order ID, one part of the order each).
TOING_FOOD = "toing_food"
TOING_DELIVERY = "toing_delivery"
TOING_FEE = "toing_quick_mode"
TOING_BILLS = (TOING_FOOD, TOING_DELIVERY, TOING_FEE)
TOING_EMAIL = "toing_email"  # of the same order: all of it, and what was paid
# A food bill and the email of one plain Swiggy order, whose prices have the tax in them.
SWIGGY_FOOD = "swiggy_food"
SWIGGY_FEE = "swiggy_platform_fee"
SWIGGY_EMAIL = "swiggy_email"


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


def random_user_key() -> UserKey:
    """A DEK of no stored user key: ingest only seals the snapshot with the key it is given."""
    return UserKey(dek_id=uuid.uuid4(), dek=os.urandom(32))


def fresh_claim_time() -> datetime:
    """A claim time ingest still honours: a few seconds ago. Ingest refuses a claim older than
    ``STALE_AFTER`` by the database clock, so a test's claim is never a fixed date."""
    return datetime.now(UTC) - timedelta(seconds=5)


def claim_time(conn: Conn, invoice_id: uuid.UUID) -> datetime:
    """The invoice row's ``uploaded_at``: the token of the attempt that claimed it last."""
    [(claimed_at,)] = conn.execute(
        "select uploaded_at from public.invoices where id = %s", (invoice_id,)
    ).fetchall()
    return claimed_at


def invoice_row(
    stack: Stack,
    user: TestUser,
    *,
    status: str = "processing",
    claimed_at: datetime | None = None,
) -> uuid.UUID:
    """A fresh invoice row as the upload route leaves it before ingest: ``processing``, claimed
    at ``claimed_at`` (a few seconds ago by default). Another status (with a retryable error when
    failed) is a row that this attempt does not hold."""
    claimed_at = fresh_claim_time() if claimed_at is None else claimed_at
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
    *,
    claimed_at: datetime | None = None,
    now: datetime = NOW,
) -> IngestResult:
    """One ingest in a READ COMMITTED transaction of its own, committed unless it raises. The
    attempt's token is ``claimed_at``, by default the time the row was claimed at (the attempt
    that claimed it last)."""
    with conn.transaction():
        claimed_at = claim_time(conn, invoice_id) if claimed_at is None else claimed_at
        return ingest(
            conn,
            user_id=user.id,
            invoice_id=invoice_id,
            outcome=outcome,
            key=key,
            storage_path=storage_path(user.id, invoice_id, claimed_at),
            now=now,
            claimed_at=claimed_at,
            stale_after=STALE_AFTER,
            fault=fault,
        )


def ingested_order(
    stack: Stack, conn: Conn, user: TestUser, outcome: ParseOutcome
) -> tuple[uuid.UUID, uuid.UUID]:
    """(order ID, invoice ID): the user's order as ingesting ``outcome`` leaves it."""
    invoice_id = invoice_row(stack, user)
    result = run_ingest(conn, user, invoice_id, outcome, random_user_key())
    assert result.order_id is not None
    return result.order_id, invoice_id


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


TOTALS = ("item_total", "discount_total", "fee_total", "tax_total", "grand_total")


def order_totals(stack: Stack, order_id: uuid.UUID | None) -> dict[str, int]:
    """The totals stored on the order row."""
    order = order_row(stack, order_id)
    return {name: order[name] for name in TOTALS}


def child_sums(stack: Stack, order_id: uuid.UUID | None) -> dict[str, int]:
    """The totals the order's stored children add up to, computed here independently of the
    SQL aggregate: a combo component is informational, and fees are every charge that is
    neither a discount nor a tax."""
    items = items_of(stack, order_id)
    charges = charges_of(stack, order_id)
    counted = [i for i in items if i["line_kind"] != LineKind.COMBO_COMPONENT.value]
    item_total = sum(item["line_total"] for item in counted)
    discount_total = sum(c["amount"] for c in charges if c["kind"] == "discount")
    tax_total = sum(c["amount"] for c in charges if c["kind"] == "tax")
    fee_total = sum(c["amount"] for c in charges if c["kind"] not in ("discount", "tax"))
    return {
        "item_total": item_total,
        "discount_total": discount_total,
        "fee_total": fee_total,
        "tax_total": tax_total,
        "grand_total": item_total + discount_total + fee_total + tax_total,
    }


def seed_merchant() -> Merchant:
    """The merchant the `MERCHANT_ONLY` fixture prints (so its snapshot and PDF parse to it)."""
    invoice = fixture_outcome(MERCHANT_ONLY).invoice
    assert invoice is not None and invoice.merchant is not None
    return invoice.merchant


def seed_order_id() -> str:
    """The order ID the `MERCHANT_ONLY` fixture prints: a seeded order uses it for every
    invoice, so that invoice's snapshot and PDF both parse to an invoice of the order."""
    invoice = fixture_outcome(MERCHANT_ONLY).invoice
    assert invoice is not None
    return invoice.external_order_id


@dataclass(frozen=True)
class SeededOrder:
    order_id: uuid.UUID
    # In the order of the `names` given to `seed_order`.
    invoice_ids: list[uuid.UUID]
    # The user's stored key: it opens the snapshots and PDFs.
    key: UserKey


def seed_order(
    stack: Stack,
    settings: Settings,
    store: InvoiceStore,
    user: TestUser,
    names: tuple[str, ...] = (COMBINED, MERCHANT_ONLY),
) -> SeededOrder:
    """One order of `user` from the fixtures `names`, ingested in that order (each as its own
    upload a second after the previous one, all within the stale window), with each fixture's
    PDF sealed under the user's key at its invoice's path. Every invoice takes the order ID and
    merchant the `MERCHANT_ONLY` fixture prints (`seed_order_id`, `seed_merchant`), so they
    never conflict; Toing's and Swiggy's files keep their own, as they are about one order.
    The user's Storage blobs and merchants are cleaned up by the `uploader` fixture."""
    start = datetime.now(UTC) - timedelta(seconds=len(names) + 1)
    invoice_ids: list[uuid.UUID] = []
    order_ids: set[uuid.UUID] = set()
    with connect_as_api(stack) as conn:
        key = get_or_create_user_key(conn, settings, user.id)
        for position, name in enumerate(names):
            claimed_at = start + timedelta(seconds=position)
            invoice_id = invoice_row(stack, user, claimed_at=claimed_at)
            if name.startswith(("toing", "swiggy")):  # they already print one order's ID
                outcome = fixture_outcome(name)
            else:
                outcome = outcome_of(name, seed_merchant(), seed_order_id())
            result = run_ingest(
                conn, user, invoice_id, outcome, key, claimed_at=claimed_at, now=claimed_at
            )
            assert result.order_id is not None
            order_ids.add(result.order_id)
            invoice_ids.append(invoice_id)
            pdf = (SYNTH / f"{name}.pdf").read_bytes()
            aad = invoice_aad(InvoiceBlob.PDF, invoice_id, user.id, key.dek_id)
            store.put(storage_path(user.id, invoice_id, claimed_at), seal(key.dek, pdf, aad))
    [order_id] = order_ids
    return SeededOrder(order_id, invoice_ids, key)


def reseal_snapshot(
    stack: Stack, user: TestUser, invoice_id: uuid.UUID, key: UserKey, plaintext: bytes
) -> None:
    """Replaces the invoice's stored snapshot with `plaintext`, sealed as ingest seals one."""
    aad = invoice_aad(InvoiceBlob.SNAPSHOT, invoice_id, user.id, key.dek_id)
    admin_rows(
        stack,
        "update public.invoice_snapshots set ciphertext = %s where invoice_id = %s"
        " returning invoice_id",
        (seal(key.dek, plaintext, aad), invoice_id),
    )


def snapshot_of_seed_order(name: str) -> bytes:
    """The fixture's snapshot as if it printed the seeded order's ID (`seed_order_id`), so a
    replay of it fits a seeded order."""
    outcome = fixture_outcome(name)
    assert outcome.invoice is not None and outcome.snapshot is not None
    printed = outcome.invoice.external_order_id
    assert len(printed) == len(seed_order_id())
    return outcome.snapshot.to_json().replace(printed, seed_order_id()).encode()


# A parser version no parser carries any more: `make_old` marks an invoice as read by it.
OLD_PARSER_VERSION = "zomato-invoice-0.0.0"


def make_old(stack: Stack, *invoice_ids: uuid.UUID) -> None:
    """The invoices were parsed by an older parser (`fsa-jobs reparse` candidates)."""
    for invoice_id in invoice_ids:
        admin_rows(
            stack,
            "update public.invoices set parser_version = %s where id = %s returning id",
            (OLD_PARSER_VERSION, invoice_id),
        )


def drop_snapshot(stack: Stack, invoice_id: uuid.UUID) -> None:
    """The invoice's stored snapshot is gone (its `snapshot_status` stays as it was)."""
    admin_rows(
        stack,
        "delete from public.invoice_snapshots where invoice_id = %s returning invoice_id",
        (invoice_id,),
    )
