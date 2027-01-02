"""`signed_mail`: an email is believed only for its sender's own signature."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import dns.exception
import dns.resolver
import pytest
from tests.mail_support import SIGNED_HEADERS, key_record, signed

from app.identity import mail_sender
from app.identity.mail_sender import SenderCheckUnavailable, lookup_txt, signed_mail

SHOP = "shop.example"
RAW = (
    b"From: Shop <orders@shop.example>\r\nTo: me@example.com\r\n"
    b"Subject: Your order\r\nDate: Sat, 02 Jan 2027 10:00:00 +0530\r\n"
    b"MIME-Version: 1.0\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>Paid 93</p>\r\n"
)


# A page of somebody else's, hidden in a header no signature covers. A carriage return alone ends a
# line for Python's email parser, but not for the signature check.
FORGED = b"Content-Transfer-Encoding: 8bit\r\r<p>Paid 9999</p>\r\n"


def check(raw: bytes) -> mail_sender.SignedMail | None:
    return signed_mail(raw, {SHOP}, key_record)


def test_an_email_its_sender_signed_is_taken() -> None:
    mail = check(signed(RAW, SHOP))
    assert mail is not None
    assert (mail.domain, mail.sender, mail.subject) == (SHOP, "orders@shop.example", "Your order")
    assert mail.type_is_signed
    assert mail.content.endswith(b"\r\n\r\n<p>Paid 93</p>\r\n")


def test_what_was_added_on_the_way_is_not_handed_on() -> None:
    """So the same email sent again is the same file, and the user's address is not in it."""
    first = check(b"Received: by a\r\nX-Forwarded-To: me@example.com\r\n" + signed(RAW, SHOP))
    again = check(b"Received: by b\r\n" + signed(RAW, SHOP))
    assert first is not None and again is not None
    assert first.content == again.content
    assert b"me@example.com" not in first.content


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(RAW, id="not signed"),
        pytest.param(signed(RAW, SHOP).replace(b"Paid 93", b"Paid 39"), id="page changed"),
        pytest.param(signed(RAW, SHOP).replace(b"Your order", b"My order"), id="subject changed"),
        pytest.param(signed(RAW, "other.example"), id="signed by another domain"),
        pytest.param(signed(RAW, SHOP, length=True) + b"<p>more</p>", id="text added at the end"),
        pytest.param(signed(RAW, SHOP, length=True), id="only a part of the body signed"),
        pytest.param(signed(RAW, SHOP, ("from", "date")), id="subject not signed"),
        pytest.param(b"Subject: First\r\n" + signed(RAW, SHOP), id="a second subject in front"),
        pytest.param(b"Content-Type: text/plain\r\n" + signed(RAW, SHOP), id="a second type"),
        pytest.param(
            signed(RAW.replace(b"orders@shop.example", b"orders@example.com"), SHOP),
            id="from another domain",
        ),
        pytest.param(
            signed(RAW.replace(b"orders@shop.example", b"orders@evilshop.example"), SHOP),
            id="from a domain that only ends the same",
        ),
        pytest.param(
            signed(RAW.replace(b"Shop <orders", b"a@example.com, <orders"), SHOP),
            id="from two senders",
        ),
        pytest.param(signed(RAW, SHOP).replace(b"rsa-sha256", b"rsa-sha1", 1), id="weak hash"),
        pytest.param(b"DKIM-Signature: nonsense\r\n" + RAW, id="no signature in the header"),
        pytest.param(FORGED + signed(RAW, SHOP), id="another page inside a header"),
        pytest.param(
            signed(RAW, SHOP).replace(b"Subject: Your order", b"Subject: Your order\r\r<p>x</p>"),
            id="another page inside a signed header",
        ),
        pytest.param(
            b"Content-Transfer-Encoding: 8bit\0\r\n" + signed(RAW, SHOP), id="a NUL in a header"
        ),
        pytest.param(
            b"Content-Transfer-Encoding: made-up\r\n" + signed(RAW, SHOP), id="unknown encoding"
        ),
        pytest.param(b"", id="empty"),
        pytest.param(b"\x00\xff\r\n" * 40, id="not an email"),
    ],
)
def test_any_other_email_is_refused(raw: bytes) -> None:
    assert check(raw) is None


def test_a_sender_below_the_signing_domain_is_taken() -> None:
    raw = RAW.replace(b"orders@shop.example", b"orders@mail.shop.example")
    assert check(signed(raw, SHOP)) is not None


@pytest.mark.parametrize("sent", [b"8bit", b" 8BIT ", b"\r\n\t8bit"])
def test_the_encoding_is_written_anew(sent: bytes) -> None:
    mail = check(b"Content-Transfer-Encoding:" + sent + b"\r\n" + signed(RAW, SHOP))
    assert mail is not None
    assert b"\r\nContent-Transfer-Encoding: 8bit\r\n\r\n<p>Paid 93</p>" in mail.content


def test_a_folded_header_is_taken() -> None:
    raw = RAW.replace(b"Subject: Your order", b"Subject: Your\r\n order")
    mail = check(signed(raw, SHOP))
    assert mail is not None
    assert mail.subject == "Your order"


def test_a_type_that_is_not_signed_is_told() -> None:
    mail = check(signed(RAW, SHOP, SIGNED_HEADERS[:-1]))
    assert mail is not None
    assert not mail.type_is_signed


def test_a_second_signature_counts_too() -> None:
    assert check(signed(signed(RAW, SHOP), "mailer.example")) is not None


def test_only_a_known_domain_is_asked_for_its_key() -> None:
    asked: list[str] = []

    def lookup(name: str) -> bytes | None:
        asked.append(name)
        return key_record(name)

    assert signed_mail(signed(RAW, "other.example"), {SHOP}, lookup) is None
    assert asked == []


def test_no_key_in_the_dns_is_a_refusal_and_no_answer_is_not() -> None:
    assert signed_mail(signed(RAW, SHOP), {SHOP}, lambda _: None) is None

    def silent(_name: str) -> bytes | None:
        raise SenderCheckUnavailable

    with pytest.raises(SenderCheckUnavailable):
        signed_mail(signed(RAW, SHOP), {SHOP}, silent)


def test_the_record_is_read_from_the_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    def resolve(name: str, kind: str, lifetime: float) -> Any:
        assert (name, kind) == ("k._domainkey.shop.example.", "TXT")
        return [SimpleNamespace(strings=(b"v=DKIM1; ", b"p=abc"))]

    monkeypatch.setattr(dns.resolver, "resolve", resolve)
    assert lookup_txt("k._domainkey.shop.example.") == b"v=DKIM1; p=abc"


@pytest.mark.parametrize(
    ("error", "unavailable"),
    [
        (dns.resolver.NXDOMAIN, False),
        (dns.resolver.NoAnswer, False),
        (dns.exception.SyntaxError, False),
        (dns.exception.Timeout, True),
        (dns.resolver.NoNameservers, True),
        (dns.resolver.NoResolverConfiguration, True),
    ],
)
def test_only_a_dns_that_does_not_answer_is_asked_again(
    monkeypatch: pytest.MonkeyPatch, error: type[Exception], unavailable: bool
) -> None:
    def resolve(*_args: object, **_kwargs: object) -> Any:
        # NoAnswer wants its query and response; only its class matters here.
        raise error.__new__(error)

    monkeypatch.setattr(dns.resolver, "resolve", resolve)
    if unavailable:
        with pytest.raises(SenderCheckUnavailable):
            lookup_txt("a.example.")
    else:
        assert lookup_txt("a.example.") is None
