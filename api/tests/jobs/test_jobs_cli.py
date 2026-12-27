"""The `fsa-jobs` CLI itself: settings from `--env-file`, a refused configuration (exit 2, one
summary line, the error class only), the common options and the console-script entry."""

from __future__ import annotations

import io
import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from pydantic import SecretStr
from tests.db_harness import Stack, admin_rows
from tests.fake_clock import FakeClock
from tests.jobs.support import closed_port, holding_lock, invoke_cli
from typer.testing import CliRunner

from app.config import Settings
from app.jobs import cli, runner
from app.jobs.runner import DatabaseClock, Job, JobContext, JobSummary, open_job_context


@pytest.fixture
def no_settings_in_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Environment variables win over the env file: clear every setting's, so a developer
    shell that exports some cannot change what these tests load."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


def env_file_lines(settings: Settings) -> list[str]:
    """`settings` written as an env file, as an operator writes `api/.env.jobs`."""

    def key_map(keys: dict[str, SecretStr]) -> str:
        return json.dumps({kid: key.get_secret_value() for kid, key in keys.items()})

    return [
        f"DATABASE_URL={settings.database_url.get_secret_value()}",
        f"SUPABASE_URL={settings.supabase_url}",
        f"SUPABASE_SERVICE_ROLE_KEY={settings.supabase_service_role_key.get_secret_value()}",
        f"INVOICE_MASTER_KEYS={key_map(settings.invoice_master_keys)}",
        f"ACTIVE_MASTER_KID={settings.active_master_kid}",
        f"CONSENT_HMAC_KEYS={key_map(settings.consent_hmac_keys)}",
        f"ACTIVE_HMAC_KID={settings.active_hmac_kid}",
        f"CONSENT_NOTICE_VERSION={settings.consent_notice_version}",
        f"CONSENT_NOTICE_SHA256={settings.consent_notice_sha256}",
        f"MIN_APP_VERSION={settings.min_app_version}",
    ]


@pytest.mark.db
@pytest.mark.usefixtures("no_settings_in_the_environment")
def test_the_env_file_supplies_the_settings(tmp_path: Path, jobs_settings: Settings) -> None:
    """The real context path: settings from the env file, the real clock. A dry run, so the
    shared database is left as it was."""
    env_file = tmp_path / ".env.jobs"
    env_file.write_text("\n".join(env_file_lines(jobs_settings)) + "\n", encoding="utf-8")

    result = invoke_cli("reset-stuck", "--env-file", str(env_file), "--dry-run")

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["command"] == "reset-stuck"
    assert "would_reset" in result.summary["counts"]


@pytest.mark.usefixtures("no_settings_in_the_environment")
def test_a_key_map_that_is_not_json_exits_2(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.jobs"
    env_file.write_text("INVOICE_MASTER_KEYS={m1: x\n", encoding="utf-8")
    result = CliRunner().invoke(cli.app, ["reset-stuck", "--env-file", str(env_file)])
    assert (result.exit_code, json.loads(result.stdout)["outcome"]) == (2, "config_error")


def test_refused_settings_exit_2_naming_only_the_class(
    tmp_path: Path, log_output: io.StringIO
) -> None:
    leaked_url = "postgresql://someone:Secret-Password@db.example.com/postgres"
    env_file = tmp_path / ".env.jobs"
    env_file.write_text(f"DATABASE_URL={leaked_url}\n", encoding="utf-8")

    result = invoke_cli("reset-stuck", "--env-file", str(env_file))

    assert result.exit_code == 2
    assert result.summary == {
        "command": "reset-stuck",
        "outcome": "config_error",
        "counts": {},
        "seconds": 0.0,
    }
    [line] = [json.loads(line) for line in log_output.getvalue().splitlines()]
    assert line["error_type"] == "ValidationError"
    output = log_output.getvalue() + result.stdout + result.stderr
    assert "Secret-Password" not in output
    assert "supabase_url" not in output  # not even which settings were missing


@pytest.mark.db
@pytest.mark.usefixtures("no_settings_in_the_environment")
def test_a_cli_run_without_an_injected_clock_uses_the_database_now(
    tmp_path: Path, stack: Stack, jobs_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 6: a run's "now" is the database's `now()` (the production path: no clock
    injected), read once by the run and the same for all of it."""
    env_file = tmp_path / ".env.jobs"
    env_file.write_text("\n".join(env_file_lines(jobs_settings)) + "\n", encoding="utf-8")
    contexts: list[JobContext] = []

    def recording_run_job(context: JobContext, job: Job) -> JobSummary:
        contexts.append(context)
        return runner.run_job(context, job)

    monkeypatch.setattr(cli, "run_job", recording_run_job)
    [(before,)] = admin_rows(stack, "select now()", ())
    result = invoke_cli("reset-stuck", "--env-file", str(env_file), "--dry-run")
    [(after,)] = admin_rows(stack, "select now()", ())

    assert result.exit_code == 0
    [context] = contexts
    assert isinstance(context.clock, DatabaseClock)
    run_now = context.clock()  # read during the run; answered again here, not read again
    assert before <= run_now <= after
    assert context.clock() == run_now


@pytest.mark.usefixtures("no_settings_in_the_environment")
def test_an_unreachable_database_is_an_error_with_one_summary_line(
    tmp_path: Path, jobs_settings: Settings, log_output: io.StringIO
) -> None:
    """No database at the URL (or a wrong password): the run is `error` (exit 1) with its one
    summary line and a log line naming the error class, never a traceback or the URL."""
    url = f"postgresql://fsa_jobs_local:Secret-Password@127.0.0.1:{closed_port()}/postgres"
    unreachable = jobs_settings.model_copy(update={"database_url": SecretStr(url)})
    env_file = tmp_path / ".env.jobs"
    env_file.write_text("\n".join(env_file_lines(unreachable)) + "\n", encoding="utf-8")

    result = invoke_cli("reset-stuck", "--env-file", str(env_file))

    assert result.exit_code == 1
    assert result.summary["outcome"] == "error"
    [line] = [json.loads(line) for line in log_output.getvalue().splitlines()]
    assert (line["message"], line["error_type"]) == ("job failed", "OperationalError")
    output = log_output.getvalue() + result.stdout + result.stderr
    assert "Traceback" not in output
    assert "Secret-Password" not in output
    assert "127.0.0.1" not in output


def test_the_batch_size_must_be_at_least_1() -> None:
    result = CliRunner().invoke(cli.app, ["reset-stuck", "--batch-size", "0"])
    assert result.exit_code == 2
    assert result.stdout == ""  # refused before any run: no summary


@pytest.mark.db
def test_the_common_options_have_their_defaults(
    stack: Stack,
    jobs_settings: Settings,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The options a bare `reset-stuck` hands to the context factory. Its lock is held, so the
    run itself does nothing."""
    received: list[cli.CliOptions] = []

    @contextmanager
    def recording(job: Job, options: cli.CliOptions) -> Iterator[JobContext]:
        received.append(options)
        with open_job_context(
            jobs_settings, clock, job, dry_run=options.dry_run, batch_size=options.batch_size
        ) as context:
            yield context

    monkeypatch.setattr(cli, "context_factory", recording)
    with holding_lock(stack, "reset-stuck"):
        result = invoke_cli("reset-stuck")

    assert result.summary["outcome"] == "already_running"
    assert received == [cli.CliOptions(Path(".env.jobs"), dry_run=False, batch_size=500)]


def test_main_configures_logging_and_runs_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["fsa-jobs", "--help"])
    with pytest.raises(SystemExit) as exited:
        cli.main()
    assert exited.value.code == 0
