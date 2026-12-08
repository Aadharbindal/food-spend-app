"""The db test harness: when a `db` test skips or fails, and how a CLI change is reported."""

from __future__ import annotations

import pytest
from tests import db_harness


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
