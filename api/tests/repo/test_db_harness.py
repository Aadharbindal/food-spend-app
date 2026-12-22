"""The db test harness: when a `db` test skips or fails, and how a CLI change is reported."""

from __future__ import annotations

import os
import uuid

import pytest
from tests import db_harness
from tests.db_harness import (
    MakeUser,
    Stack,
    TestUser,
    admin_rows,
    delete_merchants,
    delete_merchants_named_only_by,
    random_gstin,
    users_made_by,
)


@pytest.mark.parametrize(
    ("value", "fails"), [(None, False), ("0", False), ("", False), ("1", True)]
)
def test_require_db_counts_as_set_only_when_1(
    monkeypatch: pytest.MonkeyPatch, value: str | None, fails: bool
) -> None:
    monkeypatch.setattr(db_harness, "load_stack", lambda: None)  # fault: stack unreachable
    if value is None:
        monkeypatch.delenv(db_harness.REQUIRE_DB_ENV, raising=False)
    else:
        monkeypatch.setenv(db_harness.REQUIRE_DB_ENV, value)
    expected = pytest.fail.Exception if fails else pytest.skip.Exception
    with pytest.raises(expected):
        db_harness.require_stack()


def test_missing_status_key_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    status = {
        "API_URL": "http://127.0.0.1:1",
        "DB_URL": "postgresql://x",
        "PUBLISHABLE_KEY": "p",
        "JWT_SECRET": "j",
    }  # SECRET_KEY missing, as if a CLI upgrade renamed it
    monkeypatch.setattr(db_harness, "_supabase_status", lambda: status)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        db_harness.load_stack.__wrapped__()


class _FlakyAdmin:
    """An Auth admin whose delete fails for one user; it records every delete (of a user, and of
    a ledger entry) it was asked for."""

    def __init__(self, failing: int) -> None:
        self._failing = failing
        self.made: list[uuid.UUID] = []
        self.deleted: list[uuid.UUID] = []
        self.unledgered: list[uuid.UUID] = []

    def create_user(
        self, *, aud: str | None = None, role: str | None = None, email: str | None = None
    ) -> TestUser:
        user_id = uuid.uuid4()
        self.made.append(user_id)
        return TestUser(id=user_id, email=f"{user_id}@example.com", token="")  # never sent

    def delete_user(self, user_id: uuid.UUID) -> None:
        self.deleted.append(user_id)
        if user_id == self.made[self._failing]:
            raise RuntimeError("Auth admin unavailable")

    def remove_ledger_entry(self, user_id: uuid.UUID) -> None:
        self.unledgered.append(user_id)


def test_users_made_by_deletes_every_user_even_if_one_delete_fails() -> None:
    admin = _FlakyAdmin(failing=1)
    with pytest.raises(RuntimeError, match="unavailable"), users_made_by(admin) as make:
        for _ in range(3):
            make()
    assert sorted(admin.deleted) == sorted(admin.made)
    assert sorted(admin.unledgered) == sorted(admin.made)


def _merchant(stack: Stack) -> uuid.UUID:
    [(merchant_id,)] = admin_rows(
        stack,
        "insert into public.merchants (platform, gstin) values ('zomato', %s) returning id",
        (random_gstin(),),
    )
    return merchant_id


def _report(stack: Stack, merchant_id: uuid.UUID, user: TestUser) -> None:
    admin_rows(
        stack,
        "insert into public.merchant_name_reports (merchant_id, user_id, name_normalised)"
        " values (%s, %s, 'test kitchen') returning id",
        (merchant_id, user.id),
    )


def _order(stack: Stack, merchant_id: uuid.UUID, user: TestUser) -> None:
    admin_rows(
        stack,
        "insert into public.orders (user_id, platform, external_order_id, currency, merchant_id,"
        " ordered_at, ordered_at_precision, completeness, item_total, discount_total, fee_total,"
        " tax_total, grand_total)"
        " values (%s, 'zomato', %s, 'INR', %s, now(), 'minute', 'complete', 0, 0, 0, 0, 0)"
        " returning id",
        (user.id, os.urandom(6).hex(), merchant_id),
    )


def _existing(stack: Stack, merchant_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    rows = admin_rows(stack, "select id from public.merchants where id = any(%s)", (merchant_ids,))
    return {row[0] for row in rows}


@pytest.mark.db
def test_only_merchants_no_one_else_names_are_deleted(stack: Stack, make_user: MakeUser) -> None:
    mine, other = make_user(), make_user()
    reported, ordered, shared, theirs = (_merchant(stack) for _ in range(4))
    _report(stack, reported, mine)
    _order(stack, ordered, mine)
    _order(stack, shared, mine)
    _report(stack, shared, other)
    _report(stack, theirs, other)
    try:
        delete_merchants_named_only_by(stack, [mine.id])

        assert _existing(stack, [reported, ordered, shared, theirs]) == {shared, theirs}
    finally:
        delete_merchants(stack, [reported, ordered, shared, theirs])
