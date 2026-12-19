"""The data-rights routes over the whole catalog (M2c-1 spec 7.2, 7.3 and 7.11).

Every test fills every table of `EXPORT_REGISTRY` for its users first (`populate_every_table`),
so a table added later without export or deletion support fails here: the export must hold each
`Rows` table, the account's deletion must leave no row in any registry table, and no route may
let one user read, change or delete another user's rows. Uploads are real API uploads whose
parse is stubbed (`parsed_upload`) to name a merchant of the test's own, which is deleted after
the test even when the account is gone. The only other fakes are the clock and the fault hook.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

import pytest
from fastapi.testclient import TestClient
from tests.api.account_support import (
    NO_FAULT,
    account_state,
    assert_account_deleted,
    auth_email,
    delete_me,
    populated_user,
    registry_rows,
)
from tests.api.support import assert_error
from tests.db_harness import Stack, TestUser, admin_rows, auth_headers
from tests.upload_support import Uploader, created

from app.config import Settings
from app.db.deletion import DELETION_STEPS
from app.db.export import EXPORT_REGISTRY, Excluded, Rows

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("parsed_upload")]

# Key material: never anywhere in the export.
KEY_COLUMNS = {"ciphertext", "wrapped_dek", "dek_id"}
# The consent_audit columns the export omits, written out on purpose.
OMITTED_AUDIT_COLUMNS = {"subject_hash", "hmac_key_id"}
# The invoice columns the export omits (`EXPORT_REGISTRY["invoices"]`), written out on purpose.
OMITTED_INVOICE_COLUMNS = {"layout_fingerprint", "storage_path"}


def keys_anywhere(value: object) -> set[str]:
    """Every object key anywhere in a JSON value, at any depth."""
    if isinstance(value, dict):
        entries = cast(dict[str, object], value)
        return set(entries) | {key for child in entries.values() for key in keys_anywhere(child)}
    if isinstance(value, list):
        return {key for child in cast(list[object], value) for key in keys_anywhere(child)}
    return set()


def auth_email_of(settings: Settings, user: TestUser) -> str:
    """The email Auth holds for the user now, read through the Auth admin API."""
    email = auth_email(settings, user)
    assert email is not None
    return email


def ids_of(stack: Stack, user: TestUser) -> set[str]:
    """The user's id and the id of every row they hold in a registry table."""
    rows = registry_rows(stack, user)
    return {str(user.id)} | {row["id"] for table in rows.values() for row in table if "id" in row}


# --- the export ----------------------------------------------------------------------------


def test_export_holds_every_rows_table(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    user, other = (populated_user(api_client, stack, uploader) for _ in range(2))

    r = api_client.get("/v1/me/export", headers=auth_headers(user))

    assert r.status_code == 200
    body = r.json()
    tables = body["tables"]
    for name, rule in EXPORT_REGISTRY.items():
        if isinstance(rule, Rows):
            assert tables[name], name
        else:
            assert isinstance(rule, Excluded)
            assert name not in tables
    assert not KEY_COLUMNS & keys_anywhere(body)
    assert body["consent_audit"]
    assert not OMITTED_AUDIT_COLUMNS & keys_anywhere(body["consent_audit"])
    for invoice in tables["invoices"]:
        assert not OMITTED_INVOICE_COLUMNS & invoice.keys()
        if invoice["snapshot_status"] == "stored":
            assert invoice["snapshot"] is not None
    others = [other_id for other_id in ids_of(stack, other) if other_id in r.text]
    assert not others, others


# --- deleting the account ------------------------------------------------------------------


@pytest.mark.parametrize("runs", [1, 2])
def test_delete_me_leaves_nothing_for_any_registry_table(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    runs: int,
) -> None:
    """A second call, once everything is gone, answers 204 too and changes nothing."""
    user = populated_user(api_client, stack, uploader)
    email = auth_email_of(stack_settings, user)

    for _ in range(runs):
        assert delete_me(api_client, user).status_code == 204

    assert_account_deleted(stack, stack_settings, user, email)


@pytest.mark.parametrize("step", DELETION_STEPS)
def test_delete_me_fault_after_each_step_then_retry_finishes(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    fail_after: Callable[[str], None],
    step: str,
) -> None:
    user = populated_user(api_client, stack, uploader)
    email = auth_email_of(stack_settings, user)
    fail_after(step)

    assert_error(delete_me(api_client, user), 500, "internal_error")
    fail_after(NO_FAULT)
    assert delete_me(api_client, user).status_code == 204

    assert_account_deleted(stack, stack_settings, user, email)


# --- one user against another's data -------------------------------------------------------


def test_user_a_cannot_touch_user_bs_data(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    """User A's token on user B's IDs (on B's rows, and B's item and charge named in a PATCH of
    A's own order) is answered as for missing rows, and B holds exactly what
    they held before, rows and blobs."""
    user_a = uploader()
    a_order = created(api_client, user_a)["order_id"]
    user_b = populated_user(api_client, stack, uploader)
    [(b_invoice, b_order)] = admin_rows(
        stack, "select id, order_id from public.invoices where user_id = %s", (user_b.id,)
    )
    [(b_item,)] = admin_rows(
        stack, "select id from public.order_items where order_id = %s", (b_order,)
    )
    [(b_charge,), *_] = admin_rows(
        stack,
        "select id from public.order_charges where order_id = %s and kind <> 'discount'"
        " order by created_at, id",
        (b_order,),
    )
    before = account_state(stack, user_b)

    responses = {
        "view pdf": api_client.get(f"/v1/invoices/{b_invoice}/pdf", headers=auth_headers(user_a)),
        "delete invoice": api_client.delete(
            f"/v1/invoices/{b_invoice}", headers=auth_headers(user_a)
        ),
        "delete order": api_client.delete(f"/v1/orders/{b_order}", headers=auth_headers(user_a)),
        "patch order": api_client.patch(
            f"/v1/orders/{b_order}",
            json={"merchant_name_raw": "Mine now"},
            headers=auth_headers(user_a),
        ),
        "feedback": api_client.post(
            "/v1/feedback",
            json={"invoice_id": str(b_invoice), "pin_pdf": True},
            headers=auth_headers(user_a),
        ),
        "patch item": api_client.patch(
            f"/v1/orders/{a_order}",
            json={"items": [{"id": str(b_item), "quantity": 2}]},
            headers=auth_headers(user_a),
        ),
        "patch charge": api_client.patch(
            f"/v1/orders/{a_order}",
            json={"charges": [{"id": str(b_charge), "amount": 1}]},
            headers=auth_headers(user_a),
        ),
    }

    for name, response in responses.items():
        assert response.status_code == 404, name
        assert_error(response, 404, "not_found")
    assert account_state(stack, user_b) == before
