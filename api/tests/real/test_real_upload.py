"""Real invoices through the whole upload, read back as their owner (local only).

Each PDF in ``samples/invoices`` with a golden ``*.expected.json`` is uploaded by a user of its
own through the API (real sandboxed parser, Postgres and Storage). The order, items and charges
are then read back through PostgREST with that user's own token, which also proves row-level
security lets the owner read them, and compared with the golden.

Real user data: nothing is copied, and neither content nor file names are printed. The test
prints a count line and a failure names only the sample number and the differing fields. With no
PDFs present (as on CI) it skips loudly.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from tests.db_harness import Stack, TestUser
from tests.golden import load_expected
from tests.real.test_real_samples import SAMPLES
from tests.upload_support import Uploader, postgrest, postgrest_rows, upload

from app.parsers.models import ParsedCharge, ParsedItem
from app.tools.expected import ExpectedInvoice, expected_path

pytestmark = pytest.mark.db


def _fields_of(model: type[ParsedItem] | type[ParsedCharge], row: dict[str, Any]) -> dict[str, Any]:
    return {name: row[name] for name in model.model_fields if name in row}


def read_back(stack: Stack, user: TestUser, order_id: str) -> dict[str, Any]:
    """The stored order in the golden's form, as the user's own token reads it."""
    [order] = postgrest(stack, user, "orders", order_id)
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
    return {
        "external_order_id": order["external_order_id"],
        "ordered_at": datetime.fromisoformat(order["ordered_at"]),
        "ordered_at_precision": order["ordered_at_precision"],
        "merchant_name_raw": order["merchant_name_raw"],
        "grand_total": order["grand_total"],
        "items": items,
        # Charges have no line number: compared in a fixed order.
        "charges": sorted(charges, key=lambda charge: charge.model_dump_json()),
    }


def differing_fields(stored: dict[str, Any], golden: ExpectedInvoice) -> list[str]:
    expected = {
        "external_order_id": golden.external_order_id,
        "ordered_at": golden.ordered_at,
        "ordered_at_precision": None
        if golden.ordered_at_precision is None
        else golden.ordered_at_precision.value,
        "merchant_name_raw": None if golden.merchant is None else golden.merchant.name_raw,
        "grand_total": golden.grand_total,
        "items": golden.items,
        "charges": sorted(golden.charges, key=lambda charge: charge.model_dump_json()),
    }
    return sorted(name for name, value in expected.items() if stored[name] != value)


def upload_failures(
    stack: Stack, client: TestClient, user: TestUser, pdf_bytes: bytes, golden: ExpectedInvoice
) -> list[str]:
    response = upload(client, user, pdf_bytes)
    body = response.json()
    if response.status_code != 201 or body["status"] != "parsed" or body["review_reasons"]:
        return [f"http={response.status_code} status={body.get('status')}"]
    return differing_fields(read_back(stack, user, body["order_id"]), golden)


def test_real_samples_upload_and_read_back(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    if not SAMPLES:
        pytest.skip("SKIPPED: no real samples (samples/invoices holds no PDFs)")
    with_golden = [pdf for pdf in SAMPLES if expected_path(pdf).is_file()]
    failures = {
        f"sample-{index}": problems
        for index, pdf in enumerate(with_golden, start=1)
        # One fresh user per upload: the per-user in-flight cap and hourly rate limit.
        if (
            problems := upload_failures(
                stack, api_client, uploader(), pdf.read_bytes(), load_expected(pdf)
            )
        )
    }
    matching = len(with_golden) - len(failures)
    print(f"real samples uploaded and read back: {matching} of {len(with_golden)} match")
    assert with_golden, "no sample has a golden"
    assert not failures, failures
