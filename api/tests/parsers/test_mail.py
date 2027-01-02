"""Order emails as they are sent, on made-up ones (``build_swiggy_message``)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from tests.fixtures.synth.swiggy_email import (
    EMAIL_PII_MARKERS,
    SWIGGY_EMAIL_SPECS,
    build_swiggy_message,
    expected_swiggy_email,
)
from tests.golden import comparable

from app.parsers.mail import MAX_ATTACHMENTS, MailFormatError, read_mail
from app.parsers.models import ReviewReason
from app.parsers.pipeline import ParseOutcome, SnapshotStatus, parse_document
from app.parsers.registry import default_registry

SWIGGY = SWIGGY_EMAIL_SPECS["swiggy_email"]
PDF = b"%PDF-1.4 made up"


def parsed(raw: bytes) -> ParseOutcome:
    return parse_document(read_mail(raw).document, default_registry())


@pytest.mark.parametrize("name", sorted(SWIGGY_EMAIL_SPECS))
def test_an_email_is_read_as_its_printed_pdf_is(name: str) -> None:
    email = SWIGGY_EMAIL_SPECS[name]
    sent = "Fri, 01 Jan 2027 08:33:00 +0000" if email.ordered_at.month == 12 else None
    raw = build_swiggy_message(email, **({"sent": sent} if sent else {}))
    invoice = parsed(raw).invoice
    assert invoice is not None
    assert comparable(invoice) == expected_swiggy_email(email)
    assert ReviewReason.NEW_FINGERPRINT not in invoice.review_reasons


@pytest.mark.parametrize("name", sorted(SWIGGY_EMAIL_SPECS))
def test_nothing_about_the_customer_is_kept(name: str) -> None:
    outcome = parsed(build_swiggy_message(SWIGGY_EMAIL_SPECS[name]))
    assert outcome.snapshot_status is SnapshotStatus.STORED
    for marker in EMAIL_PII_MARKERS:
        assert marker not in outcome.model_dump_json()


def test_the_day_it_was_sent_is_the_one_in_india() -> None:
    """Just after midnight in India it is still the day before where the server stands."""
    email = replace(SWIGGY, ordered_at=SWIGGY.ordered_at.replace(month=1, day=1, hour=0, minute=5))
    invoice = parsed(build_swiggy_message(email, sent="Thu, 31 Dec 2025 18:40:00 +0000")).invoice
    assert invoice is not None
    assert invoice.ordered_at == email.ordered_at


def test_only_pdfs_are_taken_from_what_is_attached() -> None:
    raw = build_swiggy_message(SWIGGY, attachments=(PDF, b"GIF89a", PDF + b"2"))
    assert read_mail(raw).pdfs == (PDF, PDF + b"2")


def test_no_more_bills_are_taken_than_an_order_can_have() -> None:
    raw = build_swiggy_message(SWIGGY, attachments=[PDF] * (MAX_ATTACHMENTS + 1))
    with pytest.raises(MailFormatError):
        read_mail(raw)


def test_what_is_hidden_in_the_page_is_not_text() -> None:
    text = read_mail(build_swiggy_message(SWIGGY)).document.text
    assert "color: red" not in text
    assert text.splitlines()[0] == "Your Swiggy order was delivered on time"


@pytest.mark.parametrize("raw", [b"", b"Subject: Hello\n\nNo HTML here", b"\x00\xff" * 50])
def test_an_email_without_a_page_is_refused(raw: bytes) -> None:
    with pytest.raises(MailFormatError):
        read_mail(raw)


def test_an_email_without_a_date_is_read_without_one() -> None:
    invoice = parsed(build_swiggy_message(SWIGGY, sent="some day")).invoice
    assert invoice is not None
    assert invoice.ordered_at is None
