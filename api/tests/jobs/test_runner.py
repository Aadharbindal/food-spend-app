"""The job runner (`app.jobs.runner`): the advisory lock, outcomes and exit codes, the summary
line, the `job_run` audit event and the per-item helper, with trivial jobs.

Everything runs against the local stack as the jobs' login; the only fakes are the clock and
the trivial work functions.
"""

from __future__ import annotations

import io
import json
from collections import Counter
from collections.abc import Callable

import pytest
from tests.db_harness import Stack
from tests.jobs.support import OpenJobContext, holding_lock, job_run_count, job_run_details

from app.jobs import runner
from app.jobs.runner import (
    FAILED,
    JOB_RUN_EVENT,
    Job,
    JobContext,
    JobSummary,
    Outcome,
    for_each_item,
    lock_name,
    run_job,
)

pytestmark = pytest.mark.db

COMMAND = "test-trivial"
CHANGED = "changed"
# Looks like personal data: an error message carrying it must never reach a log.
PRIVATE_MESSAGE = "someone@example.com ordered Secret Biryani"


def trivial_job(
    work: Callable[[JobContext, Counter[str]], None],
    *,
    failures: frozenset[str] = frozenset({FAILED}),
) -> Job:
    return Job(COMMAND, work, changes=frozenset({CHANGED}), failures=failures)


def count(name: str, by: int = 1) -> Callable[[JobContext, Counter[str]], None]:
    def work(_context: JobContext, counts: Counter[str]) -> None:
        counts[name] += by

    return work


def run(job_context: OpenJobContext, job: Job, *, dry_run: bool = False) -> JobSummary:
    with job_context(job, dry_run=dry_run) as context:
        return run_job(context, job)


def test_lock_names_are_per_command() -> None:
    assert lock_name("reset-stuck") == "fsa-jobs:reset-stuck"


def test_a_second_run_while_the_lock_is_held_exits_0_already_running(
    stack: Stack, job_context: OpenJobContext
) -> None:
    calls: list[str] = []

    def work(_context: JobContext, counts: Counter[str]) -> None:
        calls.append("ran")
        counts[CHANGED] += 1

    job = trivial_job(work)
    with holding_lock(stack, COMMAND):
        with job_context(job) as context:
            held = run_job(context, job)
        assert job_run_details(stack, context.run_id) == []

    assert (held.outcome, held.exit_code, held.counts, calls) == (
        Outcome.ALREADY_RUNNING,
        0,
        {},
        [],
    )
    # Released with the other session: runs one after another each get the lock.
    assert [run(job_context, job).outcome for _ in range(2)] == [Outcome.OK, Outcome.OK]
    assert calls == ["ran", "ran"]


def test_a_failed_item_makes_the_run_partial_and_exit_1(
    job_context: OpenJobContext, log_output: io.StringIO
) -> None:
    def handle(item: int) -> str:
        if item == 2:
            raise ValueError(PRIVATE_MESSAGE)
        return CHANGED

    def work(_context: JobContext, counts: Counter[str]) -> None:
        for_each_item([1, 2, 3], handle, counts)

    summary = run(job_context, trivial_job(work))

    assert (summary.outcome, summary.exit_code) == (Outcome.PARTIAL, 1)
    assert summary.counts == {CHANGED: 2, FAILED: 1}
    [line] = [json.loads(line) for line in log_output.getvalue().splitlines()]
    assert (line["error_type"], line["sqlstate"]) == ("ValueError", None)
    assert "someone" not in log_output.getvalue()
    assert "Biryani" not in log_output.getvalue()


def test_a_declared_failure_count_makes_the_run_partial(job_context: OpenJobContext) -> None:
    summary = run(job_context, trivial_job(count("not_found"), failures=frozenset({"not_found"})))
    assert (summary.outcome, summary.exit_code) == (Outcome.PARTIAL, 1)


def test_an_undeclared_count_is_neither_a_failure_nor_a_change(
    stack: Stack, job_context: OpenJobContext
) -> None:
    """Counts are classified by the job's declarations, never by their names."""
    job = trivial_job(count(FAILED), failures=frozenset({"not_found"}))
    with job_context(job) as context:
        summary = run_job(context, job)
    assert (summary.outcome, summary.exit_code) == (Outcome.OK, 0)
    assert job_run_details(stack, context.run_id) == []


def test_an_insufficient_privilege_error_exits_2_naming_only_the_class(
    stack: Stack, job_context: OpenJobContext, log_output: io.StringIO
) -> None:
    """A missing grant raised inside an item is not counted as a failed item: the whole run is
    a configuration error (exit 2), and the log names the error class only."""

    def work(context: JobContext, counts: Counter[str]) -> None:
        def handle(_item: int) -> str:
            with context.pool.connection() as conn:
                conn.execute("select count(*) from auth.users")  # the jobs' role may not
            return CHANGED

        for_each_item([1], handle, counts)

    job = trivial_job(work)
    with job_context(job) as context:
        summary = run_job(context, job)

    assert (summary.outcome, summary.exit_code) == (Outcome.CONFIG_ERROR, 2)
    assert FAILED not in summary.counts
    [line] = [json.loads(line) for line in log_output.getvalue().splitlines()]
    assert line["error_type"] == "InsufficientPrivilege"
    assert line["request_id"] == context.run_id
    assert "permission denied" not in log_output.getvalue()
    assert job_run_details(stack, context.run_id) == []


def test_a_failing_audit_write_never_replaces_the_works_error(
    stack: Stack,
    job_context: OpenJobContext,
    log_output: io.StringIO,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The work changed data, then hit a missing grant; writing its `job_run` event fails too.
    The run is still the work's configuration error (exit 2), and both errors are logged by
    class: the event write's as such, the work's as the run's."""

    def failing_write(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError(PRIVATE_MESSAGE)

    monkeypatch.setattr(runner, "record_security_event", failing_write)

    def work(context: JobContext, counts: Counter[str]) -> None:
        counts[CHANGED] += 1
        with context.pool.connection() as conn:
            conn.execute("select count(*) from auth.users")  # the jobs' role may not

    job = trivial_job(work)
    with job_context(job) as context:
        summary = run_job(context, job)

    assert (summary.outcome, summary.exit_code) == (Outcome.CONFIG_ERROR, 2)
    lines = [json.loads(line) for line in log_output.getvalue().splitlines()]
    assert [(line["message"], line["error_type"]) for line in lines] == [
        ("job run event not recorded", "RuntimeError"),
        ("job configuration error", "InsufficientPrivilege"),
    ]
    assert "someone" not in log_output.getvalue()
    assert job_run_details(stack, context.run_id) == []


def test_an_unexpected_error_exits_1_naming_only_the_class(
    job_context: OpenJobContext, log_output: io.StringIO
) -> None:
    def work(_context: JobContext, counts: Counter[str]) -> None:
        counts[CHANGED] += 1
        raise RuntimeError(PRIVATE_MESSAGE)

    summary = run(job_context, trivial_job(work))

    assert (summary.outcome, summary.exit_code) == (Outcome.ERROR, 1)
    assert summary.counts == {CHANGED: 1}
    [line] = [json.loads(line) for line in log_output.getvalue().splitlines()]
    assert line["error_type"] == "RuntimeError"
    assert line["stack"]  # where it happened, by file name and line
    assert "someone" not in log_output.getvalue()


def test_the_summary_is_one_json_line(
    job_context: OpenJobContext, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = run(job_context, trivial_job(count(CHANGED, by=3)))

    [line] = capsys.readouterr().out.splitlines()
    printed = json.loads(line)
    assert list(printed) == ["command", "outcome", "counts", "seconds"]
    assert printed == {
        "command": COMMAND,
        "outcome": "ok",
        "counts": {CHANGED: 3},
        "seconds": summary.seconds,
    }
    assert summary.seconds >= 0


def test_a_run_that_changed_data_writes_one_job_run_event(
    stack: Stack, job_context: OpenJobContext
) -> None:
    job = trivial_job(count(CHANGED, by=2))
    with job_context(job) as context:
        run_job(context, job)
    assert job_run_details(stack, context.run_id) == [{"command": COMMAND, "counts": {CHANGED: 2}}]


def test_a_dry_run_writes_no_job_run_event(stack: Stack, job_context: OpenJobContext) -> None:
    before = job_run_count(stack)
    job = trivial_job(count(CHANGED))
    with job_context(job, dry_run=True) as context:
        summary = run_job(context, job)
    assert summary.outcome is Outcome.OK
    assert job_run_details(stack, context.run_id) == []
    assert job_run_count(stack) == before


def test_a_run_that_changed_nothing_writes_no_job_run_event(
    stack: Stack, job_context: OpenJobContext
) -> None:
    job = trivial_job(count(CHANGED, by=0))
    with job_context(job) as context:
        summary = run_job(context, job)
    assert summary.counts == {CHANGED: 0}
    assert job_run_details(stack, context.run_id) == []


def test_services_a_job_did_not_ask_for_are_not_opened(job_context: OpenJobContext) -> None:
    job = trivial_job(count(CHANGED))
    with job_context(job) as context:
        assert (context.store, context.auth_admin, context.ledger) == (None, None, None)
        with pytest.raises(RuntimeError, match="uses_store"):
            context.require_store()
        with pytest.raises(RuntimeError, match="uses_auth_admin"):
            context.require_auth_admin()
        with pytest.raises(RuntimeError, match="uses_ledger"):
            context.require_ledger()


def test_services_a_job_asks_for_are_opened(job_context: OpenJobContext) -> None:
    job = Job(
        COMMAND,
        count(CHANGED),
        changes=frozenset(),
        uses_store=True,
        uses_auth_admin=True,
        uses_ledger=True,
    )
    with job_context(job) as context:
        assert context.require_store() is context.store
        assert context.require_auth_admin() is context.auth_admin
        assert context.require_ledger() is context.ledger


@pytest.mark.parametrize(
    ("outcome", "exit_code"),
    [
        (Outcome.OK, 0),
        (Outcome.ALREADY_RUNNING, 0),
        (Outcome.PARTIAL, 1),
        (Outcome.ERROR, 1),
        (Outcome.CONFIG_ERROR, 2),
    ],
)
def test_exit_codes(outcome: Outcome, exit_code: int) -> None:
    assert JobSummary(COMMAND, outcome, {}, 0.0).exit_code == exit_code


def test_the_event_name() -> None:
    assert JOB_RUN_EVENT == "job_run"
