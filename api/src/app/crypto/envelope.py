"""AES-256-GCM sealing of a blob under a 32-byte key, bound to its additional data (AAD).

Format of a sealed blob: ``b"FSA1" + nonce (12 bytes) + ciphertext + GCM tag (16 bytes)``. The
4-byte header names the format version, so a later format can be told apart. The nonce is random
per seal; with one DEK per user, far fewer than the 2**32 seals that limit allows are made.

Nothing here ever puts a key, plaintext, ciphertext or AAD into an exception message.
"""

from __future__ import annotations

import os
import uuid
from enum import StrEnum

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.api.settings import KEY_BYTES

__all__ = [
    "HEADER",
    "SEAL_OVERHEAD_BYTES",
    "DecryptError",
    "InvoiceBlob",
    "invoice_aad",
    "open_sealed",
    "seal",
]

HEADER = b"FSA1"
NONCE_BYTES = 12
TAG_BYTES = 16
# How many bytes sealing adds to a plaintext (32): the invoices bucket's size limit allows for it.
SEAL_OVERHEAD_BYTES = len(HEADER) + NONCE_BYTES + TAG_BYTES


class DecryptError(Exception):
    """A sealed blob could not be opened: unknown header, truncated, wrong key or wrong AAD.

    The message is fixed and never carries the blob, the AAD or the key."""

    def __init__(self) -> None:
        super().__init__("sealed data could not be decrypted")


def _cipher(key: bytes) -> AESGCM:
    """AES-256-GCM under ``key``; any other key length is a programming error."""
    if len(key) != KEY_BYTES:
        raise ValueError(f"an encryption key must be {KEY_BYTES} bytes")
    return AESGCM(key)


def seal(key: bytes, plaintext: bytes, aad: bytes) -> bytes:
    """Encrypts ``plaintext`` under ``key``; the result opens only with the same ``aad``."""
    cipher = _cipher(key)
    nonce = os.urandom(NONCE_BYTES)
    return HEADER + nonce + cipher.encrypt(nonce, plaintext, aad)


def open_sealed(key: bytes, blob: bytes, aad: bytes) -> bytes:
    """The plaintext of a blob made by ``seal(key, ..., aad)``. Raises ``DecryptError``
    otherwise (bad header, truncated, tampered with, another key or another AAD)."""
    cipher = _cipher(key)
    body = blob[len(HEADER) :]
    if not blob.startswith(HEADER) or len(body) < NONCE_BYTES + TAG_BYTES:
        raise DecryptError
    try:
        return cipher.decrypt(body[:NONCE_BYTES], body[NONCE_BYTES:], aad)
    except InvalidTag:
        raise DecryptError from None


class InvoiceBlob(StrEnum):
    """What a sealed invoice blob holds; its value is the AAD's domain prefix."""

    PDF = "pdf"
    SNAPSHOT = "snapshot"


def invoice_aad(
    kind: InvoiceBlob, invoice_id: uuid.UUID, user_id: uuid.UUID, dek_id: uuid.UUID
) -> bytes:
    """The AAD of an invoice's PDF or snapshot: ``kind|invoice_id|user_id|dek_id``.

    A blob copied to another invoice or user, opened with another DEK, or opened as the other
    kind (a snapshot ciphertext placed at the PDF's Storage path) fails its tag. Both kinds are
    sealed under the same DEK, so the prefix is what keeps them apart. The key id is the DEK's
    own id (``user_keys.dek_id``), not the master key id: re-wrapping the DEK under a new master
    key then changes no AAD (backlog T8R key id)."""
    return f"{kind.value}|{invoice_id}|{user_id}|{dek_id}".encode()
