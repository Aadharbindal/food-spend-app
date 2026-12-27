"""Pins the behaviour of scripts/verify-pushed-signatures (the pre-push signature check).

Each test builds a throwaway git repo in tmp_path with its own SSH signing key, so nothing
touches the developer's real git config or keys. The key is generated at test time and lives
only in tmp_path.
"""

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "verify-pushed-signatures"
ZERO_SHA = "0" * 40
# Resolve bash explicitly: on Windows a bare "bash" can pick WSL's System32 bash instead of Git's.
BASH = shutil.which("bash") or "bash"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None
    or shutil.which("ssh-keygen") is None
    or shutil.which("git") is None,
    reason="needs bash, git and ssh-keygen on PATH",
)


@dataclass
class ScriptResult:
    returncode: int
    stderr: str


@dataclass
class Repo:
    path: Path
    env: dict[str, str]

    def git(self, *args: str) -> str:
        result = subprocess.run(  # noqa: S603
            ["git", *args],  # noqa: S607
            cwd=self.path,
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()

    def commit(self, name: str, *, signed: bool) -> str:
        (self.path / name).write_text(name, newline="\n")
        self.git("add", name)
        self.git("commit", "-q", "-S" if signed else "--no-gpg-sign", "-m", f"add {name}")
        return self.git("rev-parse", "HEAD")

    def run_script(self, stdin: str, *args: str) -> ScriptResult:
        completed = subprocess.run(  # noqa: S603
            [BASH, SCRIPT.as_posix(), *args],  # noqa: S607
            cwd=self.path,
            env=self.env,
            # Bytes, not text mode: text mode writes CRLF on Windows (git never does), and the
            # carriage return would end up glued to the last sha.
            input=stdin.encode(),
            capture_output=True,
            check=False,
        )
        return ScriptResult(completed.returncode, completed.stderr.decode(errors="replace"))


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    key = tmp_path / "signing_key"
    subprocess.run(  # noqa: S603
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "test@example.com", "-f", str(key)],  # noqa: S607
        check=True,
        capture_output=True,
    )
    public_key = key.with_suffix(".pub").read_text(encoding="utf-8").strip()
    signers = tmp_path / "allowed_signers"
    signers.write_text(f"test@example.com {public_key}\n", newline="\n")
    empty_global_config = tmp_path / "empty_gitconfig"
    empty_global_config.write_text("", newline="\n")

    work = tmp_path / "work"
    work.mkdir()
    # Without the variables a git hook sets: they name the developer's repository. An empty global
    # config keeps the developer's own git settings out of the throwaway repo.
    env = {
        **{name: value for name, value in os.environ.items() if not name.startswith("GIT_")},
        "GIT_CONFIG_GLOBAL": str(empty_global_config),
        "GIT_CONFIG_SYSTEM": os.devnull,
    }
    repo = Repo(work, env)
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.name", "Test")
    repo.git("config", "user.email", "test@example.com")
    repo.git("config", "gpg.format", "ssh")
    repo.git("config", "user.signingkey", key.as_posix())
    repo.git("config", "gpg.ssh.allowedSignersFile", signers.as_posix())
    return repo


def test_the_throwaway_repo_is_used_even_inside_a_git_hook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    """Git tells a hook where its repository is (GIT_DIR and others), and `git init` or `git commit`
    in another folder then still works on that one. The pre-push hook runs these tests."""
    outer = tmp_path / "outer.git"
    subprocess.run(["git", "init", "-q", "--bare", str(outer)], check=True)  # noqa: S603, S607
    before = (outer / "config").read_text(encoding="utf-8")
    monkeypatch.setenv("GIT_DIR", str(outer))

    repo: Repo = request.getfixturevalue("repo")
    repo.commit("a", signed=False)

    assert (outer / "config").read_text(encoding="utf-8") == before
    assert list((outer / "refs" / "heads").iterdir()) == []


def test_signed_new_branch_passes(repo: Repo) -> None:
    sha = repo.commit("a", signed=True)
    result = repo.run_script(f"refs/heads/main {sha} refs/heads/main {ZERO_SHA}\n", "origin")
    assert result.returncode == 0, result.stderr


def test_unsigned_commit_fails(repo: Repo) -> None:
    sha = repo.commit("a", signed=False)
    result = repo.run_script(f"refs/heads/main {sha} refs/heads/main {ZERO_SHA}\n", "origin")
    assert result.returncode == 1
    assert repo.git("rev-parse", "--short", sha) in result.stderr


def test_branch_deletion_is_skipped(repo: Repo) -> None:
    sha = repo.commit("a", signed=False)
    result = repo.run_script(f"(delete) {ZERO_SHA} refs/heads/old {sha}\n", "origin")
    assert result.returncode == 0, result.stderr


def test_missing_remote_argument_fails(repo: Repo) -> None:
    result = repo.run_script("")
    assert result.returncode != 0
    assert "usage" in result.stderr


def test_commit_on_another_remote_is_still_verified(repo: Repo) -> None:
    sha = repo.commit("a", signed=False)
    # The unsigned commit is known from the "fork" remote, but the push goes to "origin".
    repo.git("update-ref", "refs/remotes/fork/x", sha)
    result = repo.run_script(f"refs/heads/main {sha} refs/heads/main {ZERO_SHA}\n", "origin")
    assert result.returncode == 1
    assert repo.git("rev-parse", "--short", sha) in result.stderr
