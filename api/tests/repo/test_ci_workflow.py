"""Pins the services the gate starts, in CI and on a developer's machine alike, and the
Android release build in CI.

The db-marked tests reach the local stack through the HTTP gateway at :54321 (Kong): the JWKS,
the Auth admin API, the Storage API and PostgREST. If the start script excludes one
of those services, every db test fails under FSA_REQUIRE_DB=1, so it must never exclude them.
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
GATE = REPO_ROOT / "scripts" / "check"
START_SCRIPT = REPO_ROOT / "scripts" / "start-supabase"
# `-x a,b,c` on the `supabase start` command line.
EXCLUDE_LIST = re.compile(r"supabase start[^\n]*\n?\s*-x\s+([\w,-]+)")
SERVICES_THE_DB_TESTS_NEED = {"kong", "postgrest", "gotrue", "storage-api"}


def _excluded_services() -> set[str]:
    match = EXCLUDE_LIST.search(START_SCRIPT.read_text(encoding="utf-8"))
    assert match, "scripts/start-supabase no longer has an -x exclude list"
    return set(match.group(1).split(","))


def test_ci_and_the_local_gate_start_the_same_services() -> None:
    for caller in (CI_WORKFLOW, GATE):
        text = caller.read_text(encoding="utf-8")
        assert "bash scripts/start-supabase" in text
        assert "supabase start" not in text


def test_every_service_the_db_tests_need_is_started() -> None:
    assert _excluded_services() & SERVICES_THE_DB_TESTS_NEED == set()


def test_services_nothing_uses_are_not_started() -> None:
    assert {"studio", "realtime", "mailpit"} <= _excluded_services()


def test_ci_compiles_the_android_release_build_within_a_time_limit() -> None:
    job = CI_WORKFLOW.read_text(encoding="utf-8").split("  android-build:", 1)[1]
    job = job.split("\n  secrets:", 1)[0]
    assert "working-directory: app" in job
    assert "npx expo prebuild --platform android --no-install" in job
    assert "./gradlew assembleRelease" in job
    assert re.search(r"timeout-minutes: \d+", job)
