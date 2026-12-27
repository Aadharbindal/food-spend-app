"""The hosted timers (`supabase/hosted/schedules.sql`), applied in a transaction that is rolled
back: nothing is ever called, because pg_net sends a request only after the commit."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from pydantic import SecretStr
from tests.db_harness import Stack

from app.db.pool import Conn
from app.jobs.server import GROUPS, signature

pytestmark = pytest.mark.db

FILE = Path(__file__).resolve().parents[3] / "supabase/hosted/schedules.sql"
# Without its own begin and commit, so that this test's transaction holds it.
STATEMENTS = (
    FILE.read_text("utf-8").replace("\nbegin;\n", "\n").replace("\ncommit;\n", "\n").encode()
)
URL = "https://jobs.example.test"
KEY = "made-up-signing-key"


@pytest.fixture
def hosted(stack: Stack) -> Iterator[Conn]:
    """The admin's connection, with the file applied and no secret in Vault yet."""
    with psycopg.connect(stack.postgres_url) as conn:
        try:
            conn.execute(STATEMENTS)
            yield conn
        finally:
            conn.rollback()


def _give_secrets(conn: Conn) -> None:
    for name, value in (("jobs_url", URL), ("jobs_signing_key", KEY)):
        conn.execute("select vault.create_secret(%s, %s)", (value, name))


def test_every_group_is_called_twice(hosted: Conn) -> None:
    hosted.execute(STATEMENTS)  # running it again changes nothing
    commands = Counter(
        command
        for (command,) in hosted.execute("select command from cron.job where jobname ~ '^jobs '")
    )
    assert commands == {f"select private.call_jobs('{group}')": 2 for group in GROUPS}


def test_a_timer_calls_the_job_server(hosted: Conn) -> None:
    _give_secrets(hosted)
    hosted.execute("select private.call_jobs('daily')")
    [(method, url, authorization, timeout)] = hosted.execute(
        "select method, url, headers ->> 'Authorization', timeout_milliseconds"
        " from net.http_request_queue where url like %s",
        (f"{URL}%",),
    ).fetchall()
    assert (method, url) == ("POST", f"{URL}/run/daily")
    sent_at = int(authorization.removeprefix("Signature ").split(".")[0])
    assert abs(time.time() - sent_at) < 60
    assert authorization == signature(SecretStr(KEY), "/run/daily", sent_at)  # as the server does
    assert timeout == 90_000


def test_a_missing_secret_is_an_error_that_the_run_history_shows(hosted: Conn) -> None:
    with pytest.raises(psycopg.errors.RaiseException, match="not in Vault"):
        hosted.execute("select private.call_jobs('daily')")


@pytest.mark.parametrize("role", ["anon", "authenticated", "fsa_api", "fsa_jobs", "fsa_backup"])
def test_only_the_owner_may_call_it(hosted: Conn, role: str) -> None:
    _give_secrets(hosted)
    hosted.execute(sql.SQL("set local role {}").format(sql.Identifier(role)))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        hosted.execute("select private.call_jobs('daily')")
