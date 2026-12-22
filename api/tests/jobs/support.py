"""Helpers shared by the job tests: running the CLI in-process (`invoke_cli`, `CliRun`, and the
types of the `run_cli` and `job_context` fixtures in `conftest.py`), holding a job's lock from
another session, and reading the `job_run` events a run wrote."""

from __future__ import annotations

import json
import socket
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from typing import Any

import psycopg
from tests.db_harness import Stack, admin_rows
from typer.testing import CliRunner

from app.db.deletion import ACCOUNT_DELETED_EVENT
from app.jobs import cli
from app.jobs.runner import JOB_RUN_EVENT, JobContext, JobSummary, Outcome, lock_name


@dataclass(frozen=True)
class CliRun:
    """One in-process run of the CLI: its exit code, its summary line parsed, and its streams."""

    exit_code: int
    summary: dict[str, Any]
    stdout: str
    stderr: str


type RunCli = Callable[..., CliRun]
type OpenJobContext = Callable[..., AbstractContextManager[JobContext]]


def invoke_cli(*args: str) -> CliRun:
    """Runs the CLI in-process with `args`; its stdout must be exactly one JSON line."""
    result = CliRunner().invoke(cli.app, list(args))
    lines = result.stdout.splitlines()
    assert len(lines) == 1, f"expected one summary line, got {len(lines)}"
    return CliRun(result.exit_code, json.loads(lines[0]), result.stdout, result.stderr)


@contextmanager
def holding_lock(stack: Stack, command: str) -> Iterator[None]:
    """Another session holds `command`'s advisory lock for the block (a run still going)."""
    with psycopg.connect(stack.postgres_url, autocommit=True) as conn:
        conn.execute("select pg_advisory_lock(hashtext(%s))", (lock_name(command),))
        yield


# A run over a table- or bucket-wide candidate set may meet rows another test left behind (one
# whose cleanup crashed, say) that fail on their own and make it `partial`. Such tests accept
# exit 0 or 1 and assert on their own items instead.
_RAN: frozenset[tuple[str, int]] = frozenset({(Outcome.OK, 0), (Outcome.PARTIAL, 1)})


def assert_ran(summary: JobSummary) -> None:
    """The run finished its candidates: `ok` (exit 0), or `partial` (exit 1) when an item of
    another test's failed. The caller asserts on its own items."""
    assert (summary.outcome, summary.exit_code) in _RAN


def assert_cli_ran(run: CliRun) -> None:
    """`assert_ran` for a run through the CLI."""
    assert (run.summary["outcome"], run.exit_code) in _RAN


def job_run_details(stack: Stack, run_id: str) -> list[dict[str, Any]]:
    """The `details` of every `job_run` event the run `run_id` wrote."""
    rows = admin_rows(
        stack,
        "select details from public.security_events where event = %s and request_id = %s",
        (JOB_RUN_EVENT, run_id),
    )
    return [details for (details,) in rows]


def deleted_events_of_run(stack: Stack, run_id: str) -> int:
    """How many `account_deleted` events the run `run_id` wrote (their request id is its id)."""
    [(count,)] = admin_rows(
        stack,
        "select count(*) from public.security_events where event = %s and request_id = %s",
        (ACCOUNT_DELETED_EVENT, run_id),
    )
    return count


def job_run_count(stack: Stack) -> int:
    """How many `job_run` events exist (to show that a run wrote none)."""
    [(count,)] = admin_rows(
        stack, "select count(*) from public.security_events where event = %s", (JOB_RUN_EVENT,)
    )
    return count


def closed_port() -> int:
    """A local TCP port nothing listens on (bound, then released)."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]
