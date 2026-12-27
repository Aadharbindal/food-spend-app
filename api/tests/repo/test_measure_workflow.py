"""Pins the measuring build (docs/ops/measure-release-build.md): when it runs, what it reaches, and
which workflows can build it. What the flag changes in the app is pinned by
`app/app.config.test.ts`."""

import re
from pathlib import Path

import pytest
from tests.db_harness import Stack

GITHUB = Path(__file__).resolve().parents[3] / ".github"
WORKFLOWS = GITHUB / "workflows"
MEASURE = WORKFLOWS / "android-measure-apk.yml"
# Builds every release-type APK; its input `local` makes the measuring build.
ACTION = GITHUB / "actions" / "release-apk" / "action.yml"
LOCAL = 'local: "true"'
FLAG = "SPENDISH_MEASURE_BUILD"
# Lets a release build talk plain http (app/src/lib/config.ts).
ALLOW_HTTP = "EXPO_PUBLIC_ALLOW_HTTP"


def _text() -> str:
    return MEASURE.read_text(encoding="utf-8")


def _setting(name: str) -> str:
    match = re.search(
        rf'^ +{name}: "?([^"\s]+)"?(?: #.*)?$', ACTION.read_text(encoding="utf-8"), re.MULTILINE
    )
    assert match, f"the action no longer sets {name}"
    return match.group(1)


def test_only_a_push_to_a_measure_branch_starts_it() -> None:
    match = re.search(r"^on:\n((?:  .*\n)+)", _text(), re.MULTILINE)
    assert match
    assert match.group(1) == '  push:\n    branches: ["measure/**"]\n'


@pytest.mark.parametrize("flag", [FLAG, ALLOW_HTTP])
def test_only_the_action_sets_the_flags(flag: str) -> None:
    assert _setting(flag) == "1"
    workflows = list(WORKFLOWS.iterdir())
    assert workflows
    assert [path.name for path in workflows if flag in path.read_text(encoding="utf-8")] == []


def test_the_action_sets_them_only_when_asked() -> None:
    before, _, after = ACTION.read_text(encoding="utf-8").partition("      env:\n")
    assert before.rindex("- if: inputs.local == 'true'") > before.rindex("- uses:")
    assert FLAG in after
    assert FLAG not in before
    assert 'default: "false"' in before


def test_only_these_workflows_ask() -> None:
    asking = {p.name for p in WORKFLOWS.iterdir() if LOCAL in p.read_text(encoding="utf-8")}
    assert asking == {"android-measure-apk.yml", "e2e.yml"}


def test_a_measure_branch_builds_no_debug_apk() -> None:
    debug = (WORKFLOWS / "android-debug-apk.yml").read_text(encoding="utf-8")
    assert "branches-ignore: [main, 'measure/**']" in debug


def test_it_reaches_this_machine_only_and_is_kept_for_a_week() -> None:
    assert _setting("EXPO_PUBLIC_SUPABASE_URL") == "http://127.0.0.1:54321"
    assert _setting("EXPO_PUBLIC_API_URL") == "http://127.0.0.1:8000"
    assert "secrets." not in _text()
    assert "architectures: arm64-v8a\n" in _text()
    assert "retention-days: 7" in _text()


@pytest.mark.db
def test_its_key_is_the_one_every_local_stack_has(stack: Stack) -> None:
    """Fails when a CLI upgrade changes the default: copy PUBLISHABLE_KEY from `supabase status`."""
    assert _setting("EXPO_PUBLIC_SUPABASE_ANON_KEY") == stack.publishable_key
