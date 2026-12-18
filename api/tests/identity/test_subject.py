"""The subject hash: an HMAC of the normalised email under the active key."""

import base64
import unicodedata

import pytest
from pydantic import SecretStr
from tests.identity.support import hmac_hex

from app.config import KEY_BYTES, Settings
from app.identity import subject_hash, subject_hashes


@pytest.fixture
def hmac_settings() -> Settings:
    key = SecretStr(base64.b64encode(bytes(range(KEY_BYTES))).decode())
    return Settings.placeholder().model_copy(
        update={"consent_hmac_keys": {"old": key, "new": key}, "active_hmac_kid": "new"}
    )


def test_subject_hash_is_hmac_of_the_normalised_email(hmac_settings: Settings) -> None:
    key = hmac_settings.consent_hmac_keys["new"]
    assert subject_hash(hmac_settings, "A@Example.com") == ("new", hmac_hex(key, "a@example.com"))


@pytest.mark.parametrize(
    "variant",
    [" A@EXAMPLE.COM ", "a@example.com", "\ta@Example.Com\n"],
    ids=["spaces and capitals", "already normal", "tabs and mixed case"],
)
def test_subject_hash_ignores_case_and_surrounding_space(
    hmac_settings: Settings, variant: str
) -> None:
    assert subject_hash(hmac_settings, variant) == subject_hash(hmac_settings, "a@example.com")


def test_subject_hash_uses_nfc(hmac_settings: Settings) -> None:
    decomposed = unicodedata.normalize("NFD", "josé@example.com")
    assert decomposed != "josé@example.com"
    assert subject_hash(hmac_settings, decomposed) == subject_hash(
        hmac_settings, "josé@example.com"
    )


def test_subject_hash_depends_on_the_key(hmac_settings: Settings) -> None:
    other_key = SecretStr(base64.b64encode(bytes(KEY_BYTES)).decode())
    rekeyed = hmac_settings.model_copy(update={"consent_hmac_keys": {"new": other_key}})
    assert subject_hash(rekeyed, "a@example.com") != subject_hash(hmac_settings, "a@example.com")


def test_subject_hashes_cover_every_key(hmac_settings: Settings) -> None:
    """Rows hashed under an older key of the ring are still found (spec 7.11)."""
    old_key = SecretStr(base64.b64encode(bytes(KEY_BYTES)).decode())
    new_key = hmac_settings.consent_hmac_keys["new"]
    ring = hmac_settings.model_copy(update={"consent_hmac_keys": {"old": old_key, "new": new_key}})

    hashes = subject_hashes(ring, " A@Example.com ")

    assert hashes == {hmac_hex(old_key, "a@example.com"), hmac_hex(new_key, "a@example.com")}
    assert subject_hash(ring, "a@example.com")[1] in hashes
