"""Pins the services CI starts for the gate.

The db-marked tests reach the local stack through the HTTP gateway at :54321 (Kong): the JWKS,
the Auth admin API, the Storage API and PostgREST. If CI excludes one of those services, every
db test fails under FSA_REQUIRE_DB=1, so the start step must never exclude them.
"""

import re
from pathlib import Path

CI_WORKFLOW = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "ci.yml"
# `-x a,b,c` on the `supabase start` command line.
EXCLUDE_LIST = re.compile(r"supabase start[^\n]*\n?\s*-x\s+([\w,-]+)")
SERVICES_THE_DB_TESTS_NEED = {"kong", "postgrest", "gotrue", "storage-api"}


def _excluded_services() -> set[str]:
    match = EXCLUDE_LIST.search(CI_WORKFLOW.read_text(encoding="utf-8"))
    assert match, "ci.yml no longer starts Supabase with an -x exclude list"
    return set(match.group(1).split(","))


def test_ci_starts_every_service_the_db_tests_need() -> None:
    assert _excluded_services() & SERVICES_THE_DB_TESTS_NEED == set()


def test_ci_still_excludes_services_nothing_uses() -> None:
    assert {"studio", "realtime", "mailpit"} <= _excluded_services()
