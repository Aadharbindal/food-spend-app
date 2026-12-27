"""``fsa-jobs-server``: starts the maintenance jobs and the backup when a timer asks (M4 design
5.2). The free host has no scheduler, so Supabase's ``pg_cron`` calls this service instead.

    POST /run/<hourly|daily|weekly|backup>    Authorization: Signature <time>.<HMAC>
    GET  /                                    the host's health check

The timer signs the path and the time with ``JOBS_SIGNING_KEY``. The database keeps a sent call
where its other logins can read it, so a call must not hold a secret that works for long.

A call answers at once: 202 when it started the group, 200 when the group was already asked for
within ``WINDOW``. The timer calls twice, because the first call may only wake a sleeping server.
The runs go one after the other, each as a program of its own (``fsa-jobs scheduled`` or
``fsa-backup run``) that reads its own env file, so this process holds no database login and no
key. The exit code, and nothing else, then goes to Healthchecks.io, which emails the owner about a
failed or a missing run.

The window is kept in memory. After a restart a group may run again, which every job allows.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import queue
import re
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from datetime import datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Final, Literal, get_args, override

import httpx
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import RELEASE_HEADER, SERVICE_HTTP_TIMEOUT, SETTINGS_ERRORS
from app.config.clock import Clock, utc_now
from app.config.logging import configure_logging, error_fields
from app.jobs.child_environment import environment_without
from app.jobs.runner import report_config_error

__all__ = [
    "GROUPS",
    "WINDOW",
    "SIGNATURE_LIFE",
    "Group",
    "GroupRunner",
    "ServerSettings",
    "main",
    "open_server",
    "signature",
]

logger = logging.getLogger(__name__)

type Group = Literal["hourly", "daily", "weekly", "backup"]
GROUPS: Final[tuple[Group, ...]] = get_args(Group.__value__)

# A group is started at most once in this time. The timer's second call comes minutes later.
WINDOW: Final = timedelta(minutes=30)
# How far a call's time may be from ours: one that woke the server arrives minutes late.
SIGNATURE_LIFE: Final = timedelta(minutes=5)
# A run that hangs must not hold up the others for ever.
RUN_LIMIT = timedelta(minutes=30)
_FAILED: Final = 1
_SIGNATURE: Final = re.compile(r"Signature ([0-9]{1,12})\.[0-9a-f]{64}")
_PING_TRIES: Final = 3
_PING_WAIT_SECONDS: Final = 5.0
_GROUP_AT: Final[dict[str, Group]] = {f"/run/{group}": group for group in GROUPS}
# The timer's call has a small body, which means nothing. It is read so that closing the
# connection does not cut off the answer.
_MAX_BODY_BYTES: Final = 4096


class ServerSettings(BaseSettings):
    """From the environment only. The two files hold the settings of the programs it starts."""

    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    jobs_signing_key: SecretStr = Field(min_length=32)
    healthchecks_ping_key: SecretStr = Field(min_length=1)
    jobs_env_file: Path = Path("/etc/secrets/jobs.env")
    backup_env_file: Path = Path("/etc/secrets/backup.env")
    port: int = 8080
    release: str = ""  # the image sets it, as for the API (``Settings.release``)


class GroupRunner:
    """Runs the requested groups in the order they came, one at a time, in a thread of its own."""

    def __init__(
        self,
        start: Callable[[Group], int],
        report: Callable[[Group, int], None],
        clock: Clock,
    ) -> None:
        self._start = start
        self._report = report
        self._clock = clock
        self._lock = threading.Lock()
        self._requested: dict[Group, datetime] = {}
        self._waiting: queue.SimpleQueue[Group] = queue.SimpleQueue()
        threading.Thread(target=self._work, name="groups", daemon=True).start()

    def request(self, group: Group) -> bool:
        """Has the group run; False when it was requested within ``WINDOW`` already."""
        now = self._clock()
        with self._lock:
            last = self._requested.get(group)
            if last is not None and now - last < WINDOW:
                return False
            self._requested[group] = now
        self._waiting.put(group)
        return True

    def _work(self) -> None:
        while True:
            group = self._waiting.get()
            code = _FAILED
            try:
                code = self._start(group)
            except Exception as error:  # a bug here must not end the thread: nothing would run
                logger.error("job group crashed", extra={"fields": error_fields(error)})
            logger.info("job group ended", extra={"fields": {"group": group, "exit_code": code}})
            try:
                self._report(group, code)
            except Exception as error:
                logger.error("job report crashed", extra={"fields": error_fields(error)})


def command_of(group: Group, settings: ServerSettings) -> list[str]:
    if group == "backup":
        return ["fsa-backup", "run", "--env-file", str(settings.backup_env_file)]
    return ["fsa-jobs", "scheduled", group, "--env-file", str(settings.jobs_env_file)]


def run_command(command: list[str]) -> int:
    """Runs the program, whose summary lines and logs go to this process's own output, and answers
    its exit code. One that cannot start, never ends or is killed counts as failed."""
    try:
        ended = subprocess.run(  # noqa: S603 - fixed commands (`command_of`)
            command,
            stdin=subprocess.DEVNULL,
            env=environment_without(ServerSettings),
            timeout=RUN_LIMIT.total_seconds(),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        logger.error("job group could not run", extra={"fields": error_fields(error)})
        return _FAILED
    return ended.returncode if ended.returncode >= 0 else _FAILED


def report(
    http: httpx.Client,
    ping_key: SecretStr,
    group: Group,
    code: int,
    *,
    wait: Callable[[float], None] = time.sleep,
) -> None:
    """Tells Healthchecks.io the exit code. A report that is lost looks like a missing run, so the
    owner still hears of it."""
    url = f"https://hc-ping.com/{ping_key.get_secret_value()}/spendish-{group}/{code}"
    for left in reversed(range(_PING_TRIES)):
        try:
            if http.post(url).is_success:
                return
        except httpx.HTTPError:
            pass  # its text may name the URL, which holds the key
        if left:
            wait(_PING_WAIT_SECONDS)
    logger.error("job report failed", extra={"fields": {"group": group}})


def signature(key: SecretStr, path: str, at: int) -> str:
    """The ``Authorization`` of a call to ``path`` at ``at`` (Unix seconds).
    ``private.call_jobs`` in ``supabase/hosted/schedules.sql`` makes the same."""
    message = f"{at}.{path}".encode()
    digest = hmac.new(key.get_secret_value().encode(), message, hashlib.sha256).hexdigest()
    return f"Signature {at}.{digest}"


def _is_signed(given: str, key: SecretStr, path: str, now: datetime) -> bool:
    found = _SIGNATURE.fullmatch(given)
    if found is None:
        return False
    at = int(found[1])
    in_time = abs(now.timestamp() - at) <= SIGNATURE_LIFE.total_seconds()
    return hmac.compare_digest(given, signature(key, path, at)) and in_time


def _handler(
    runner: GroupRunner, key: SecretStr, clock: Clock, release: str
) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        timeout = 10  # seconds a silent connection may hold a thread
        server_version = "jobs"
        sys_version = ""

        def do_GET(self) -> None:
            if self.path == "/":
                self._answer(HTTPStatus.OK, "ok", {RELEASE_HEADER: release} if release else {})
            else:
                self._answer(HTTPStatus.NOT_FOUND, "not found")

        do_HEAD = do_GET

        def do_POST(self) -> None:
            self._skip_body()
            if not _is_signed(self.headers.get("Authorization", ""), key, self.path, clock()):
                self._answer(HTTPStatus.UNAUTHORIZED, "unauthorized")
                return
            group = _GROUP_AT.get(self.path)
            if group is None:
                self._answer(HTTPStatus.NOT_FOUND, "not found")
            elif runner.request(group):
                self._answer(HTTPStatus.ACCEPTED, "started")
            else:
                self._answer(HTTPStatus.OK, "already")

        def _skip_body(self) -> None:
            length = self.headers.get("Content-Length", "")
            if length.isascii() and length.isdigit():
                self.rfile.read(min(int(length), _MAX_BODY_BYTES))

        def _answer(self, status: HTTPStatus, text: str, headers: Mapping[str, str] = {}) -> None:
            body = f"{text}\n".encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        @override
        def log_message(self, format: str, *args: object) -> None:
            """Nothing: the default line holds the caller's address and whatever it sent."""

    return Handler


@contextmanager
def open_server(
    runner: GroupRunner, key: SecretStr, clock: Clock, *, port: int, release: str
) -> Generator[ThreadingHTTPServer]:
    with ThreadingHTTPServer(("", port), _handler(runner, key, clock, release)) as opened:
        yield opened


def main() -> None:
    """The ``fsa-jobs-server`` console script."""
    configure_logging()
    try:
        settings = ServerSettings()  # pyright: ignore[reportCallIssue] - read from the environment
    except SETTINGS_ERRORS as error:
        raise SystemExit(report_config_error("jobs-server", error).exit_code) from None
    # The first process of a container gets no default handling of the stop signal.
    signal.signal(signal.SIGTERM, lambda _signal, _frame: os._exit(0))
    with httpx.Client(timeout=SERVICE_HTTP_TIMEOUT) as http:
        runner = GroupRunner(
            lambda group: run_command(command_of(group, settings)),
            lambda group, code: report(http, settings.healthchecks_ping_key, group, code),
            utc_now,
        )
        opened = open_server(
            runner,
            settings.jobs_signing_key,
            utc_now,
            port=settings.port,
            release=settings.release,
        )
        with opened as server:
            server.serve_forever()
