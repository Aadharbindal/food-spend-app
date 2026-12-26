"""Pins scripts/start-supabase: which services the gate runs against, in CI and on a developer's
machine alike, and that it goes on only once they are ready.

The db-marked tests reach the local stack through the HTTP gateway at :54321 (Kong): the JWKS,
the Auth admin API, the Storage API and PostgREST. If the start script excludes one of those
services, every db test fails under FSA_REQUIRE_DB=1, so it must never exclude them.

The runs below use no Docker: the script's `npx`, `docker`, `curl` and `sleep` are shell functions,
which bash loads from the file in BASH_ENV.
"""

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "start-supabase"
CALLERS = [REPO_ROOT / ".github" / "workflows" / "ci.yml", REPO_ROOT / "scripts" / "check"]
# `-x a,b,c` on the `supabase start` command line.
EXCLUDE_LIST = re.compile(r"supabase start[^\n]*\\\n\s*-x\s+([\w,-]+)")
SERVICES_THE_DB_TESTS_NEED = {"kong", "postgrest", "gotrue", "storage-api"}
# Resolve bash explicitly: on Windows a bare "bash" can pick WSL's System32 bash instead of Git's.
BASH = shutil.which("bash")
needs_bash = pytest.mark.skipif(BASH is None, reason="needs bash on PATH")

SERVICES = ("db", "kong", "auth", "rest", "storage")
HEALTHY = {service: "running|Up 2 minutes (healthy)" for service in SERVICES} | {
    "rest": "running|Up 2 minutes"  # it has no health check
}
# `docker ps` answers with the next file of $FAKES each time, and stays at the last one.
FAKE_COMMANDS = """
npx() {
  echo "$*" >>"$FAKES/npx.log"
  case "$*" in *" status") return "$STATUS_EXIT" ;; esac
}
docker() {
  cat "$FAKES/docker.now"
  if [ -e "$FAKES/docker.next" ]; then mv "$FAKES/docker.next" "$FAKES/docker.now"; fi
}
curl() { return "$CURL_EXIT"; }
sleep() { :; }
"""


def _excluded_services() -> set[str]:
    match = EXCLUDE_LIST.search(SCRIPT.read_text(encoding="utf-8"))
    assert match, "scripts/start-supabase no longer has an -x exclude list"
    return set(match.group(1).split(","))


def test_ci_and_the_local_gate_start_the_same_services() -> None:
    for caller in CALLERS:
        text = caller.read_text(encoding="utf-8")
        assert "bash scripts/start-supabase" in text
        assert "supabase start" not in text


def test_every_service_the_db_tests_need_is_started() -> None:
    assert _excluded_services() & SERVICES_THE_DB_TESTS_NEED == set()


def test_services_nothing_uses_are_not_started() -> None:
    assert {"studio", "realtime", "mailpit"} <= _excluded_services()


def test_it_waits_for_this_project_at_its_own_address() -> None:
    config = (REPO_ROOT / "supabase" / "config.jsonc").read_text(encoding="utf-8")
    script = SCRIPT.read_text(encoding="utf-8")
    project = re.search(r'"project_id": "([\w-]+)"', config)
    port = re.search(r'"api": \{.*?"port": (\d+)', config, re.DOTALL)
    assert project and port
    assert f"PROJECT={project.group(1)} " in script
    assert f"GATEWAY=http://127.0.0.1:{port.group(1)}/rest/v1/ " in script
    # A gateway that is up answers 502 for a PostgREST that is not: that must not count.
    assert re.search(r"curl [^\n]*--fail\b", script)


@dataclass
class Run:
    returncode: int
    stderr: str
    started: bool


def _containers(states: dict[str, str]) -> str:
    return "".join(f"supabase_{name}_food-spend-app|{state}\n" for name, state in states.items())


def _run(
    tmp_path: Path,
    *docker: dict[str, str],
    up: bool = False,
    gateway: bool = True,
    limit: int | str = 0,
) -> Run:
    """Runs the script; `docker` is what `docker ps` shows, first and then after a wait."""
    assert BASH is not None
    fakes = tmp_path / "fakes.sh"
    fakes.write_text(FAKE_COMMANDS, encoding="utf-8", newline="\n")
    for name, states in zip(("docker.now", "docker.next"), docker, strict=False):
        (tmp_path / name).write_text(_containers(states), encoding="utf-8", newline="\n")
    done = subprocess.run(  # noqa: S603 - fixed interpreter and script
        [BASH, SCRIPT.as_posix()],
        env=os.environ
        | {
            "BASH_ENV": fakes.as_posix(),
            "FAKES": tmp_path.as_posix(),
            "STATUS_EXIT": "0" if up else "1",
            "CURL_EXIT": "0" if gateway else "7",
            "SUPABASE_READY_LIMIT_SECONDS": str(limit),
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    npx = (tmp_path / "npx.log").read_text(encoding="utf-8")
    return Run(done.returncode, done.stderr, "supabase start" in npx)


@needs_bash
def test_it_starts_a_stack_that_is_down_and_uses_one_that_is_up(tmp_path: Path) -> None:
    assert _run(tmp_path, HEALTHY) == Run(0, "", started=True)
    (tmp_path / "npx.log").unlink()
    assert _run(tmp_path, HEALTHY, up=True) == Run(0, "", started=False)


@needs_bash
def test_it_waits_for_a_service_that_becomes_healthy_late(tmp_path: Path) -> None:
    starting = HEALTHY | {"storage": "running|Up 40 seconds (health: starting)"}
    assert _run(tmp_path, starting, HEALTHY, limit=30).returncode == 0


@needs_bash
@pytest.mark.parametrize("up", [False, True])
@pytest.mark.parametrize(
    ("service", "state"),
    [
        ("storage", "running|Up 3 minutes (unhealthy)"),
        ("storage", "running|Up 3 minutes (health: starting)"),
        ("rest", "exited|Exited (1) 2 minutes ago"),
        ("auth", "restarting|Restarting (1) 5 seconds ago"),
    ],
)
def test_at_the_limit_it_names_what_is_not_ready(
    tmp_path: Path, service: str, state: str, up: bool
) -> None:
    run = _run(tmp_path, HEALTHY | {service: state}, up=up)
    assert run.returncode == 1
    assert f"{service}: {state.split('|')[1]}" in run.stderr
    assert not [name for name in SERVICES if name != service and f"{name}: " in run.stderr]


@needs_bash
@pytest.mark.parametrize("limit", ["3m", "-1", "1.5"])
def test_a_limit_that_is_not_a_number_is_refused_before_anything_starts(
    tmp_path: Path, limit: str
) -> None:
    (tmp_path / "npx.log").touch()
    run = _run(tmp_path, HEALTHY, limit=limit)
    assert (run.returncode, run.started) == (2, False)
    assert f"not '{limit}'" in run.stderr


@needs_bash
def test_a_missing_container_and_a_silent_gateway_are_not_ready(tmp_path: Path) -> None:
    missing = {name: state for name, state in HEALTHY.items() if name != "auth"}
    run = _run(tmp_path, missing, gateway=False)
    assert run.returncode == 1
    assert "auth: no container" in run.stderr
    assert "gateway: no good answer" in run.stderr
