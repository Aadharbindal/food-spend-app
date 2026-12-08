"""Pins the database enums in the enums migration to the parser's Python enums.

The parser's strings are written to the database as they are, so a value added, removed or
reordered on one side only would break inserts (or silently reorder sorting). This test
reads the migration file directly, so it needs no running database.
"""

import re
import typing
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
from app.parsers.pipeline import ErrorCode, OutcomeStatus, SnapshotStatus
from app.parsers.timeutil import Precision

MIGRATIONS = Path(__file__).resolve().parents[3] / "supabase" / "migrations"
# `create type public.<name> as enum ('a', 'b', ...);`, possibly over several lines.
ENUM_DEFINITION = re.compile(r"create\s+type\s+public\.(\w+)\s+as\s+enum\s*\(([^)]*)\)", re.I)
ENUM_VALUE = re.compile(r"'([^']*)'")


def _values(enum: type[StrEnum]) -> list[str]:
    return [member.value for member in enum]


ADD_VALUE = re.compile(
    r"alter\s+type\s+public\.(\w+)\s+add\s+value\s+(?:if\s+not\s+exists\s+)?'([^']*)'"
    r"(?:\s+(before|after)\s+'([^']*)')?",
    re.I,
)
LINE_COMMENT = re.compile(r"--[^\n]*")


def fold_enums(migrations: dict[str, str]) -> dict[str, list[str]]:
    """Enum values after replaying every migration in filename (= timestamp) order.

    `create type ... as enum` starts an enum; `alter type ... add value` appends a value, or
    inserts it before/after an existing one, as Postgres does.
    """
    enums: dict[str, list[str]] = {}
    for _, sql in sorted(migrations.items()):
        sql = LINE_COMMENT.sub("", sql)
        for name, body in ENUM_DEFINITION.findall(sql):
            enums[name] = ENUM_VALUE.findall(body)
        for name, value, position, neighbour in ADD_VALUE.findall(sql):
            values = enums[name]
            if value in values:  # `add value if not exists` on a value that is already there
                continue
            if not position:
                values.append(value)
            else:
                index = values.index(neighbour) + (position.lower() == "after")
                values.insert(index, value)
    return enums


def _db_enums() -> dict[str, list[str]]:
    return fold_enums(_read_migrations())


def _read_migrations() -> dict[str, str]:
    return {path.name: path.read_text(encoding="utf-8") for path in MIGRATIONS.glob("*.sql")}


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
    "invoice_status": ["processing", *typing.get_args(OutcomeStatus)],
    "discount_funder": _values(DiscountFunder),
}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_db_enum_matches_parser(name: str) -> None:
    assert _db_enums().get(name) == EXPECTED[name]


def test_fold_enums_applies_later_add_value_statements_in_filename_order() -> None:
    migrations = {
        # Deliberately listed out of order: the fold sorts by filename.
        "3_swiggy.sql": "ALTER TYPE public.platform ADD VALUE 'swiggy';  -- appended",
        "1_enums.sql": "create type public.platform as enum ('zomato'); "
        "create type public.colour as enum ('red', 'blue');",
        "4_colour.sql": "alter type public.colour add value if not exists 'green' before 'blue'; "
        "alter type public.colour add value if not exists 'red';",
        "2_tables.sql": "create table public.t (id int); -- create type public.x as enum ('no')",
    }
    assert fold_enums(migrations) == {
        "platform": ["zomato", "swiggy"],
        "colour": ["red", "green", "blue"],
    }


def test_the_pinned_enums_exist_in_the_migrations() -> None:
    assert set(EXPECTED) <= set(_db_enums())


def test_parser_has_no_conflicting_invoice_yet() -> None:
    # If the parser ever gains this reason, drop the manual addition in EXPECTED.
    assert "conflicting_invoice" not in _values(ReviewReason)
