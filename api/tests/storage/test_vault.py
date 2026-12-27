"""Signing in to the vault project, and how a secret key is sent. No network."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from pydantic import SecretStr
from tests.fake_clock import FakeClock, frozen_now
from tests.vault_fake import EMAIL, PASSWORD, PUBLISHABLE_KEY, VAULT_URL, FakeVault, vault_settings

from app.config import secret_key_headers
from app.storage import StorageError
from app.storage.vault import VaultSession


def test_a_new_secret_key_is_sent_as_apikey_only() -> None:
    """It is no JWT: Supabase asks for it in `apikey` and not as a bearer token."""
    assert secret_key_headers(SecretStr("sb_secret_abc")) == {"apikey": "sb_secret_abc"}


def test_an_old_service_key_is_also_the_bearer() -> None:
    headers = secret_key_headers(SecretStr("eyJ.a.b"))
    assert headers == {"apikey": "eyJ.a.b", "Authorization": "Bearer eyJ.a.b"}


def test_one_sign_in_serves_many_requests(clock: FakeClock) -> None:
    vault = FakeVault()
    session = VaultSession(vault_settings(), vault.client(), clock)
    assert vault.sign_ins == 0  # a program that never uses the vault never signs in

    first = session.headers()

    assert first == {"apikey": PUBLISHABLE_KEY, "Authorization": "Bearer access-token-1"}
    assert session.headers() == first
    assert vault.sign_ins == 1


def test_an_expired_token_is_replaced(clock: FakeClock) -> None:
    frozen_now(clock)
    vault = FakeVault(token_seconds=3600)
    session = VaultSession(vault_settings(), vault.client(), clock)
    session.headers()

    clock.advance(timedelta(seconds=3539))
    session.headers()
    assert vault.sign_ins == 1

    clock.advance(timedelta(seconds=1))  # a minute left: it could end on the way
    assert session.headers()["Authorization"] == "Bearer access-token-2"


def test_a_refused_sign_in_names_nothing_secret(clock: FakeClock) -> None:
    vault = FakeVault(refuse_sign_in=True)
    session = VaultSession(vault_settings(), vault.client(), clock)
    with pytest.raises(StorageError) as caught:
        session.headers()
    assert str(caught.value) == "storage sign-in failed with HTTP 400"
    for secret in (EMAIL, PASSWORD, PUBLISHABLE_KEY, VAULT_URL):
        assert secret not in f"{caught.value!r} {session!r} {vault_settings().password!r}"


def test_an_unreachable_vault_names_nothing_secret(clock: FakeClock) -> None:
    settings = vault_settings().model_copy(update={"url": "http://127.0.0.1:1"})
    with httpx.Client(timeout=2) as http, pytest.raises(StorageError) as caught:
        VaultSession(settings, http, clock).headers()
    assert str(caught.value) == "storage sign-in failed: no response"
    assert caught.value.__cause__ is None
