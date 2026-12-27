"""What must hold for every `fsa-jobs` command (spec 8, F8), parametrized over `CLI_COMMANDS`:
a second run while the lock is held exits 0 as `already_running` and touches nothing, and a run
logs no personal data, credentials or keys."""

from __future__ import annotations

from urllib.parse import urlsplit

import pytest
from tests.db_harness import Stack
from tests.fake_clock import FakeClock, frozen_now
from tests.jobs.commands import CLI_COMMANDS, CommandCase
from tests.jobs.support import RunCli, holding_lock, job_run_count
from tests.log_capture import captured_logs
from tests.upload_support import Uploader

from app.config import Settings
from app.jobs import cli


def test_every_registered_command_is_listed() -> None:
    registered = {command.name for command in cli.app.registered_commands}
    # `scheduled` only runs jobs that are listed on their own (tests/jobs/test_scheduled.py).
    assert registered - {"scheduled"} == {case.command for case in CLI_COMMANDS}


@pytest.mark.db
@pytest.mark.parametrize("case", CLI_COMMANDS, ids=str)
def test_every_command_exits_0_while_its_lock_is_held(
    stack: Stack,
    jobs_settings: Settings,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
    case: CommandCase,
) -> None:
    user = uploader()
    args = case.seed(stack, jobs_settings, user, frozen_now(clock))
    state = case.state(stack, user)
    before = job_run_count(stack)

    with holding_lock(stack, case.command):
        result = run_cli(case.command, *args)

    assert result.exit_code == 0
    assert result.summary == {
        "command": case.command,
        "outcome": "already_running",
        "counts": {},
        "seconds": result.summary["seconds"],
    }
    assert job_run_count(stack) == before
    assert case.state(stack, user) == state


@pytest.mark.db
@pytest.mark.parametrize("case", CLI_COMMANDS, ids=str)
def test_every_command_logs_no_personal_data(
    stack: Stack,
    jobs_settings: Settings,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
    case: CommandCase,
) -> None:
    user = uploader()
    args = case.seed(stack, jobs_settings, user, frozen_now(clock))

    with captured_logs() as stream:
        result = run_cli(case.command, *args)

    keys = {
        f"{kind} key {kid}": key.get_secret_value()
        for kind, keys in (
            ("master", jobs_settings.invoice_master_keys),
            ("hmac", jobs_settings.consent_hmac_keys),
        )
        for kid, key in keys.items()
    }
    database_url = jobs_settings.database_url.get_secret_value()
    forbidden = {
        "email": user.email,
        "token": user.token,
        "service-role key": stack.service_role_key,
        "database url": database_url,
        "database password": urlsplit(database_url).password or database_url,
        "superuser url": stack.postgres_url,
        **keys,
    }
    output = stream.getvalue() + result.stdout + result.stderr
    assert [label for label, text in forbidden.items() if text in output] == []
