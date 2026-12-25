"""Pins the sign-in email to what the app asks for: a 6-digit code, not a link.

Supabase's default emails hold only a link, so without these templates nobody could sign in.
"""

import re
from pathlib import Path

import pytest

SUPABASE = Path(__file__).resolve().parents[3] / "supabase"
CONFIG = (SUPABASE / "config.jsonc").read_text(encoding="utf-8")


@pytest.mark.parametrize("email", ["magic_link", "confirmation"])
def test_sign_in_emails_hold_the_code_and_no_link(email: str) -> None:
    match = re.search(rf'^\s*"{email}": \{{[^}}]*"content_path": "([^"]+)"', CONFIG, re.MULTILINE)
    assert match, f"supabase/config.jsonc sets no {email} template"
    template = (SUPABASE.parent / match.group(1)).read_text(encoding="utf-8")
    assert "{{ .Token }}" in template
    assert "ConfirmationURL" not in template


def test_the_code_has_the_length_and_life_the_app_and_the_email_name() -> None:
    assert re.search(r'^\s*"otp_length": 6,', CONFIG, re.MULTILINE)
    assert re.search(r'^\s*"otp_expiry": 3600,', CONFIG, re.MULTILINE)
