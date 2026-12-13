"""`seal` / `open_sealed` and the invoice AAD: pure crypto, no database."""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable

import pytest

from app.crypto.envelope import (
    SEAL_OVERHEAD_BYTES,
    DecryptError,
    InvoiceBlob,
    invoice_aad,
    open_sealed,
    seal,
)

DEK = os.urandom(32)
INVOICE_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
USER_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
DEK_ID = uuid.UUID("33333333-3333-4333-8333-333333333333")
OTHER_ID = uuid.UUID("44444444-4444-4444-8444-444444444444")
AAD = invoice_aad(InvoiceBlob.PDF, INVOICE_ID, USER_ID, DEK_ID)
PLAINTEXT = b"%PDF-1.7 invoice bytes"


def test_invoice_aad_names_kind_invoice_user_and_dek_id() -> None:
    assert f"pdf|{INVOICE_ID}|{USER_ID}|{DEK_ID}".encode() == AAD
    snapshot_aad = invoice_aad(InvoiceBlob.SNAPSHOT, INVOICE_ID, USER_ID, DEK_ID)
    assert f"snapshot|{INVOICE_ID}|{USER_ID}|{DEK_ID}".encode() == snapshot_aad


def test_a_snapshot_does_not_open_as_the_pdf_of_its_invoice() -> None:
    """The PDF and the snapshot of one invoice share the user's DEK and ids; only the domain
    prefix tells them apart. A snapshot ciphertext placed at the PDF's Storage path fails its
    tag, and so does the reverse."""
    snapshot_aad = invoice_aad(InvoiceBlob.SNAPSHOT, INVOICE_ID, USER_ID, DEK_ID)
    snapshot = seal(DEK, b'{"schema_version": 1}', snapshot_aad)
    pdf = seal(DEK, PLAINTEXT, AAD)
    with pytest.raises(DecryptError):
        open_sealed(DEK, snapshot, AAD)
    with pytest.raises(DecryptError):
        open_sealed(DEK, pdf, snapshot_aad)


def test_round_trip() -> None:
    blob = seal(DEK, PLAINTEXT, AAD)
    assert open_sealed(DEK, blob, AAD) == PLAINTEXT


def test_round_trip_of_empty_plaintext() -> None:
    assert open_sealed(DEK, seal(DEK, b"", AAD), AAD) == b""


def test_format_is_header_nonce_then_ciphertext_and_tag() -> None:
    blob = seal(DEK, PLAINTEXT, AAD)
    assert blob.startswith(b"FSA1")
    # 4-byte header + 12-byte nonce + ciphertext (same length as the plaintext) + 16-byte tag.
    assert len(blob) == 4 + 12 + len(PLAINTEXT) + 16
    assert PLAINTEXT not in blob


def test_seal_overhead_is_header_nonce_and_tag() -> None:
    # The invoices bucket's size limit is the 5 MiB PDF cap plus this overhead (32 bytes).
    assert SEAL_OVERHEAD_BYTES == 4 + 12 + 16
    assert len(seal(DEK, PLAINTEXT, AAD)) == len(PLAINTEXT) + SEAL_OVERHEAD_BYTES


@pytest.mark.parametrize(
    "wrong_aad",
    [
        invoice_aad(InvoiceBlob.PDF, OTHER_ID, USER_ID, DEK_ID),  # another invoice
        invoice_aad(InvoiceBlob.PDF, INVOICE_ID, OTHER_ID, DEK_ID),  # another user
        invoice_aad(InvoiceBlob.PDF, INVOICE_ID, USER_ID, OTHER_ID),  # another DEK
        b"",
    ],
    ids=["invoice", "user", "dek", "empty"],
)
def test_wrong_aad_fails(wrong_aad: bytes) -> None:
    blob = seal(DEK, PLAINTEXT, AAD)
    with pytest.raises(DecryptError):
        open_sealed(DEK, blob, wrong_aad)


def test_wrong_key_fails() -> None:
    blob = seal(DEK, PLAINTEXT, AAD)
    with pytest.raises(DecryptError):
        open_sealed(os.urandom(32), blob, AAD)


def test_nonce_is_random() -> None:
    first, second = seal(DEK, PLAINTEXT, AAD), seal(DEK, PLAINTEXT, AAD)
    assert first != second
    assert first[4:16] != second[4:16]
    assert open_sealed(DEK, first, AAD) == open_sealed(DEK, second, AAD) == PLAINTEXT


def _flip_last_byte(blob: bytes) -> bytes:
    return blob[:-1] + bytes([blob[-1] ^ 1])


@pytest.mark.parametrize(
    "damage",
    [
        lambda blob: b"",
        lambda blob: blob[:3],  # shorter than the header
        lambda blob: blob[:16],  # header and nonce, no tag
        lambda blob: blob[:-1],  # tag cut short
        lambda blob: b"FSA2" + blob[4:],  # unknown version
        lambda blob: b"XXXX" + blob[4:],  # not ours at all
        _flip_last_byte,  # tag tampered with
    ],
    ids=["empty", "short-header", "no-tag", "truncated", "version", "magic", "tampered"],
)
def test_truncated_or_bad_header_fails(damage: Callable[[bytes], bytes]) -> None:
    blob = seal(DEK, PLAINTEXT, AAD)
    with pytest.raises(DecryptError):
        open_sealed(DEK, damage(blob), AAD)


def test_decrypt_error_reveals_nothing() -> None:
    blob = seal(DEK, PLAINTEXT, AAD)
    with pytest.raises(DecryptError) as caught:
        open_sealed(DEK, blob, invoice_aad(InvoiceBlob.PDF, OTHER_ID, USER_ID, DEK_ID))
    text = f"{caught.value!s} {caught.value!r}"
    for secret in (DEK, blob, AAD, PLAINTEXT):
        assert secret.hex() not in text
        assert repr(secret) not in text
    assert str(INVOICE_ID) not in text
    # The library's own exception is not chained in, so a traceback shows nothing of it.
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__


@pytest.mark.parametrize("length", [0, 16, 24, 31, 33])
def test_key_must_be_32_bytes(length: int) -> None:
    with pytest.raises(ValueError, match="32 bytes") as caught:
        seal(b"k" * length, PLAINTEXT, AAD)
    assert "kkkk" not in str(caught.value)
    with pytest.raises(ValueError, match="32 bytes"):
        open_sealed(b"k" * length, seal(DEK, PLAINTEXT, AAD), AAD)
