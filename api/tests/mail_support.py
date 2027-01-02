"""Emails signed the way their senders sign them (DKIM), with a key made for the test run."""

from __future__ import annotations

import base64
from functools import cache

import dkim
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

SELECTOR = "test"
# What the real order emails sign.
SIGNED_HEADERS = ("date", "from", "to", "subject", "mime-version", "content-type")


@cache
def _key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def key_record(name: str) -> bytes | None:
    """What the DNS of every domain says: the test key under `SELECTOR`, nothing else."""
    if not name.startswith(f"{SELECTOR}._domainkey."):
        return None
    public = _key().public_key()
    der = public.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return b"v=DKIM1; k=rsa; p=" + base64.b64encode(der)


def signed(
    raw: bytes, domain: str, headers: tuple[str, ...] = SIGNED_HEADERS, *, length: bool = False
) -> bytes:
    """`raw` with a signature of `domain` in front; `length` signs only the body it has now."""
    pem = _key().private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    )
    message = dkim.DKIM(raw)
    names = [name.encode() for name in headers]
    signature = message.sign(
        SELECTOR.encode(), domain.encode(), pem, include_headers=names, length=length
    )
    return signature + raw
