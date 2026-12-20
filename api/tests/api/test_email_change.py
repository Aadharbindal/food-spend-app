"""An email change: the consent gate asks for consent again, and the account's hash history
keeps every address it consented under, so the export and the deletion still find the consent
rows written under an old address (M2c-2 spec 5.5).

Supabase Auth lets a signed-in client change its email. The tests change it through the Auth
admin API and sign in again, so the fresh token carries the new address.
"""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from tests.api.account_support import audit_marks_of, delete_me
from tests.api.support import assert_error, consent
from tests.db_harness import (
    AuthAdmin,
    MakeUser,
    Stack,
    TestUser,
    admin_rows,
    auth_headers,
    give_consent,
)

from app.config import Settings
from app.identity import subject_hash

pytestmark = pytest.mark.db

# A real route behind `require_consent`.
GUARDED_PATH = "/v1/me/export"


def _guarded(client: TestClient, user: TestUser) -> httpx.Response:
    return client.get(GUARDED_PATH, headers=auth_headers(user))


def _history(stack: Stack, user_id: uuid.UUID) -> list[tuple[Any, ...]]:
    """The account's hash history: (subject hash, key id) pairs, oldest first."""
    return admin_rows(
        stack,
        "select subject_hash, hmac_key_id from public.account_subject_hashes"
        " where user_id = %s order by first_seen_at, subject_hash",
        (user_id,),
    )


def _hash_of(settings: Settings, email: str) -> tuple[str, str]:
    """(subject hash, key id) of `email` under the active key, as the history holds it."""
    kid, subject = subject_hash(settings, email)
    return subject, kid


def _moved(auth_admin: AuthAdmin, user: TestUser) -> TestUser:
    """Changes the user's email in Auth and answers the user signed in again under it."""
    auth_admin.change_email(user.id)
    return auth_admin.sign_in(user.id)


def test_consent_records_the_subject_hash(
    stack: Stack, stack_settings: Settings, api_client: TestClient, make_user: MakeUser
) -> None:
    """Every consent records the active-key hash of the token's email, once per hash."""
    user = make_user()

    consent(api_client, stack_settings, user)
    consent(api_client, stack_settings, user)

    assert _history(stack, user.id) == [_hash_of(stack_settings, user.email)]


def test_after_an_email_change_the_gate_asks_for_consent_again(
    stack_settings: Settings, api_client: TestClient, make_user: MakeUser, auth_admin: AuthAdmin
) -> None:
    """The profile still holds the current notice, but the token's new address was never
    consented under: 403 ``consent_required``. A token still carrying the old address passes."""
    user = make_user()
    consent(api_client, stack_settings, user)
    moved = _moved(auth_admin, user)

    assert_error(_guarded(api_client, moved), 403, "consent_required")
    assert _guarded(api_client, user).status_code == 200


def test_reconsent_after_an_email_change_restores_access(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    make_user: MakeUser,
    auth_admin: AuthAdmin,
) -> None:
    user = make_user()
    consent(api_client, stack_settings, user)
    moved = _moved(auth_admin, user)

    consent(api_client, stack_settings, moved)

    assert _guarded(api_client, moved).status_code == 200
    assert sorted(_history(stack, user.id)) == sorted(
        [_hash_of(stack_settings, user.email), _hash_of(stack_settings, moved.email)]
    )


def test_export_finds_consent_rows_under_the_old_address(
    stack_settings: Settings, api_client: TestClient, make_user: MakeUser, auth_admin: AuthAdmin
) -> None:
    """Both consents are this account's: the one under the old address too. The history itself
    is exported as well."""
    user = make_user()
    consent(api_client, stack_settings, user)
    moved = _moved(auth_admin, user)
    consent(api_client, stack_settings, moved)

    response = _guarded(api_client, moved)

    assert response.status_code == 200
    body = response.json()
    assert body["account"]["email"] == moved.email
    assert len(body["consent_audit"]) == 2
    exported = {
        (row["subject_hash"], row["hmac_key_id"])
        for row in body["tables"]["account_subject_hashes"]
    }
    assert exported == {_hash_of(stack_settings, user.email), _hash_of(stack_settings, moved.email)}


def test_delete_marks_consent_rows_under_the_old_address(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    make_user: MakeUser,
    auth_admin: AuthAdmin,
) -> None:
    user = make_user()
    consent(api_client, stack_settings, user)
    moved = _moved(auth_admin, user)
    consent(api_client, stack_settings, moved)

    assert delete_me(api_client, moved).status_code == 204

    assert audit_marks_of(stack, stack_settings, user.email) == [True]
    assert audit_marks_of(stack, stack_settings, moved.email) == [True]
    assert _history(stack, user.id) == []  # the cascade took the history with the profile


def test_an_account_with_no_history_is_accepted_once_and_recorded(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    make_user: MakeUser,
    auth_admin: AuthAdmin,
) -> None:
    """A profile from before the history existed: the gate accepts its token's address once and
    records it, and from then on the normal rule applies (spec 5.5)."""
    user = make_user()
    give_consent(stack, stack_settings, user, with_history=False)

    assert _guarded(api_client, user).status_code == 200
    assert _history(stack, user.id) == [_hash_of(stack_settings, user.email)]

    assert _guarded(api_client, user).status_code == 200
    assert_error(_guarded(api_client, _moved(auth_admin, user)), 403, "consent_required")
    assert _history(stack, user.id) == [_hash_of(stack_settings, user.email)]
