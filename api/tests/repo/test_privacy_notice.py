"""Pins the privacy notice to the settings the API accepts and to the retention schedule.

`POST /v1/consent` accepts only the configured notice version and the SHA-256 of the notice's
text, so an edit to `docs/legal/privacy-notice.md` must bump the hash in the env templates in
the same change. `.gitattributes` checks every text file out with LF endings, so the bytes on
disk, and with them the hash, are the same on Windows and on Linux CI; a test below pins that.
"""

import hashlib
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
NOTICE = REPO_ROOT / "docs" / "legal" / "privacy-notice.md"
NOTICE_VERSION = "v3"
GRIEVANCE_EMAIL = "spendish.app01@gmail.com"
ENV_TEMPLATES = [".env.example", ".env.jobs.example"]
# Every retention threshold of the global constraints (spec 6 and foundation 7.7).
RETENTION_THRESHOLDS = [
    "1 day",
    "7 days",
    "30 days",
    "37 days",
    "60 days",
    "90 days",
    "1 year",
    "3 years",
]
# The foundation 7.7 retention rows that are easy to forget: data kept on the phone, the API's
# access logs, and the sign-in records the Auth provider keeps.
RETENTION_ITEMS = [
    "On your phone",
    "API access logs",
    "Sign-in records",
    "An order email",
    "Your Spendish address",
    "The link Gmail sends",
]
# What the app keeps in files on the phone, and for how long (`uploadQueue.ts`,
# `shareIntake.ts`, `pdfCache.ts` and `dataExport.ts` in app/src).
PHONE_FILES = [
    "waiting to upload",
    "24 hours after you added it",
    "fingerprints of the last 500 files you shared",
    "The fingerprints stay after you sign out",
    "the list is deleted when you sign out",
    "original PDF you opened",
    '"Export my data"',
    "10 minutes or more after sharing the file",
    "whether the app lock is on",
    "The reminder itself stops when you sign out",
    "the saving goal you set",
    "the weeks in which you said you ordered nothing",
    "your Spendish address for order emails",
    "The spreadsheet and the picture are deleted in the same way",
]
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _env_value(template: str, name: str) -> str:
    text = (REPO_ROOT / "api" / template).read_text(encoding="utf-8")
    match = re.search(rf"^{name}=(.*)$", text, flags=re.MULTILINE)
    assert match, f"{name} is missing from api/{template}"
    return match.group(1).strip()


def _notice_text() -> str:
    return NOTICE.read_text(encoding="utf-8")


def test_notice_is_stored_with_lf_endings() -> None:
    assert b"\r" not in NOTICE.read_bytes()


@pytest.mark.parametrize("template", ENV_TEMPLATES)
def test_env_example_holds_the_notice_hash(template: str) -> None:
    assert (
        _env_value(template, "CONSENT_NOTICE_SHA256")
        == hashlib.sha256(NOTICE.read_bytes()).hexdigest()
    )


@pytest.mark.parametrize("template", ENV_TEMPLATES)
def test_env_example_holds_the_notice_version(template: str) -> None:
    assert _env_value(template, "CONSENT_NOTICE_VERSION") == NOTICE_VERSION
    assert f"Version: {NOTICE_VERSION}" in _notice_text()


@pytest.mark.parametrize("threshold", RETENTION_THRESHOLDS)
def test_notice_states_every_retention_row(threshold: str) -> None:
    assert threshold in _notice_text()


@pytest.mark.parametrize("item", RETENTION_ITEMS)
def test_notice_lists_every_retention_item(item: str) -> None:
    rows = [line for line in _notice_text().splitlines() if line.startswith(f"| {item}")]
    assert len(rows) == 1, f"the retention table has no row for {item!r}"


@pytest.mark.parametrize("words", PHONE_FILES)
def test_notice_says_which_files_stay_on_the_phone(words: str) -> None:
    [row] = [line for line in _notice_text().splitlines() if line.startswith("| On your phone")]
    assert words in row


def test_notice_names_who_receives_the_order_emails() -> None:
    [row] = [line for line in _notice_text().splitlines() if line.startswith("| CloudMailin")]
    for words in ("OpenAI", "60 days", "**outside India**"):
        assert words in row


def test_the_notice_names_the_spendish_address_and_no_other() -> None:
    """No personal address of the owner belongs in a public text."""
    assert EMAIL.findall(_notice_text()) == [GRIEVANCE_EMAIL]


def test_the_notice_is_final() -> None:
    text = _notice_text()
    assert [left for left in ("PLACEHOLDER", "draft", ".invalid", "planned") if left in text] == []
