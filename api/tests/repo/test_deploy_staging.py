"""Pins the staging deploy: when the workflow may run and what it is given, and what
`scripts/deploy-staging` does when a release does not come up. The script's runs use no network:
its `curl` and `sleep` are shell functions, which bash loads from the file in BASH_ENV."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "deploy-staging"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "deploy-staging.yml"
BASH = shutil.which("bash")
needs_bash = pytest.mark.skipif(BASH is None, reason="needs bash on PATH")

IMAGE = "ghcr.io/owner/image"
NEW = f"sha256:{'a' * 64}"
OLD = f"sha256:{'b' * 64}"
API_HOOK = "https://api.example.test/deploy/srv-api?key=api-hook-secret"
JOBS_HOOK = "https://api.example.test/deploy/srv-jobs?key=jobs-hook-secret"
# Settings come on stdin (`--config -`), so what the log holds of a URL came from there. A deploy
# hook answers $HOOK_STATUS; any other address the release in $LIVE_RELEASE.
FAKE_COMMANDS = """
curl() {
  echo "$*" >>"$FAKES/arguments.log"
  local config
  config=$(cat)
  echo "$config" >>"$FAKES/urls.log"
  case "$config" in
    */deploy/*) printf '%s' "$HOOK_STATUS" ;;
    *) printf 'HTTP/2 200\\r\\nx-release: %s\\r\\n' "$LIVE_RELEASE" ;;
  esac
}
sleep() { :; }
"""


@dataclass
class Run:
    returncode: int
    output: str
    arguments: str
    deploys: list[str]


def _deploy(
    tmp_path: Path, *, live: str = "commit-new", hook: str = "200", previous: str = OLD
) -> Run:
    assert BASH is not None
    fakes = tmp_path / "fakes.sh"
    fakes.write_text(FAKE_COMMANDS, encoding="utf-8", newline="\n")
    done = subprocess.run(  # noqa: S603 - our own script
        [BASH, str(SCRIPT)],
        env={
            **os.environ,
            "BASH_ENV": str(fakes),
            "DEPLOY_TRIES": "2",
            "FAKES": tmp_path.as_posix(),
            "HOOK_STATUS": hook,
            "LIVE_RELEASE": live,
            "IMAGE": IMAGE,
            "DIGEST": NEW,
            "PREVIOUS": previous,
            "RELEASE": "commit-new",
            "APP_VERSION": "0.1.0",
            "API_DEPLOY_HOOK": API_HOOK,
            "JOBS_DEPLOY_HOOK": JOBS_HOOK,
            "API_URL": "https://live-api.example.test",
            "JOBS_URL": "https://live-jobs.example.test",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    urls = (tmp_path / "urls.log").read_text(encoding="utf-8")
    return Run(
        done.returncode,
        done.stdout + done.stderr,
        (tmp_path / "arguments.log").read_text(encoding="utf-8"),
        [" ".join(deploy) for deploy in re.findall(r'srv-(\w+)\?key=[\w-]+&imgURL=(\S+?)"', urls)],
    )


def _encoded(digest: str) -> str:
    return f"{IMAGE}@{digest}".replace("/", "%2F").replace("@", "%40").replace(":", "%3A")


@needs_bash
def test_a_release_that_comes_up_is_deployed_once(tmp_path: Path) -> None:
    run = _deploy(tmp_path)
    assert run.returncode == 0, run.output
    assert run.deploys == [f"api {_encoded(NEW)}", f"jobs {_encoded(NEW)}"]


@needs_bash
def test_a_release_that_never_comes_up_is_taken_back(tmp_path: Path) -> None:
    """The old release still answers, healthy: only the release's own name counts."""
    run = _deploy(tmp_path, live="commit-old")
    assert run.returncode == 1
    assert run.deploys[2:] == [f"api {_encoded(OLD)}", f"jobs {_encoded(OLD)}"]


@needs_bash
def test_the_first_release_has_nothing_to_go_back_to(tmp_path: Path) -> None:
    run = _deploy(tmp_path, live="", previous="")
    assert run.returncode == 1
    assert len(run.deploys) == 2


@needs_bash
def test_a_refused_deploy_fails(tmp_path: Path) -> None:
    assert _deploy(tmp_path, hook="400").returncode == 1


@needs_bash
def test_no_secret_is_printed_or_put_on_a_command_line(tmp_path: Path) -> None:
    run = _deploy(tmp_path, live="commit-old")
    for secret in ("hook-secret", "srv-", "live-api", "live-jobs"):
        assert secret not in run.output + run.arguments


# --- the workflow ----------------------------------------------------------------------------


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def test_it_starts_by_hand_only_and_waits_for_the_owner() -> None:
    match = re.search(r"^on:\n((?:  .*\n)+)", _text(), re.MULTILINE)
    assert match
    assert match.group(1) == "  workflow_dispatch:\n"
    assert re.search(r"^    environment: staging$", _text(), re.MULTILINE)
    assert re.search(r"^    if: github\.ref == 'refs/heads/main'$", _text(), re.MULTILINE)


def test_its_actions_are_pinned() -> None:
    used = re.findall(r"uses: (\S+)", _text())
    assert used
    assert [action for action in used if not re.search(r"@[0-9a-f]{40}$", action)] == []


def test_the_local_seed_never_reaches_the_hosted_database() -> None:
    """It makes logins whose passwords are public."""
    assert "supabase db push" in _text()
    assert "seed" not in _text()


def test_the_migrations_go_to_the_hosted_database() -> None:
    """Without --remote the CLI pushes to a local database, and the runner has none."""
    pushes = [line.strip() for line in _text().splitlines() if "supabase db push" in line]
    assert pushes == ["npx supabase db push --remote --yes"]


def test_secrets_are_given_as_environment_variables_only() -> None:
    lines = [line.strip() for line in _text().splitlines() if "secrets." in line]
    assert lines
    pattern = r"[A-Z_]+: \$\{\{ secrets\.[A-Z_]+ \}\}"
    assert [line for line in lines if not re.fullmatch(pattern, line)] == []


def test_every_run_has_a_release_name_of_its_own() -> None:
    """With the commit alone, a second run of one commit would take the old instance for the new."""
    name = "$GITHUB_SHA-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
    assert _text().count(f"RELEASE={name}") + _text().count(f'RELEASE="{name}"') == 1
    assert '--build-arg "RELEASE=$RELEASE"' in _text()


def test_the_registry_failing_is_not_taken_for_a_first_deploy() -> None:
    assert "|| true" not in _text()
    assert 'echo "digest=$(' not in _text()


def test_the_image_is_checked_before_it_is_published() -> None:
    assert _text().index("scripts/check-image") < _text().index("docker push")
