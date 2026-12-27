"""What each user of the vault may do (`supabase/hosted/vault.sql`), as Postgres enforces it.

The file is for the hosted vault project, so it is applied here inside a transaction that is
rolled back. Storage's own API asks Postgres the same questions with the same role and claims."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import LiteralString

import psycopg
import pytest
from tests.db_harness import Stack

from app.db.pool import Conn

pytestmark = pytest.mark.db

RULES = (Path(__file__).resolve().parents[3] / "supabase/hosted/vault.sql").read_text("utf-8")
# Without its own begin and commit, so that this test's transaction holds it.
STATEMENTS = RULES.replace("\nbegin;\n", "\n").replace("\ncommit;\n", "\n").encode()

ENTRY = ("deletion-ledger", "entry", "1 day")
NEW_BACKUP = ("backups", "new", "1 day")
OLD_BACKUP = ("backups", "old", "8 days")
OBJECTS = (ENTRY, NEW_BACKUP, OLD_BACKUP)

ON_ONE_OBJECT: dict[str, LiteralString] = {
    "see": "select 1 from storage.objects where bucket_id = %s and name = %s",
    "change": "update storage.objects set metadata = '{}' where bucket_id = %s and name = %s",
    "remove": "delete from storage.objects where bucket_id = %s and name = %s",
}


@pytest.fixture
def vault(stack: Stack) -> Iterator[Conn]:
    """The admin's connection with the rules applied and one object of each kind."""
    with psycopg.connect(stack.postgres_url) as conn:
        try:
            conn.execute(STATEMENTS)
            for bucket, name, age in OBJECTS:
                conn.execute(
                    "insert into storage.objects (bucket_id, name, created_at)"
                    " values (%s, %s, now() - %s::interval)",
                    (bucket, name, age),
                )
            yield conn
        finally:
            conn.rollback()


def _allowed(conn: Conn, role: str | None, sql: LiteralString, values: tuple[str, ...]) -> bool:
    """Whether a signed-in user with this `vault_role` changes or sees a row with `sql`."""
    metadata = {} if role is None else {"vault_role": role}
    claims = {"sub": str(uuid.uuid4()), "role": "authenticated", "app_metadata": metadata}
    with conn.transaction(force_rollback=True):
        conn.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))
        # Storage's API sets this too: without it no row of storage.objects may be deleted.
        conn.execute("select set_config('storage.allow_delete_query', 'true', true)")
        conn.execute("set local role authenticated")
        try:
            with conn.transaction():
                return conn.execute(sql, values).rowcount > 0
        except psycopg.errors.InsufficientPrivilege:
            return False


def _may(conn: Conn, role: str | None) -> set[str]:
    may: set[str] = set()
    for bucket in ("deletion-ledger", "backups"):
        insert = "insert into storage.objects (bucket_id, name) values (%s, 'added')"
        if _allowed(conn, role, insert, (bucket,)):
            may.add(f"add {bucket}")
    for bucket, name, _ in OBJECTS:
        for verb, sql in ON_ONE_OBJECT.items():
            if _allowed(conn, role, sql, (bucket, name)):
                may.add(f"{verb} {name}")
    return may


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        ("api", {"add deletion-ledger"}),
        ("jobs", {"add deletion-ledger", "see entry", "remove entry", "see old", "remove old"}),
        ("backup", {"add backups"}),
        ("other", set[str]()),
        (None, set[str]()),
    ],
)
def test_what_each_vault_user_may_do(vault: Conn, role: str | None, expected: set[str]) -> None:
    assert _may(vault, role) == expected


def test_the_buckets_are_private_and_the_file_can_run_twice(vault: Conn) -> None:
    vault.execute(STATEMENTS)
    buckets = vault.execute(
        "select id, public, file_size_limit, allowed_mime_types from storage.buckets"
        " where id in ('backups', 'deletion-ledger') order by id"
    ).fetchall()
    assert buckets == [
        ("backups", False, 50_000_000, ["application/octet-stream"]),
        ("deletion-ledger", False, 256, ["application/json"]),
    ]
