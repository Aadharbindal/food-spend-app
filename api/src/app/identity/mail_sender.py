"""Who really sent an email: its DKIM signature (RFC 6376), checked against the sender's DNS.

An order email reaches us through the user's mail provider and a receiving service, and anybody can
write any "From". A signature of the sender's own domain survives being forwarded by a filter and
breaks when a byte of the page or of a signed header changes, so it is the only thing believed here.

Stricter than the RFC where that closes a hole: the signature must cover the whole body (no ``l=``),
be RSA with SHA-256, and belong to the domain in "From"; every header read later must occur once,
because a second one in front of the signed one would be read instead of it. None of them may hold
a line break of its own: the signature check reads a lone carriage return as a part of the header,
Python's email parser as the end of it, and so as the start of a page nobody signed.

What is handed on holds only those headers and the body. The headers of the email's way here
name the user's address, and differ each time the same email is sent again.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from email.headerregistry import AddressHeader
from typing import Any, Final, cast

import dkim  # pyright: ignore[reportMissingTypeStubs]
import dns.exception
import dns.resolver
from dkim.util import (  # pyright: ignore[reportMissingTypeStubs]
    InvalidTagValueList,
    parse_tag_value,  # pyright: ignore[reportUnknownVariableType]
)

__all__ = ["SenderCheckUnavailable", "SignedMail", "TxtLookup", "lookup_txt", "signed_mail"]

# A TXT record by name; None when there is none. Raises ``SenderCheckUnavailable``.
type TxtLookup = Callable[[str], bytes | None]

DNS_TIMEOUT_SECONDS: Final = 5.0
# The signatures looked at: an email has one or two, and each may cost a DNS lookup.
MAX_SIGNATURES: Final = 5
_MUST_BE_SIGNED: Final = frozenset({b"from", b"subject", b"date"})
_ENCODING: Final = b"content-transfer-encoding"
_READ_LATER: Final = (*sorted(_MUST_BE_SIGNED), b"content-type", _ENCODING)
_ENCODINGS: Final = frozenset({b"7bit", b"8bit", b"binary", b"quoted-printable", b"base64"})
_FOLD: Final = re.compile(rb"\r\n(?=[ \t])")
_CONTROL: Final = re.compile(rb"[\x00-\x08\x0a-\x1f\x7f]")

# The library logs what it reads, and that is somebody's email.
_SILENT: Final = logging.getLogger("app.dkim")
_SILENT.disabled = True


class SenderCheckUnavailable(Exception):
    """The sender's DNS gave no answer, so nothing is known about the email: ask again later."""

    def __init__(self) -> None:
        super().__init__("the sender's dns did not answer")


@dataclass(frozen=True)
class SignedMail:
    """An email its sender's domain signed. Kept out of repr: what it says is personal data."""

    domain: str
    sender: str = field(repr=False)
    subject: str = field(repr=False)
    # Whether the signature covers how the body is to be read (Content-Type).
    type_is_signed: bool
    content: bytes = field(repr=False)


def lookup_txt(name: str) -> bytes | None:
    """The TXT record ``name``, asked from this machine's DNS."""
    try:
        answer = dns.resolver.resolve(name, "TXT", lifetime=DNS_TIMEOUT_SECONDS)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return None
    except (
        dns.exception.Timeout,
        dns.resolver.NoNameservers,
        dns.resolver.NoResolverConfiguration,
    ):
        raise SenderCheckUnavailable from None
    except dns.exception.DNSException:  # a name that cannot be one
        return None
    return b"".join(list(answer)[0].strings)


def signed_mail(raw: bytes, domains: Collection[str], lookup: TxtLookup) -> SignedMail | None:
    """``raw`` if one of ``domains`` signed it and is the domain it says it is from; None for every
    other email alike. Only a signature that claims one of ``domains`` costs a DNS lookup."""
    try:
        message = cast(Any, dkim.DKIM(raw, logger=_SILENT))
        headers = cast(list[tuple[bytes, bytes]], message.headers)
        signatures = [value for name, value in headers if name.lower() == b"dkim-signature"]
        for index, signature in enumerate(signatures[:MAX_SIGNATURES]):
            tags = cast(dict[bytes, bytes], parse_tag_value(signature))
            domain = tags.get(b"d", b"").decode("ascii").lower()
            if domain not in domains or not _is_strict(tags):
                continue
            if message.verify(idx=index, dnsfunc=_as_dnsfunc(lookup)):
                return _accepted(domain, _signed_names(tags), headers, message.body)
    except (
        dkim.DKIMException,
        InvalidTagValueList,
        ValueError,
    ):  # not an email, or not a signature
        return None
    return None


def _as_dnsfunc(lookup: TxtLookup) -> Callable[..., bytes | None]:
    """``lookup`` as the library calls it: a name in bytes and a timeout, which is ours."""

    def dnsfunc(name: bytes, timeout: float = 0) -> bytes | None:
        del timeout
        return lookup(name.decode("ascii"))

    return dnsfunc


def _signed_names(tags: dict[bytes, bytes]) -> frozenset[bytes]:
    return frozenset(name.strip().lower() for name in tags.get(b"h", b"").split(b":"))


def _is_strict(tags: dict[bytes, bytes]) -> bool:
    covers_all = b"l" not in tags and _signed_names(tags) >= _MUST_BE_SIGNED
    return covers_all and tags.get(b"a") == b"rsa-sha256"


def _accepted(
    domain: str, signed: frozenset[bytes], headers: list[tuple[bytes, bytes]], body: bytes
) -> SignedMail | None:
    """The signed email without the headers of its way here; None if a header read later occurs
    twice or is not one line, or the email is from another domain than the one that signed it."""
    kept: list[bytes] = []
    for wanted in _READ_LATER:
        found = [(name, value) for name, value in headers if name.lower() == wanted]
        if len(found) > 1 or (not found and wanted in _MUST_BE_SIGNED):
            return None
        for name, value in found:
            line = _header_line(name, value)
            if line is None:
                return None
            kept.append(line)
    content = b"".join(kept) + b"\r\n" + body
    message = message_from_bytes(content, policy=policy.default)
    sender = message["From"]
    if not isinstance(sender, AddressHeader) or len(sender.addresses) != 1:
        return None
    address = sender.addresses[0].addr_spec.lower()
    if not f".{address.rpartition('@')[2]}".endswith(f".{domain}"):
        return None
    return SignedMail(domain, address, str(message["Subject"]), b"content-type" in signed, content)


def _header_line(name: bytes, value: bytes) -> bytes | None:
    """The header as it is handed on; None if it is more than one header. The encoding is hardly
    ever signed, so it is one of the known words, written anew, and nothing else."""
    unfolded = _FOLD.sub(b"", value).removesuffix(b"\r\n")
    if _CONTROL.search(unfolded):
        return None
    if name.lower() != _ENCODING:
        return name + b":" + value
    encoding = unfolded.strip().lower()
    return b"Content-Transfer-Encoding: " + encoding + b"\r\n" if encoding in _ENCODINGS else None
