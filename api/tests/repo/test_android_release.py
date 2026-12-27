"""Pins the testers' APK: what `scripts/sign-apk` refuses to sign, and that the workflow keeps the
signing key away from the build. The script runs with fakes of Android's tools, which bash loads
from the file in BASH_ENV."""

from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "sign-apk"
SEAL = REPO_ROOT / "scripts" / "seal-apk"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "android-release.yml"
BASH = shutil.which("bash")
needs_bash = pytest.mark.skipif(BASH is None, reason="needs bash on PATH")

FINGERPRINT = "ab" * 32
PASSWORD = "made-up-password"  # noqa: S105
KEYSTORE = b"made-up keystore"
BADGING = "package: name='app.spendish' versionCode='1000' versionName='0.1.0' compileSdk='36'"
# The keystore is kept as `apksigner` saw it, with its path, to show that it is gone afterwards.
FAKE_TOOLS = """
aapt2() { printf '%s\\n' "$BADGING"; }
apksigner() {
  echo "$*" >>"$FAKES/arguments.log"
  if [ "$1" = verify ]; then
    printf 'Signer #1 certificate DN: CN=Spendish\\n'
    printf 'Signer #1 certificate SHA-256 digest: %s\\n' "$SIGNED_WITH"
    return
  fi
  cp "$3" "$FAKES/keystore.seen"
  echo "$3" >"$FAKES/keystore.path"
  cp "${@: -1}" "$FAKES/signed.apk"
}
"""


def _sign(tmp_path: Path, **changes: str) -> subprocess.CompletedProcess[str]:
    assert BASH is not None
    fakes = tmp_path / "fakes.sh"
    fakes.write_text(FAKE_TOOLS, encoding="utf-8", newline="\n")
    (tmp_path / "built.apk").write_bytes(b"apk")
    return subprocess.run(  # noqa: S603 - our own script
        [BASH, SCRIPT.as_posix(), "built.apk", "signed.apk"],
        cwd=tmp_path,
        env={
            **os.environ,
            "BASH_ENV": fakes.as_posix(),
            "FAKES": tmp_path.as_posix(),
            "BADGING": BADGING,
            "SIGNED_WITH": FINGERPRINT,
            "VERSION": "0.1.0",
            "RELEASE_KEYSTORE": base64.b64encode(KEYSTORE).decode(),
            "RELEASE_KEYSTORE_PASSWORD": PASSWORD,
            "RELEASE_CERT_SHA256": FINGERPRINT,
            **changes,
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


@needs_bash
def test_the_released_app_is_signed_and_the_key_is_gone(tmp_path: Path) -> None:
    done = _sign(tmp_path)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "signed.apk").is_file()
    assert (tmp_path / "keystore.seen").read_bytes() == KEYSTORE
    seen_at = (tmp_path / "keystore.path").read_text(encoding="utf-8").strip()
    gone = subprocess.run([BASH or "", "-c", f"test ! -e '{seen_at}'"], check=False)  # noqa: S603
    assert gone.returncode == 0
    arguments = (tmp_path / "arguments.log").read_text(encoding="utf-8")
    assert PASSWORD not in arguments + done.stdout + done.stderr


@needs_bash
def test_the_fingerprint_may_be_written_as_keytool_prints_it(tmp_path: Path) -> None:
    printed = ":".join(["AB"] * 32)
    assert _sign(tmp_path, RELEASE_CERT_SHA256=printed).returncode == 0


@needs_bash
@pytest.mark.parametrize(
    "badging",
    [
        BADGING.replace("app.spendish", "app.spendish.dev"),
        BADGING.replace("app.spendish", "app.spendish.dev.measure"),
        BADGING.replace("0.1.0", "0.1.1"),
        f"{BADGING}\napplication-debuggable",
    ],
)
def test_another_build_is_not_signed(tmp_path: Path, badging: str) -> None:
    done = _sign(tmp_path, BADGING=badging)
    assert done.returncode == 1
    assert "ERROR: the APK" in done.stderr
    assert not (tmp_path / "arguments.log").exists()


@needs_bash
def test_an_apk_signed_with_another_key_is_removed(tmp_path: Path) -> None:
    done = _sign(tmp_path, SIGNED_WITH="cd" * 32)
    assert done.returncode == 1
    assert "another key" in done.stderr
    assert not (tmp_path / "signed.apk").exists()


@needs_bash
@pytest.mark.parametrize("missing", ["", "ab"])
def test_without_a_known_fingerprint_nothing_is_signed(tmp_path: Path, missing: str) -> None:
    done = _sign(tmp_path, RELEASE_CERT_SHA256=missing)
    assert done.returncode == 1
    assert not (tmp_path / "arguments.log").exists()


def _seal(folder: Path, how: str, source: str, to: str, passphrase: str) -> int:
    assert BASH is not None
    return subprocess.run(  # noqa: S603 - our own script
        [BASH, SEAL.as_posix(), how, source, to],
        cwd=folder,
        env={**os.environ, "APK_PASSPHRASE": passphrase},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        timeout=60,
    ).returncode


@needs_bash
def test_a_sealed_apk_opens_only_with_its_passphrase(tmp_path: Path) -> None:
    apk = b"https://files.example.com/testers" * 100
    (tmp_path / "plain.apk").write_bytes(apk)
    passphrase = "made-up passphrase of a good length"  # noqa: S105
    assert _seal(tmp_path, "seal", "plain.apk", "sealed", passphrase) == 0
    assert b"example.com" not in (tmp_path / "sealed").read_bytes()
    assert _seal(tmp_path, "open", "sealed", "opened.apk", passphrase) == 0
    assert (tmp_path / "opened.apk").read_bytes() == apk
    # A missing secret is an empty variable in a workflow.
    assert _seal(tmp_path, "seal", "plain.apk", "weak", "") == 1
    assert not (tmp_path / "weak").exists()


def test_only_sealed_files_are_uploaded() -> None:
    uploads = re.findall(
        r"uses: actions/upload-artifact.*\n +with:\n +name: \S+\n +path: (\S+)",
        WORKFLOW.read_text(encoding="utf-8"),
    )
    assert uploads == ["unsigned.sealed", "spendish-*.apk.sealed"]


def test_a_draft_notice_stops_the_release() -> None:
    """The app shows the notice for consent, so it must be final there too."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert text.index("bash scripts/build-site") < text.index("./.github/actions/release-apk")


def test_the_build_job_never_sees_the_signing_key() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    match = re.search(r"^on:\n((?:  .*\n)+)", text, re.MULTILINE)
    assert match
    assert match.group(1) == "  workflow_dispatch:\n"
    build, _, sign = text.partition("\n  sign:\n")
    assert "if: github.ref == 'refs/heads/main'" in build
    assert "RELEASE_KEYSTORE" not in build
    assert "environment: release" not in build
    assert "needs: build" in sign
    assert "environment: release" in sign
    assert "npm " not in sign
    # The measuring build allows http and has its own package.
    assert "local:" not in text
