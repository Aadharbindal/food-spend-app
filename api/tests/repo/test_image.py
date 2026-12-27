"""Pins what the hosted image must be (api/Dockerfile). What it does when it runs is checked by
`scripts/check-image`, which CI's `image` job calls."""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DOCKERFILE = (REPO / "api" / "Dockerfile").read_text(encoding="utf-8")
FINAL_STAGE = DOCKERFILE[DOCKERFILE.rindex("\nFROM ") :]


def test_every_base_image_is_pinned_by_digest() -> None:
    bases = re.findall(r"^FROM (\S+)", DOCKERFILE, re.MULTILINE)
    assert len(bases) == 3
    assert [base for base in bases if not re.search(r":[\w.-]+@sha256:[0-9a-f]{64}$", base)] == []
    pythons = {base for base in bases if base.startswith("python:")}
    assert len(pythons) == 1  # built and run on the same one
    assert pythons.pop().startswith("python:3.13-")


def test_it_runs_as_a_plain_user_with_a_fixed_id() -> None:
    [user] = re.findall(r"^USER (\S+)", FINAL_STAGE, re.MULTILINE)
    assert user == "10001"


def test_its_user_may_read_the_hosts_secret_files() -> None:
    """Render gives `/etc/secrets` to group 1000."""
    assert "groupadd --gid 1000 secrets" in FINAL_STAGE
    assert re.search(r"useradd [^\n]*--groups secrets [^\n]*\bapp\b", FINAL_STAGE)


def test_it_is_a_hosted_deployment() -> None:
    assert re.search(r"^ENV .*\bDEPLOYMENT=hosted\b", FINAL_STAGE, re.MULTILINE)


def test_it_knows_its_release() -> None:
    """The deploy waits until the running service names the commit it was built from."""
    assert "\nARG RELEASE" in FINAL_STAGE
    assert re.search(r"^ENV RELEASE=\$RELEASE$", FINAL_STAGE, re.MULTILINE)


def test_the_server_replaces_the_shell() -> None:
    """The shell must not stay around: it would keep the secrets in an environment the PDF worker
    can read, and it would not pass on the stop signal."""
    [command] = re.findall(r"^CMD (.+)", FINAL_STAGE, re.MULTILINE)
    assert "exec uvicorn app.api.app:create_app --factory --no-access-log" in command
    assert "ENTRYPOINT" not in DOCKERFILE


def test_only_the_code_and_its_lockfile_reach_the_build() -> None:
    lines = (REPO / "api" / ".dockerignore").read_text(encoding="utf-8").splitlines()
    rules = [line for line in lines if line and not line.startswith("#")]
    assert rules == ["*", "!pyproject.toml", "!uv.lock", "!src", "**/__pycache__"]


def test_its_postgres_client_is_the_servers_version() -> None:
    config = (REPO / "supabase" / "config.jsonc").read_text(encoding="utf-8")
    [server] = re.findall(r'"major_version": (\d+)', config)
    assert re.findall(r"postgresql-client-(\d+)", DOCKERFILE) == [server]
