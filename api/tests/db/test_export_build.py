"""`app.db.export` (M2c-1 spec 7.2 and 7.11): the catalog-driven export, against the real
database as the API role. The route's headers, event and guards are in
`tests/api/test_export_route.py`."""

from __future__ import annotations

import base64
import json
import os
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import SecretStr
from tests.db_harness import MerchantKey, Stack, TestUser, admin_rows
from tests.order_support import COMBINED, invoice_row, new_order_id, outcome_of, run_ingest
from tests.upload_support import Uploader

from app.api.consent import record_consent
from app.config import KEY_BYTES, Settings
from app.crypto.keys import UserKeyMissing, get_or_create_user_key
from app.db import export as export_module
from app.db.export import (
    EXPORT_REGISTRY,
    Excluded,
    Rows,
    UnregisteredTables,
    build_export,
    user_tables,
)
from app.db.pool import Conn
from app.identity import subject_hash
from app.parsers.models import Merchant
from app.parsers.pipeline import ParseOutcome

pytestmark = pytest.mark.db


def export_of(conn: Conn, user: TestUser, settings: Settings) -> dict[str, Any]:
    return build_export(conn, user.caller(), settings, email=user.email, now=datetime.now(UTC))


def ingest_order(
    stack: Stack, conn: Conn, settings: Settings, user: TestUser, merchant: Merchant
) -> tuple[str, ParseOutcome]:
    """(invoice ID, outcome): one of the user's orders, ingested with the user's own key."""
    key = get_or_create_user_key(conn, settings, user.id)
    outcome = outcome_of(COMBINED, merchant, new_order_id())
    invoice_id = invoice_row(stack, user)
    run_ingest(conn, user, invoice_id, outcome, key)
    return str(invoice_id), outcome


def merchant_named(merchant_key: MerchantKey, name: str) -> Merchant:
    gstin, fssai = merchant_key()
    return Merchant(name_raw=name, gstin=gstin, fssai=fssai, city=None, state=None)


def random_hmac_key() -> SecretStr:
    return SecretStr(base64.b64encode(os.urandom(KEY_BYTES)).decode())


# --- the registry --------------------------------------------------------------------------


def test_registry_covers_every_user_table(api_conn: Conn) -> None:
    catalog = user_tables(api_conn)
    registered = set(EXPORT_REGISTRY)
    assert registered == catalog, (
        f"not in EXPORT_REGISTRY: {sorted(catalog - registered)}; "
        f"no such user table: {sorted(registered - catalog)}"
    )


def test_rows_tables_have_the_export_order_columns(api_conn: Conn) -> None:
    """The export orders every table by its rule's `order_by` columns: a table without them
    would fail the export at run time instead of here."""
    rows_rules = {name: rule for name, rule in EXPORT_REGISTRY.items() if isinstance(rule, Rows)}
    found = api_conn.execute(
        "select table_name, array_agg(column_name::text) from information_schema.columns"
        " where table_schema = 'public' and table_name = any(%s) group by table_name",
        (sorted(rows_rules),),
    ).fetchall()
    columns = {table: set(names) for table, names in found}
    missing = {t: set(rule.order_by) - columns.get(t, set()) for t, rule in rows_rules.items()}
    assert not {t: m for t, m in missing.items() if m}


def test_registry_reasons_are_written() -> None:
    excluded = [rule for rule in EXPORT_REGISTRY.values() if isinstance(rule, Excluded)]
    assert excluded
    assert all(rule.reason.strip() for rule in excluded)


def test_invoices_omit_internal_columns() -> None:
    """A hash the user cannot use (pre-flight F15) and the internal Storage object path are not
    exported; `sha256` is (it lets the user match a file they hold)."""
    assert EXPORT_REGISTRY["invoices"] == Rows(
        omit=frozenset({"layout_fingerprint", "storage_path"})
    )


def test_a_table_missing_from_the_registry_fails_the_export(
    api_conn: Conn,
    stack_settings: Settings,
    uploader: Uploader,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The export fails closed: a new table is never silently left out (pre-flight F5)."""
    user = uploader()
    registry = {name: rule for name, rule in EXPORT_REGISTRY.items() if name != "events"}
    monkeypatch.setattr(export_module, "EXPORT_REGISTRY", registry)

    with pytest.raises(UnregisteredTables, match="events"):
        export_of(api_conn, user, stack_settings)


# --- content -------------------------------------------------------------------------------


def test_every_rows_table_is_exported(
    api_conn: Conn, stack_settings: Settings, uploader: Uploader
) -> None:
    user = uploader()

    export = export_of(api_conn, user, stack_settings)

    assert export["schema_version"] == 1
    assert export["account"] == {"email": user.email}
    rows_tables = {name for name, rule in EXPORT_REGISTRY.items() if isinstance(rule, Rows)}
    assert set(export["tables"]) == rows_tables
    [profile] = export["tables"]["profiles"]
    assert profile["id"] == str(user.id)


def test_snapshot_is_decrypted_under_its_invoice(
    stack: Stack,
    api_conn: Conn,
    stack_settings: Settings,
    uploader: Uploader,
    merchant_key: MerchantKey,
) -> None:
    user = uploader()
    merchant = merchant_named(merchant_key, "Snapshot Kitchen")
    invoice_id, outcome = ingest_order(stack, api_conn, stack_settings, user, merchant)
    assert outcome.snapshot is not None

    export = export_of(api_conn, user, stack_settings)

    [invoice] = export["tables"]["invoices"]
    assert invoice["id"] == invoice_id
    assert invoice["snapshot"] == json.loads(outcome.snapshot.to_json())
    assert "layout_fingerprint" not in invoice
    assert "storage_path" not in invoice
    assert "sha256" in invoice
    [order] = export["tables"]["orders"]
    assert order["merchant_name_raw"] == "Snapshot Kitchen"
    assert [m["id"] for m in export["merchants"]] == [order["merchant_id"]]
    assert {item["order_id"] for item in export["tables"]["order_items"]} == {order["id"]}


def test_an_invoice_without_a_snapshot_exports_null(
    stack: Stack, api_conn: Conn, stack_settings: Settings, uploader: Uploader
) -> None:
    user = uploader()
    invoice_id = invoice_row(stack, user, status="failed")

    export = export_of(api_conn, user, stack_settings)

    [invoice] = export["tables"]["invoices"]
    assert invoice["id"] == str(invoice_id)
    assert invoice["snapshot"] is None


def test_snapshots_without_a_user_key_fail_the_export(
    stack: Stack,
    api_conn: Conn,
    stack_settings: Settings,
    uploader: Uploader,
    merchant_key: MerchantKey,
) -> None:
    """A stored snapshot that nothing can open is an error, never a silent null."""
    user = uploader()
    ingest_order(stack, api_conn, stack_settings, user, merchant_named(merchant_key, "Kitchen"))
    admin_rows(stack, "delete from public.user_keys where user_id = %s returning 1", (user.id,))

    with pytest.raises(UserKeyMissing):
        export_of(api_conn, user, stack_settings)


def test_consent_audit_found_under_an_old_hmac_key(
    api_conn: Conn, stack_settings: Settings, uploader: Uploader
) -> None:
    user = uploader()
    old_key = random_hmac_key()
    under_old = stack_settings.model_copy(
        update={"consent_hmac_keys": {"old": old_key}, "active_hmac_kid": "old"}
    )
    record_consent(api_conn, user.caller(), under_old, now=datetime.now(UTC))
    rotated = stack_settings.model_copy(
        update={
            "consent_hmac_keys": {"old": old_key, "new": random_hmac_key()},
            "active_hmac_kid": "new",
        }
    )

    export = export_of(api_conn, user, rotated)

    [row] = export["consent_audit"]
    assert row["notice_version"] == under_old.consent_notice_version
    assert row["age_confirmed"] is True
    assert "subject_hash" not in row
    assert "hmac_key_id" not in row


_FORMER_ACCOUNT_AUDIT = """
insert into public.consent_audit
  (subject_hash, hmac_key_id, notice_version, age_confirmed, granted_at, account_deleted_at,
   created_at)
values (%s, %s, 'a former notice', true, now() - interval '3 days', %s,
        now() - interval '3 days')
returning id
"""


@pytest.mark.parametrize(
    "deleted_via_api", [True, False], ids=["marked deleted", "deleted outside the api"]
)
def test_a_former_accounts_consent_audit_is_not_exported(
    stack: Stack,
    api_conn: Conn,
    stack_settings: Settings,
    uploader: Uploader,
    deleted_via_api: bool,
) -> None:
    """An earlier account with the same email (deleted, then the address signed up again) left
    rows under the same subject hash: they are not this account's and never appear (7.1)."""
    user = uploader()
    kid, subject = subject_hash(stack_settings, user.email)
    deleted_at = datetime.now(UTC) - timedelta(days=2) if deleted_via_api else None
    [(former_id,)] = admin_rows(stack, _FORMER_ACCOUNT_AUDIT, (subject, kid, deleted_at))
    record_consent(api_conn, user.caller(), stack_settings, now=datetime.now(UTC))

    export = export_of(api_conn, user, stack_settings)

    [own] = export["consent_audit"]
    assert own["notice_version"] == stack_settings.consent_notice_version
    assert str(former_id) not in json.dumps(export, default=str)


def test_other_users_rows_never_appear(
    stack: Stack,
    api_conn: Conn,
    stack_settings: Settings,
    uploader: Uploader,
    merchant_key: MerchantKey,
) -> None:
    a, b = uploader(), uploader()
    ingest_order(stack, api_conn, stack_settings, a, merchant_named(merchant_key, "Kitchen A"))
    b_invoice, _ = ingest_order(
        stack, api_conn, stack_settings, b, merchant_named(merchant_key, "Kitchen Bee")
    )
    record_consent(api_conn, b.caller(), stack_settings, now=datetime.now(UTC))
    [(b_order, b_merchant)] = admin_rows(
        stack,
        "select o.id, o.merchant_id from public.orders o"
        " join public.invoices i on i.order_id = o.id where i.id = %s",
        (b_invoice,),
    )
    _, b_subject = subject_hash(stack_settings, b.email)
    [(b_audit,)] = admin_rows(
        stack, "select id from public.consent_audit where subject_hash = %s", (b_subject,)
    )

    dumped = json.dumps(export_of(api_conn, a, stack_settings), default=str)

    foreign_values = (b_invoice, b_order, b_merchant, b_audit, b.id, b.email, "Kitchen Bee")
    for foreign in map(str, foreign_values):
        assert foreign not in dumped
    assert "Kitchen A" in dumped
