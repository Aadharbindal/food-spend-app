"""The job server over real HTTP on a free port, with the programs it starts replaced."""

from __future__ import annotations

import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr, ValidationError
from tests.db_harness import wait_until
from tests.fake_clock import FakeClock

from app.jobs import server
from app.jobs.server import (
    SIGNATURE_LIFE,
    WINDOW,
    Group,
    GroupRunner,
    ServerSettings,
    open_server,
    signature,
)

KEY = "k" * 32
PING_KEY = "ping-key-made-up"
NOW = datetime(2026, 12, 27, 20, 37, tzinfo=UTC)


def signed(path: str, at: datetime = NOW, key: str = KEY) -> dict[str, str]:
    """The header the timer sends with a call to `path`."""
    return {"Authorization": signature(SecretStr(key), path, int(at.timestamp()))}


@dataclass
class Programs:
    """Stands in for the commands: which groups were started, and with which code they ended."""

    codes: dict[Group, int] = field(default_factory=dict[Group, int])
    started: list[Group] = field(default_factory=list[Group])
    reported: list[tuple[Group, int]] = field(default_factory=list[tuple[Group, int]])
    running: int = 0
    most_at_once: int = 0
    go_on: threading.Event = field(default_factory=threading.Event)

    def start(self, group: Group) -> int:
        self.started.append(group)
        self.running += 1
        self.most_at_once = max(self.most_at_once, self.running)
        assert self.go_on.wait(5)
        self.running -= 1
        return self.codes.get(group, 0)

    def report(self, group: Group, code: int) -> None:
        self.reported.append((group, code))

    def reports(self, count: int) -> Callable[[], bool]:
        return lambda: len(self.reported) == count


@pytest.fixture
def programs() -> Programs:
    made = Programs()
    made.go_on.set()
    return made


def call(http: httpx.Client, path: str, at: datetime = NOW) -> httpx.Response:
    return http.post(path, headers=signed(path, at))


@pytest.fixture
def http(programs: Programs, clock: FakeClock) -> Iterator[httpx.Client]:
    clock.freeze(NOW)
    runner = GroupRunner(programs.start, programs.report, clock)
    with open_server(runner, SecretStr(KEY), clock, port=0, release="abc123") as opened:
        thread = threading.Thread(target=opened.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        with httpx.Client(base_url=f"http://127.0.0.1:{opened.server_port}", timeout=5) as client:
            yield client
        opened.shutdown()
        thread.join(5)


def test_a_call_starts_the_group(http: httpx.Client, programs: Programs) -> None:
    answer = call(http, "/run/daily")
    assert (answer.status_code, answer.text) == (202, "started\n")
    wait_until(programs.reports(1), "the run was reported")
    assert programs.reported == [("daily", 0)]


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": KEY},
        {"Authorization": f"Bearer {KEY}"},
        {"Authorization": "Signature é.é"},
        {"Authorization": "Signature"},
        signed("/run/daily", key="x" * 32),
        signed("/run/hourly"),
        signed("/run/daily", NOW - SIGNATURE_LIFE - timedelta(seconds=1)),
        signed("/run/daily", NOW + SIGNATURE_LIFE + timedelta(seconds=1)),
    ],
    ids=[
        "none",
        "the key itself",
        "the key as a token",
        "not ascii",
        "cut off",
        "another key",
        "another group",
        "too old",
        "from the future",
    ],
)
def test_a_call_that_is_not_signed_for_now_starts_nothing(
    http: httpx.Client, programs: Programs, headers: dict[str, str]
) -> None:
    """The database keeps a sent call for a while, so what it holds must soon be worth nothing."""
    raw = {name: value.encode() for name, value in headers.items()}
    assert http.post("/run/daily", headers=raw).status_code == 401
    # An unknown group is not told apart either.
    assert http.post("/run/unknown", headers=raw).status_code == 401
    assert programs.started == []


def test_a_call_may_take_a_while_to_arrive(http: httpx.Client) -> None:
    """A sleeping server gets it only once it is up."""
    sent = signed("/run/daily", NOW - SIGNATURE_LIFE)
    assert http.post("/run/daily", headers=sent).status_code == 202


def test_a_changed_time_breaks_the_signature(http: httpx.Client) -> None:
    old = signed("/run/daily", NOW - timedelta(days=1))["Authorization"]
    renewed = f"Signature {int(NOW.timestamp())}.{old.split('.')[1]}"
    assert http.post("/run/daily", headers={"Authorization": renewed}).status_code == 401


@pytest.mark.parametrize(
    "path", ["/run/unknown", "/run/", "/run/daily/x", "/other", "/run/daily?x=1"]
)
def test_other_paths_are_404(http: httpx.Client, programs: Programs, path: str) -> None:
    assert call(http, path).status_code == 404
    assert programs.started == []


def test_the_health_check_needs_no_signature(http: httpx.Client, programs: Programs) -> None:
    health = http.get("/")
    assert (health.status_code, health.headers["X-Release"]) == (200, "abc123")
    assert http.head("/").status_code == 200
    missing = http.get("/run/daily")
    assert (missing.status_code, "X-Release" in missing.headers) == (404, False)
    assert programs.started == []


@pytest.mark.parametrize("code", [0, 1], ids=["done", "failed"])
def test_a_group_runs_once_in_its_window(
    http: httpx.Client, programs: Programs, clock: FakeClock, code: int
) -> None:
    """The timer calls twice, in case the first call only wakes the server."""
    programs.codes["daily"] = code
    programs.go_on.clear()
    call(http, "/run/daily", clock())
    during = call(http, "/run/daily", clock())
    programs.go_on.set()
    wait_until(programs.reports(1), "the first run ended")
    clock.advance(WINDOW - timedelta(seconds=1))
    after = call(http, "/run/daily", clock())

    assert [(answer.status_code, answer.text) for answer in (during, after)] == [
        (200, "already\n"),
        (200, "already\n"),
    ]
    assert call(http, "/run/hourly", clock()).status_code == 202  # its own window
    clock.advance(timedelta(seconds=1))
    assert call(http, "/run/daily", clock()).status_code == 202
    wait_until(programs.reports(3), "the later runs ended")
    assert programs.reported == [("daily", code), ("hourly", 0), ("daily", code)]


def test_groups_run_one_at_a_time(http: httpx.Client, programs: Programs) -> None:
    programs.go_on.clear()
    for group in ("daily", "backup", "weekly"):
        assert call(http, f"/run/{group}").status_code == 202
    programs.go_on.set()
    wait_until(programs.reports(3), "all three ended")
    assert programs.started == ["daily", "backup", "weekly"]
    assert programs.most_at_once == 1


def test_an_unexpected_error_does_not_end_the_worker(clock: FakeClock) -> None:
    """Otherwise every later group would be accepted and never run."""
    reported: list[tuple[Group, int]] = []

    def start(group: Group) -> int:
        if group == "daily":
            raise RuntimeError("a bug")
        return 0

    def report(group: Group, code: int) -> None:
        reported.append((group, code))
        raise RuntimeError("another bug")

    runner = GroupRunner(start, report, clock)
    assert runner.request("daily")
    assert runner.request("weekly")
    wait_until(lambda: len(reported) == 2, "both runs were reported")
    assert reported == [("daily", 1), ("weekly", 0)]


def test_a_program_that_cannot_start_counts_as_failed(
    monkeypatch: pytest.MonkeyPatch, log_output: StringIO
) -> None:
    def start(_command: list[str], **_options: object) -> None:
        raise OSError("secret text")

    monkeypatch.setattr(server.subprocess, "run", start)
    assert server.run_command(["fsa-jobs"]) == 1
    assert "OSError" in log_output.getvalue()
    assert "secret text" not in log_output.getvalue()


# --- the commands and the report -------------------------------------------------------------


@pytest.fixture
def settings() -> ServerSettings:
    return ServerSettings(
        _env_file=None,  # pyright: ignore[reportCallIssue] - pydantic-settings init option
        jobs_signing_key=SecretStr(KEY),
        healthchecks_ping_key=SecretStr(PING_KEY),
        jobs_env_file=Path("jobs.env"),
        backup_env_file=Path("backup.env"),
    )


def test_each_group_has_its_command(settings: ServerSettings) -> None:
    commands = {group: server.command_of(group, settings) for group in server.GROUPS}
    assert commands == {
        "hourly": ["fsa-jobs", "scheduled", "hourly", "--env-file", "jobs.env"],
        "daily": ["fsa-jobs", "scheduled", "daily", "--env-file", "jobs.env"],
        "weekly": ["fsa-jobs", "scheduled", "weekly", "--env-file", "jobs.env"],
        "backup": ["fsa-backup", "run", "--env-file", "backup.env"],
    }


def test_the_command_gets_no_server_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBS_SIGNING_KEY", KEY)
    monkeypatch.setenv("HEALTHCHECKS_PING_KEY", PING_KEY)
    monkeypatch.setenv("DEPLOYMENT", "hosted")
    check = (
        "import os, sys; names = {name.upper() for name in os.environ};"
        "sys.exit(3 if 'DEPLOYMENT' in names and"
        " not names & {'JOBS_SIGNING_KEY', 'HEALTHCHECKS_PING_KEY'} else 4)"
    )
    assert server.run_command([sys.executable, "-c", check]) == 3


def test_a_run_that_never_ends_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "RUN_LIMIT", timedelta(seconds=0.5))
    assert server.run_command([sys.executable, "-c", "import time; time.sleep(30)"]) == 1


def test_a_command_ended_by_a_signal_is_reported_as_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Python gives such a code as a negative number; Healthchecks takes 0 to 255."""
    ended = subprocess.CompletedProcess[bytes]([], -9)
    monkeypatch.setattr(server.subprocess, "run", lambda *_args, **_options: ended)
    assert server.run_command(["fsa-jobs"]) == 1


def test_the_exit_code_is_reported(settings: ServerSettings) -> None:
    pings: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        pings.append(request)
        return httpx.Response(200 if len(pings) == 3 else 503)

    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        server.report(client, settings.healthchecks_ping_key, "daily", 1, wait=lambda _s: None)

    assert {str(ping.url) for ping in pings} == {f"https://hc-ping.com/{PING_KEY}/spendish-daily/1"}
    assert [(ping.method, ping.content) for ping in pings] == [("POST", b"")] * 3


def test_nothing_secret_is_logged(
    http: httpx.Client,
    settings: ServerSettings,
    log_output: StringIO,
    capfd: pytest.CaptureFixture[str],
) -> None:
    call(http, "/run/daily")
    http.post("/run/daily", headers={"Authorization": "Bearer guess-made-up"})

    def unreachable(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"no route to {PING_KEY}")

    with httpx.Client(transport=httpx.MockTransport(unreachable)) as client:
        server.report(client, settings.healthchecks_ping_key, "daily", 0, wait=lambda _s: None)

    written = log_output.getvalue() + "".join(capfd.readouterr())
    assert "job report failed" in written
    for secret in (KEY, PING_KEY, "guess-made-up"):
        assert secret not in written


def test_a_short_key_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBS_SIGNING_KEY", "short-made-up")
    monkeypatch.setenv("HEALTHCHECKS_PING_KEY", PING_KEY)
    with pytest.raises(ValidationError, match="jobs_signing_key") as refused:
        ServerSettings()  # pyright: ignore[reportCallIssue] - read from the environment
    assert "short-made-up" not in str(refused.value)
