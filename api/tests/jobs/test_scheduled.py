"""`fsa-jobs scheduled <cadence>`: one command per schedule, running that cadence's jobs in turn."""

import io
import json
import re
from collections import defaultdict
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path

import pytest
from tests.jobs.support import RunCli
from typer.testing import CliRunner

from app.jobs import cli
from app.jobs.cli import SCHEDULES
from app.jobs.runner import Job, JobSummary, Outcome

RUNBOOK = Path(__file__).resolve().parents[3] / "docs" / "ops" / "jobs-runbook.md"
HOURLY = [job.command for job in SCHEDULES["hourly"]]

type FakeRuns = Callable[..., list[str]]


@pytest.fixture
def fake_runs(monkeypatch: pytest.MonkeyPatch) -> FakeRuns:
    """`fake_runs(command=outcome or error)`: jobs end that way (otherwise `ok`) without a
    database. Answers the list the commands that ran are added to."""

    def install(**endings: Outcome | Exception) -> list[str]:
        ran: list[str] = []

        def run_job(_context: object, job: Job) -> JobSummary:
            ran.append(job.command)
            ending = endings.get(job.command.replace("-", "_"), Outcome.OK)
            if isinstance(ending, Exception):
                raise ending
            return JobSummary(job.command, ending, {}, 0.0)

        def no_context(_job: Job, _options: cli.CliOptions) -> AbstractContextManager[None]:
            return nullcontext()

        monkeypatch.setattr(cli, "context_factory", no_context)
        monkeypatch.setattr(cli, "run_job", run_job)
        return ran

    return install


def test_each_schedule_matches_the_runbook() -> None:
    [table] = re.findall(r"^### Scheduled\n(.*?)^### ", RUNBOOK.read_text("utf-8"), re.M | re.S)
    documented: dict[str, set[str]] = defaultdict(set)
    for command, cadence in re.findall(r"^\| `([a-z-]+)` \| (\w+) \|", table, re.M):
        documented[cadence.lower()].add(command)
    assert documented == {
        cadence: {job.command for job in jobs} for cadence, jobs in SCHEDULES.items()
    }


@pytest.mark.db
def test_a_group_prints_one_summary_per_command(run_cli: RunCli) -> None:
    del run_cli  # installs the test stack's context; the output here is several lines
    result = CliRunner().invoke(cli.app, ["scheduled", "daily", "--dry-run"])
    summaries = [json.loads(line) for line in result.stdout.splitlines()]
    assert [summary["command"] for summary in summaries] == [
        job.command for job in SCHEDULES["daily"]
    ]


def test_a_failure_does_not_stop_the_group(fake_runs: FakeRuns) -> None:
    ran = fake_runs(reset_stuck=Outcome.PARTIAL)
    result = CliRunner().invoke(cli.app, ["scheduled", "hourly"])
    assert result.exit_code == 1
    assert ran == HOURLY


def test_an_unexpected_error_is_that_jobs_failure_only(
    fake_runs: FakeRuns, log_output: io.StringIO
) -> None:
    ran = fake_runs(reset_stuck=RuntimeError("Secret-Password"))
    result = CliRunner().invoke(cli.app, ["scheduled", "hourly"])
    assert result.exit_code == 1
    assert ran == HOURLY
    summary = json.loads(result.stdout)
    assert (summary["command"], summary["outcome"]) == ("reset-stuck", "error")
    assert "RuntimeError" in log_output.getvalue()
    assert "Secret-Password" not in log_output.getvalue() + result.output


def test_the_exit_code_is_the_worst(fake_runs: FakeRuns) -> None:
    fake_runs(purge_pdfs=Outcome.CONFIG_ERROR, purge_failed=Outcome.PARTIAL)
    assert CliRunner().invoke(cli.app, ["scheduled", "daily"]).exit_code == 2


def test_an_unknown_schedule_is_a_usage_error(fake_runs: FakeRuns) -> None:
    ran = fake_runs()
    result = CliRunner().invoke(cli.app, ["scheduled", "monthly"])
    assert (result.exit_code, result.stdout, ran) == (2, "", [])
