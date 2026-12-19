"""`POST /v1/consent` and the `require_consent` dependency."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Annotated, Any

import psycopg
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from tests.api.support import CONSENT_PATH, assert_error, consent_body
from tests.db_harness import (
    MakeUser,
    Stack,
    TestUser,
    admin_rows,
    auth_headers,
    single_connection_pool,
    tombstone,
    wait_until_blocked_on_a_lock,
)
from tests.identity.support import hmac_hex

from app.api import consent as consent_flow
from app.api.consent import require_consent
from app.api.dependencies import enforce_rate_limit, get_conn
from app.config import Settings
from app.db.pool import Conn

GUARDED_PATH = "/probe/guarded"


def _consent(client: TestClient, user: TestUser, body: dict[str, Any]) -> Any:
    return client.post(CONSENT_PATH, json=body, headers=auth_headers(user))


def _audit_rows(stack: Stack, settings: Settings, user: TestUser) -> list[tuple[Any, ...]]:
    expected_hash = hmac_hex(settings.consent_hmac_keys[settings.active_hmac_kid], user.email)
    return admin_rows(
        stack,
        "select to_jsonb(a)::text, hmac_key_id, notice_version, age_confirmed, granted_at"
        " from public.consent_audit a where subject_hash = %s order by created_at",
        (expected_hash,),
    )


HOUR = timedelta(hours=1)
# A route guarded by consent only, and one per declaration order of consent and a rate limit
# (ad-hoc bucket): every order must hold one pooled connection at a time.
CONSENT_ONLY: Sequence[Callable[..., None]] = (require_consent,)
GUARD_ORDERS = {
    "rate limit first": lambda bucket: (enforce_rate_limit(bucket, 5, HOUR), require_consent),
    "consent first": lambda bucket: (require_consent, enforce_rate_limit(bucket, 5, HOUR)),
}


def _guarded_route(app: FastAPI, guards: Sequence[Callable[..., None]] = CONSENT_ONLY) -> None:
    """A test-only data route behind `guards`, in that order, that also uses the request's
    connection, like the real data routes will."""

    @app.get(GUARDED_PATH, dependencies=[Depends(guard) for guard in guards])
    def guarded(conn: Annotated[Conn, Depends(get_conn)]) -> dict[str, bool]:
        conn.execute("select 1")
        return {"ok": True}


# --- POST /v1/consent ----------------------------------------------------------------------


@pytest.mark.db
def test_consent_creates_profile_event_and_audit(
    stack: Stack, stack_settings: Settings, api_client: TestClient, make_user: MakeUser
) -> None:
    user = make_user()

    response = _consent(api_client, user, consent_body(stack_settings))

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"consent_version", "consented_at"}
    assert body["consent_version"] == stack_settings.consent_notice_version
    consented_at = datetime.fromisoformat(body["consented_at"])

    [(version, profile_consented_at, last_active_at)] = admin_rows(
        stack,
        "select consent_version, consented_at, last_active_at from public.profiles where id = %s",
        (user.id,),
    )
    assert (version, profile_consented_at, last_active_at) == (
        stack_settings.consent_notice_version,
        consented_at,
        consented_at,
    )

    assert admin_rows(
        stack,
        "select purpose::text, action::text, notice_version, notice_sha256, age_confirmed, at"
        " from public.consent_events where user_id = %s",
        (user.id,),
    ) == [
        (
            "parse_and_show_invoices",
            "granted",
            stack_settings.consent_notice_version,
            stack_settings.consent_notice_sha256,
            True,
            consented_at,
        )
    ]

    [(audit_json, kid, notice_version, age_confirmed, granted_at)] = _audit_rows(
        stack, stack_settings, user
    )
    assert (kid, notice_version, age_confirmed, granted_at) == (
        stack_settings.active_hmac_kid,
        stack_settings.consent_notice_version,
        True,
        consented_at,
    )
    # Pseudonymous: nothing in the audit row is the email, the user id or a plain hash of either.
    for identifier in (user.email, str(user.id)):
        assert identifier.casefold() not in audit_json.casefold()
        assert hashlib.sha256(identifier.encode()).hexdigest() not in audit_json


@pytest.mark.db
def test_consent_is_idempotent_per_version(
    stack: Stack, stack_settings: Settings, api_client: TestClient, make_user: MakeUser
) -> None:
    user = make_user()
    first = _consent(api_client, user, consent_body(stack_settings))

    second = _consent(api_client, user, consent_body(stack_settings))

    assert second.status_code == 200
    # Re-accepting the same notice keeps the time it was first accepted.
    assert second.json() == first.json()
    [(events,)] = admin_rows(
        stack, "select count(*) from public.consent_events where user_id = %s", (user.id,)
    )
    assert events == 2
    assert len(_audit_rows(stack, stack_settings, user)) == 2
    [(profiles, last_active_at)] = admin_rows(
        stack,
        "select count(*), max(last_active_at) from public.profiles where id = %s",
        (user.id,),
    )
    assert profiles == 1
    assert last_active_at > datetime.fromisoformat(first.json()["consented_at"])


@pytest.mark.db
def test_consent_to_a_new_version_moves_the_profile_on(
    api_app: FastAPI, stack_settings: Settings, api_client: TestClient, make_user: MakeUser
) -> None:
    user = make_user()
    first = _consent(api_client, user, consent_body(stack_settings)).json()
    new_settings = stack_settings.model_copy(update={"consent_notice_version": "test-2"})
    api_app.state.settings = new_settings

    second = _consent(api_client, user, consent_body(new_settings)).json()

    assert second["consent_version"] == "test-2"
    assert datetime.fromisoformat(second["consented_at"]) > datetime.fromisoformat(
        first["consented_at"]
    )


def _wrong_version(body: dict[str, Any]) -> None:
    body["notice_version"] = "older"


def _wrong_sha(body: dict[str, Any]) -> None:
    body["notice_sha256"] = hashlib.sha256(b"another notice").hexdigest()


def _malformed_sha(body: dict[str, Any]) -> None:
    body["notice_sha256"] = "not-a-sha"


@pytest.mark.db
@pytest.mark.parametrize(
    "spoil", [_wrong_version, _wrong_sha, _malformed_sha], ids=["version", "sha", "malformed sha"]
)
def test_wrong_notice_is_refused(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    make_user: MakeUser,
    spoil: Any,
) -> None:
    user = make_user()
    body = consent_body(stack_settings)
    spoil(body)

    response = _consent(api_client, user, body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert admin_rows(stack, "select 1 from public.profiles where id = %s", (user.id,)) == []
    assert (
        admin_rows(stack, "select 1 from public.consent_events where user_id = %s", (user.id,))
        == []
    )
    assert _audit_rows(stack, stack_settings, user) == []


@pytest.mark.db
@pytest.mark.parametrize(
    "age_confirmed", [False, None, 1, "true"], ids=["false", "null", "one", "string"]
)
def test_age_not_confirmed_is_refused(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    make_user: MakeUser,
    age_confirmed: object,
) -> None:
    user = make_user()
    body = {**consent_body(stack_settings), "age_confirmed": age_confirmed}

    response = _consent(api_client, user, body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert admin_rows(stack, "select 1 from public.profiles where id = %s", (user.id,)) == []


@pytest.mark.db
def test_unknown_field_is_refused(
    stack_settings: Settings, api_client: TestClient, make_user: MakeUser
) -> None:
    body = {**consent_body(stack_settings), "email": "someone@example.com"}
    response = _consent(api_client, make_user(), body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.db
def test_consent_needs_a_signed_in_caller(
    stack_settings: Settings, api_client: TestClient, make_user: MakeUser
) -> None:
    headers = {k: v for k, v in auth_headers(make_user()).items() if k != "Authorization"}
    response = api_client.post(CONSENT_PATH, json=consent_body(stack_settings), headers=headers)
    assert response.status_code == 401


@pytest.mark.db
def test_consent_rate_limited_after_10(
    stack_settings: Settings, api_client: TestClient, make_user: MakeUser
) -> None:
    user = make_user()

    statuses = [
        _consent(api_client, user, consent_body(stack_settings)).status_code for _ in range(11)
    ]

    assert statuses == [200] * 10 + [429]


@pytest.mark.db
def test_consent_failure_leaves_no_partial_rows(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    make_user: MakeUser,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The three writes are one transaction: when the last one (the audit insert) fails, the
    profile and the event are rolled back too. A subject hash that is not hex makes it fail:
    only consent_audit stores it, and its sha256_hex domain refuses the value."""
    user = make_user()
    monkeypatch.setattr(
        "app.api.consent.subject_hash", lambda settings, _email: (settings.active_hmac_kid, "x")
    )

    response = _consent(api_client, user, consent_body(stack_settings))

    assert response.status_code == 500
    assert admin_rows(stack, "select 1 from public.profiles where id = %s", (user.id,)) == []
    assert (
        admin_rows(stack, "select 1 from public.consent_events where user_id = %s", (user.id,))
        == []
    )


@pytest.mark.db
def test_consent_holds_one_pooled_connection_at_a_time(
    stack: Stack,
    stack_settings: Settings,
    api_app: FastAPI,
    api_client: TestClient,
    make_user: MakeUser,
) -> None:
    user = make_user()
    with single_connection_pool(stack, api_app):
        response = _consent(api_client, user, consent_body(stack_settings))
    assert response.status_code == 200


# --- require_consent -----------------------------------------------------------------------


@pytest.mark.db
def test_require_consent_blocks_until_current(
    stack_settings: Settings, api_app: FastAPI, api_client: TestClient, make_user: MakeUser
) -> None:
    _guarded_route(api_app)
    user = make_user()
    request_id = str(uuid.uuid4())

    before = api_client.get(GUARDED_PATH, headers=auth_headers(user, request_id))
    assert before.status_code == 403
    assert before.json() == {
        "error": {
            "code": "consent_required",
            "message": "Accept the current privacy notice to continue.",
            "request_id": request_id,
        }
    }

    assert _consent(api_client, user, consent_body(stack_settings)).status_code == 200
    assert api_client.get(GUARDED_PATH, headers=auth_headers(user)).status_code == 200

    api_app.state.settings = stack_settings.model_copy(update={"consent_notice_version": "test-2"})
    after_bump = api_client.get(GUARDED_PATH, headers=auth_headers(user))
    assert after_bump.status_code == 403
    assert after_bump.json()["error"]["code"] == "consent_required"


@pytest.mark.db
def test_require_consent_needs_a_signed_in_caller(
    api_app: FastAPI, api_client: TestClient, make_user: MakeUser
) -> None:
    _guarded_route(api_app)
    headers = {k: v for k, v in auth_headers(make_user()).items() if k != "Authorization"}
    assert api_client.get(GUARDED_PATH, headers=headers).status_code == 401


@pytest.mark.db
@pytest.mark.parametrize("order", GUARD_ORDERS)
def test_guarded_route_holds_one_pooled_connection_at_a_time(
    stack: Stack,
    stack_settings: Settings,
    api_app: FastAPI,
    api_client: TestClient,
    make_user: MakeUser,
    order: str,
) -> None:
    _guarded_route(api_app, GUARD_ORDERS[order](f"test-{uuid.uuid4().hex}"))
    user = make_user()
    assert _consent(api_client, user, consent_body(stack_settings)).status_code == 200

    with single_connection_pool(stack, api_app):
        responses = [api_client.get(GUARDED_PATH, headers=auth_headers(user)) for _ in range(6)]

    assert [response.status_code for response in responses] == [200] * 5 + [429]


def _consent_events(stack: Stack, user: TestUser) -> int:
    [(count,)] = admin_rows(
        stack, "select count(*) from public.consent_events where user_id = %s", (user.id,)
    )
    return int(count)


@pytest.mark.db
def test_consent_tombstoned_after_the_caller_check_is_401_and_writes_nothing(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    make_user: MakeUser,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`DELETE /v1/me` tombstones the profile after `current_caller` let the consent in: the
    consent's profile lock sees the tombstone, so no audit row escapes the deletion's marking
    (review M1), and the answer is the 401 a tombstoned caller gets."""
    user = make_user()
    assert _consent(api_client, user, consent_body(stack_settings)).status_code == 200
    hash_subject = consent_flow.subject_hash

    def tombstoned_first(settings: Settings, email: str) -> tuple[str, str]:
        tombstone(stack, user)
        return hash_subject(settings, email)

    monkeypatch.setattr("app.api.consent.subject_hash", tombstoned_first)

    response = _consent(api_client, user, consent_body(stack_settings))

    assert_error(response, 401, "unauthorized")
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert len(_audit_rows(stack, stack_settings, user)) == 1
    assert _consent_events(stack, user) == 1


@pytest.mark.db
def test_consent_waiting_on_a_tombstone_insert_is_401_and_writes_nothing(
    stack: Stack, stack_settings: Settings, api_client: TestClient, make_user: MakeUser
) -> None:
    """A user with no profile consents while step 1 of the deletion inserts the tombstoned
    profile: the consent's upsert waits on that insert, then refuses the tombstone it finds."""
    user = make_user()
    with (
        psycopg.connect(stack.postgres_url) as deletion,
        ThreadPoolExecutor(max_workers=1) as executor,
    ):
        deletion.execute(
            "insert into public.profiles (id, tombstoned_at) values (%s, now())", (user.id,)
        )
        in_flight = executor.submit(_consent, api_client, user, consent_body(stack_settings))
        wait_until_blocked_on_a_lock(stack, "%insert into public.profiles as p%")
        deletion.commit()
        response = in_flight.result()

    assert_error(response, 401, "unauthorized")
    assert _audit_rows(stack, stack_settings, user) == []
    assert _consent_events(stack, user) == 0
