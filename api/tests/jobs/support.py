"""Helpers shared by the job tests: holding a job's lock from another session, and reading the
`job_run` events a run wrote."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from tests.db_harness import Stack, admin_rows

from app.jobs.runner import JOB_RUN_EVENT, lock_name


@contextmanager
def holding_lock(stack: Stack, command: str) -> Iterator[None]:
    """Another session holds `command`'s advisory lock for the block (a run still going)."""
    with psycopg.connect(stack.postgres_url, autocommit=True) as conn:
        conn.execute("select pg_advisory_lock(hashtext(%s))", (lock_name(command),))
        yield


def job_run_details(stack: Stack, run_id: str) -> list[dict[str, Any]]:
    """The `details` of every `job_run` event the run `run_id` wrote."""
    rows = admin_rows(
        stack,
        "select details from public.security_events where event = %s and request_id = %s",
        (JOB_RUN_EVENT, run_id),
    )
    return [details for (details,) in rows]


def job_run_count(stack: Stack) -> int:
    """How many `job_run` events exist (to show that a run wrote none)."""
    [(count,)] = admin_rows(
        stack, "select count(*) from public.security_events where event = %s", (JOB_RUN_EVENT,)
    )
    return count
