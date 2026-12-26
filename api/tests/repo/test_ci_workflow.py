"""Pins the Android release build in CI (the gate's services: test_start_supabase.py)."""

import re
from pathlib import Path

CI_WORKFLOW = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "ci.yml"


def test_ci_compiles_the_android_release_build_within_a_time_limit() -> None:
    job = CI_WORKFLOW.read_text(encoding="utf-8").split("  android-build:", 1)[1]
    job = job.split("\n  secrets:", 1)[0]
    assert "working-directory: app" in job
    assert "npx expo prebuild --platform android --no-install" in job
    assert "./gradlew assembleRelease" in job
    assert re.search(r"timeout-minutes: \d+", job)
