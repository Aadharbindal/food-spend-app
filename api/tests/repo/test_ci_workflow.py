"""Pins the jobs in CI (the gate's services: test_start_supabase.py)."""

import re
from pathlib import Path

CI_WORKFLOW = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "ci.yml"


def _job(name: str, next_job: str) -> str:
    job = CI_WORKFLOW.read_text(encoding="utf-8").split(f"\n  {name}:\n", 1)[1]
    return job.split(f"\n  {next_job}:\n", 1)[0]


def test_ci_runs_the_gate_within_a_time_limit() -> None:
    job = _job("api", "android-build")
    assert "run: bash scripts/check" in job
    assert re.search(r"timeout-minutes: \d+", job)


def test_ci_compiles_the_android_release_build_within_a_time_limit() -> None:
    job = _job("android-build", "secrets")
    assert "working-directory: app" in job
    assert "npx expo prebuild --platform android --no-install" in job
    assert "./gradlew assembleRelease" in job
    assert re.search(r"timeout-minutes: \d+", job)
