"""Pins the database enums in the enums migration to the parser's Python enums.

The parser's strings are written to the database as they are, so a value added, removed or
reordered on one side only would break inserts (or silently reorder sorting). This test
reads the migration file directly, so it needs no running database.
"""

import re
from enum import StrEnum
from pathlib import Path

import pytest

from app.parsers.models import (
    ChargeKind,
    DiscountFunder,
    DocKind,
    LineKind,
    Platform,
    ReviewReason,
    TaxComponent,
)
from app.parsers.pipeline import ErrorCode, SnapshotStatus
from app.parsers.timeutil import Precision

MIGRATIONS = Path(__file__).resolve().parents[3] / "supabase" / "migrations"
# `create type public.<name> as enum ('a', 'b', ...);`, possibly over several lines.
ENUM_DEFINITION = re.compile(r"create\s+type\s+public\.(\w+)\s+as\s+enum\s*\(([^)]*)\)", re.I)
ENUM_VALUE = re.compile(r"'([^']*)'")


def _values(enum: type[StrEnum]) -> list[str]:
    return [member.value for member in enum]


def _db_enums() -> dict[str, list[str]]:
    (migration,) = MIGRATIONS.glob("*_enums.sql")
    sql = migration.read_text(encoding="utf-8")
    return {name: ENUM_VALUE.findall(body) for name, body in ENUM_DEFINITION.findall(sql)}


# DB enum name -> the values it must hold, in order. Deliberate differences from the parser:
# - doc_kind has no platform_fee_invoice: a standalone platform page is refused (M2 design 7.4).
# - review_reason adds conflicting_invoice, set by the API's order merge (M2 design 7.3).
EXPECTED = {
    "platform": _values(Platform),
    "doc_kind": [v for v in _values(DocKind) if v != DocKind.PLATFORM_FEE_INVOICE],
    "error_code": _values(ErrorCode),
    "review_reason": [*_values(ReviewReason), "conflicting_invoice"],
    "snapshot_status": _values(SnapshotStatus),
    "time_precision": _values(Precision),
    "line_kind": _values(LineKind),
    "charge_kind": _values(ChargeKind),
    "tax_component": _values(TaxComponent),
    "discount_funder": _values(DiscountFunder),
}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_db_enum_matches_parser(name: str) -> None:
    assert _db_enums().get(name) == EXPECTED[name]


# Types are defined only in the enums migration, which the pin above reads. A later migration
# that creates a type or adds an enum value fails this guard on purpose: extend the pin to read
# it (and update the parser enum) in the same change, so no value slips in unpinned.
TYPE_CHANGE = re.compile(r"\b(create\s+type|alter\s+type\s+\S+\s+add\s+value)\b", re.I)
LINE_COMMENT = re.compile(r"--[^\n]*")


def type_changes_outside_enums(migrations: dict[str, str]) -> list[str]:
    """Names of the migrations, other than the enums one, that create a type or add an enum
    value (SQL line comments ignored)."""
    return sorted(
        name
        for name, sql in migrations.items()
        if not name.endswith("_enums.sql") and TYPE_CHANGE.search(LINE_COMMENT.sub("", sql))
    )


def test_no_migration_but_the_enums_one_changes_types() -> None:
    migrations = {path.name: path.read_text(encoding="utf-8") for path in MIGRATIONS.glob("*.sql")}
    assert type_changes_outside_enums(migrations) == []


def test_type_change_guard_flags_create_and_add_value_only() -> None:
    migrations = {
        "1_enums.sql": "create type public.platform as enum ('zomato');",
        "2_tables.sql": "create table public.t (id int); -- create type in a comment is fine",
        "3_add.sql": "ALTER TYPE public.platform\n  ADD VALUE 'swiggy';",
        "4_new.sql": "create type public.colour as enum ('red');",
        "5_domain.sql": "create domain public.d as text;",
    }
    assert type_changes_outside_enums(migrations) == ["3_add.sql", "4_new.sql"]


def test_parser_has_no_conflicting_invoice_yet() -> None:
    # If the parser ever gains this reason, drop the manual addition in EXPECTED.
    assert "conflicting_invoice" not in _values(ReviewReason)
