"""Real Toing orders, billed in up to three PDFs each, through the whole upload (local only).

Every PDF in ``samples/toing-*`` is uploaded by one user, in shuffled order, some of them twice.
What each bill prints (its order ID and "Invoice Total") is read here from the PDF's plain text,
without the parser, and added up per order; the stored orders must say the same.

Real user data: a failure names counts and field names only.
"""

import random
import re
from collections import defaultdict
from io import BytesIO
from pathlib import Path

import pdfplumber
import pytest
from fastapi.testclient import TestClient
from tests.db_harness import Stack, admin_rows
from tests.upload_support import Uploader, upload

from app.tools.pdf_files import find_pdfs
from app.tools.scorecard import DEFAULT_FOLDER

pytestmark = pytest.mark.db

FOLDERS = sorted(DEFAULT_FOLDER.parent.glob("toing-*"))
BILLS = [pdf for folder in FOLDERS for pdf in find_pdfs(folder)]
UPLOADS_PER_HOUR = 30  # a user's rate limit: the second copies stay below it
_TOTAL = re.compile(r"Invoice Total\s+([\d,]+)\.(\d\d)")
_ORDER_ID = re.compile(r"(?:Order ID:\s*|\()(\d{15})\b")


def printed_bill(pdf: Path) -> tuple[str, int]:
    """(order ID, total in paise), as printed."""
    with pdfplumber.open(BytesIO(pdf.read_bytes())) as document:
        text = document.pages[0].extract_text()
    order_id, total = _ORDER_ID.search(text), _TOTAL.search(text)
    assert order_id is not None and total is not None, "a bill does not print its ID and total"
    return order_id[1], int(total[1].replace(",", "") + total[2])


def test_real_bills_add_up_to_their_orders(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    if not BILLS:
        pytest.skip("SKIPPED: no real Toing bills (samples/toing-* holds no PDFs)")
    expected: defaultdict[str, int] = defaultdict(int)
    for pdf in BILLS:
        order_id, total = printed_bill(pdf)
        expected[order_id] += total
    shuffled = random.Random(1).sample(BILLS, len(BILLS))  # noqa: S311 - a test's order
    again = shuffled[: UPLOADS_PER_HOUR - len(BILLS)][:5]

    user = uploader()
    answers = [upload(api_client, user, pdf.read_bytes()) for pdf in [*shuffled, *again]]

    assert [answer.status_code for answer in answers] == [201] * len(BILLS) + [200] * len(again)
    assert {answer.json()["status"] for answer in answers} == {"parsed"}
    rows = admin_rows(
        stack,
        "select external_order_id, grand_total, platform::text, brand::text, completeness::text,"
        " merchant_name_raw is not null from public.orders where user_id = %s",
        (user.id,),
    )
    stored = {row[0]: row[1] for row in rows}
    matching = sum(stored.get(order_id) == total for order_id, total in expected.items())
    print(f"real Toing orders: {matching} of {len(expected)} match, from {len(BILLS)} bills")
    assert (len(stored), matching) == (len(expected), len(expected))
    assert {row[2:4] for row in rows} == {("swiggy", "toing")}
    assert all(
        has_merchant == (completeness != "fees_only") for *_, completeness, has_merchant in rows
    )
