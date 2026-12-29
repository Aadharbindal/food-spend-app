"""Real invoices through the whole upload, read back as their owner (local only).

Each PDF in ``samples/invoices`` with a golden ``*.expected.json`` is uploaded by a user of its
own through the API (real sandboxed parser, Postgres and Storage). The stored order, its items,
charges, invoice and merchant are then read back through PostgREST with that user's own token
(which also proves row-level security lets the owner read them), rebuilt as an
``ExpectedInvoice`` and compared with the golden field by field, like the parser tests.

Sources of the rebuilt fields: ``orders`` (platform, currency, order id, time, merchant name
and city, total), the user's ``invoices`` row (document kind, brand), ``merchants`` (GSTIN,
FSSAI, state; the merchant table is readable by every signed-in user; a merchant with neither id
has no row, so its golden is compared by name and city only), ``order_items`` and
``order_charges``, and the upload response (review reasons, minus ``new_fingerprint`` as
``comparable`` does).

Real user data: nothing is copied, and neither content nor file names are printed. The test
prints a count line, and a failure names only the sample number and the differing fields (or,
if the golden or the read-back cannot be built, the field paths or the exception type). With no PDFs
present (as on CI) it skips loudly.
"""

from datetime import datetime
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from tests.db_harness import Stack, TestUser
from tests.golden import load_expected
from tests.real.support import (
    SAMPLES,
    charge_order,
    differing_fields,
    sample_problems,
    storable_golden,
    stored_merchant,
)
from tests.upload_support import Uploader, postgrest, postgrest_rows, upload

from app.parsers.models import (
    Brand,
    DocKind,
    Merchant,
    ParsedCharge,
    ParsedItem,
    Platform,
    ReviewReason,
)
from app.parsers.timeutil import Precision
from app.tools.expected import ExpectedInvoice, expected_path

pytestmark = pytest.mark.db


def _fields_of(model: type[ParsedItem] | type[ParsedCharge], row: dict[str, Any]) -> dict[str, Any]:
    return {name: row[name] for name in model.model_fields if name in row}


def _merchant(stack: Stack, user: TestUser, order: dict[str, Any]) -> Merchant | None:
    """A merchant printed with neither GSTIN nor FSSAI has no shared row (``merchant_id`` is
    null); only its name and city, on the order, come back."""
    row = None
    if order["merchant_id"] is not None:
        [row] = postgrest(stack, user, "merchants", order["merchant_id"])
    return stored_merchant(order, row)


def read_back(
    stack: Stack, user: TestUser, order_id: str, review_reasons: list[str]
) -> ExpectedInvoice:
    """The stored order, as the user's own token reads it, in the golden's form."""
    [order] = postgrest(stack, user, "orders", order_id)
    [invoice] = postgrest_rows(stack, user, "invoices", "order_id", order_id)
    rows = postgrest_rows(stack, user, "order_items", "order_id", order_id)
    line_no_of = {row["id"]: row["line_no"] for row in rows}
    items = [
        ParsedItem.model_validate(
            _fields_of(ParsedItem, row)
            | {
                "quantity": Decimal(str(row["quantity"])),
                "parent_line_no": line_no_of.get(row["parent_item_id"]),
            }
        )
        for row in sorted(rows, key=lambda row: row["line_no"])
    ]
    charges = [
        ParsedCharge.model_validate(_fields_of(ParsedCharge, row))
        for row in postgrest_rows(stack, user, "order_charges", "order_id", order_id)
    ]
    return ExpectedInvoice(
        platform=Platform(order["platform"]),
        brand=None if invoice["brand"] is None else Brand(invoice["brand"]),
        doc_kind=DocKind(invoice["doc_kind"]),
        external_order_id=order["external_order_id"],
        ordered_at=datetime.fromisoformat(order["ordered_at"]),
        ordered_at_precision=Precision(order["ordered_at_precision"]),
        merchant=_merchant(stack, user, order),
        items=items,
        charges=sorted(charges, key=charge_order),
        grand_total=order["grand_total"],
        currency=order["currency"],
        review_reasons=[
            reason
            for reason in map(ReviewReason, review_reasons)
            if reason is not ReviewReason.NEW_FINGERPRINT
        ],
    )


def upload_failures(stack: Stack, client: TestClient, user: TestUser, pdf: Path) -> list[str]:
    """What is wrong with one sample's upload: statuses, field names and error types only."""
    response = upload(client, user, pdf.read_bytes())
    body = response.json()
    if response.status_code != 201 or body["status"] != "parsed" or body["review_reasons"]:
        return [f"http={response.status_code} status={body.get('status')}"]
    stored = read_back(stack, user, body["order_id"], body["review_reasons"])
    golden = storable_golden(load_expected(pdf))
    return differing_fields(stored.model_dump(), golden.model_dump())


def test_real_samples_upload_and_read_back(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    if not SAMPLES:
        pytest.skip("SKIPPED: no real samples (samples/invoices holds no PDFs)")
    with_golden = [pdf for pdf in SAMPLES if expected_path(pdf).is_file()]
    # One fresh user per upload: the per-user in-flight cap and hourly rate limit.
    checks = [partial(upload_failures, stack, api_client, uploader()) for _ in with_golden]
    failures = {
        f"sample-{index}": problems
        for index, (check, pdf) in enumerate(zip(checks, with_golden, strict=True), start=1)
        if (problems := sample_problems(check, pdf))
    }
    matching = len(with_golden) - len(failures)
    print(f"real samples uploaded and read back: {matching} of {len(with_golden)} match")
    assert with_golden, "no sample has a golden"
    assert not failures, failures
