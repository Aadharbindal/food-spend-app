"""`DELETE /v1/me`: the account deletion in five retry-safe steps (M2c-1 spec 7.3, 7.11).

Every test runs against the real local stack: Postgres, Auth and Storage. The only fakes are the
clock and the deletion's fault hook (`app.api.routers.me.inject_fault`). Invoices are real
uploads whose parse is stubbed to name a merchant of the test's own (`printed_merchant`), so the
shared merchant rows they create are deleted after the test even though the user is gone.
"""

from __future__ import annotations

import io
import re
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.api.account_support import (
    ACCOUNT_DELETED,
    FAULT_MARKER,
    ME_PATH,
    NO_FAULT,
    assert_gone,
    audit_marks,
    audit_marks_of,
    auth_email,
    delete_me,
    deleted_events,
    ledger_time,
    populated_user,
)
from tests.api.support import assert_error, consent
from tests.db_harness import (
    LOCK_WAIT_SECONDS,
    AuthAdmin,
    MakeUser,
    Stack,
    TestUser,
    admin_rows,
    auth_headers,
    insert_audit_row,
    single_connection_pool,
    tombstone,
    wait_until_blocked_on_a_lock,
)
from tests.fake_clock import FakeClock, frozen_now
from tests.order_support import count_for_user
from tests.upload_support import Uploader, stall_upload_at, stored_blobs, upload

from app.api.routers import me
from app.api.upload import UPLOAD_FAULT_POINTS
from app.config import Settings
from app.db.deletion import ACCOUNT_DELETED_EVENT, DELETION_STEPS
from app.db.ingest import FAULT_POINTS as INGEST_FAULT_POINTS
from app.identity import AuthAdminError, subject_hash
from app.storage import DeletionLedger, StorageError

pytestmark = pytest.mark.db

DELETE_LIMIT = 3
# The query a deletion waits in while an upload's ingest holds the profile lock.
PROFILE_LOCK_QUERY = "%from public.profiles%for no key update%"


def tombstoned(stack: Stack, user: TestUser) -> bool:
    rows = admin_rows(
        stack, "select tombstoned_at is not null from public.profiles where id = %s", (user.id,)
    )
    return bool(rows and rows[0][0])


def auth_email_down(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    """Reading the email from Auth fails (503) from now on; returns the users it was asked
    for, call by call."""
    calls: list[uuid.UUID] = []

    def auth_down(user_id: uuid.UUID) -> str | None:
        calls.append(user_id)
        raise AuthAdminError("get user", 503)

    monkeypatch.setattr(app.state.auth_admin, "user_email", auth_down)
    return calls


def account_with_data(
    stack: Stack, settings: Settings, client: TestClient, uploader: Uploader
) -> TestUser:
    """A consented user (with one consent audit row) holding rows in every registry table: an
    upload, a feedback report that pins its PDF, a correction of its order and more."""
    user = populated_user(client, stack, uploader)
    assert stored_blobs(stack, user) != []
    assert audit_marks(stack, settings, user) == [False]
    return user


# --- the golden path -----------------------------------------------------------------------


@pytest.mark.usefixtures("parsed_upload")
def test_delete_me_removes_everything(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    log_output: io.StringIO,
) -> None:
    user = account_with_data(stack, stack_settings, api_client, uploader)

    response = delete_me(api_client, user)

    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"
    assert_gone(stack, stack_settings, user)
    assert audit_marks(stack, stack_settings, user) == [True]
    assert deleted_events(stack, stack_settings, user) == 1
    [(request_id,)] = admin_rows(
        stack,
        "select request_id from public.security_events where event = %s and subject_hash = %s",
        (ACCOUNT_DELETED, subject_hash(stack_settings, user.email)[1]),
    )
    assert request_id == response.headers["X-Request-ID"]
    assert user.email not in log_output.getvalue()


def test_the_event_name_and_steps_are_pinned() -> None:
    assert ACCOUNT_DELETED_EVENT == ACCOUNT_DELETED
    assert DELETION_STEPS == ("tombstone", "audit", "shred", "storage", "auth_user")


def test_the_steps_run_in_order(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    make_user: MakeUser,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = make_user()
    reached: list[str] = []
    monkeypatch.setattr(me, "inject_fault", reached.append)

    assert delete_me(api_client, user).status_code == 204

    assert tuple(reached) == DELETION_STEPS


# --- the deletion ledger -------------------------------------------------------------------


def test_delete_me_writes_a_ledger_entry(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    make_user: MakeUser,
    ledger: DeletionLedger,
    clock: FakeClock,
) -> None:
    """The record of the deletion that a database restore cannot rewind: named for the user id,
    holding the tombstone time."""
    user = make_user()
    now = frozen_now(clock)

    assert delete_me(api_client, user).status_code == 204

    assert_gone(stack, stack_settings, user)
    assert ledger_time(ledger, user.id) == now


def test_a_ledger_put_failure_answers_500_and_the_retry_writes_it(
    stack: Stack,
    stack_settings: Settings,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    ledger: DeletionLedger,
    clock: FakeClock,
    log_output: io.StringIO,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The put is part of the tombstone step: when it fails, nothing after the tombstone runs
    and the call answers 500. The retry finds the tombstone set and writes the entry with the
    stored tombstone time, never its own."""
    user = uploader()
    tombstoned_at = frozen_now(clock)

    def ledger_down(_user_id: uuid.UUID, _deleted_at: object) -> None:
        raise StorageError("put", 503, "SlowDown")

    with monkeypatch.context() as patch:
        patch.setattr(api_app.state.deletion_ledger, "record", ledger_down)
        assert_error(delete_me(api_client, user), 500, "internal_error")

    assert tombstoned(stack, user)
    assert ledger_time(ledger, user.id) is None
    assert auth_email(stack_settings, user) == user.email  # no later step ran
    assert "StorageError" in log_output.getvalue()

    clock.advance(timedelta(minutes=1))
    assert delete_me(api_client, user).status_code == 204

    assert_gone(stack, stack_settings, user)
    assert ledger_time(ledger, user.id) == tombstoned_at
    assert deleted_events(stack, stack_settings, user) == 1


# --- an old app ----------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["0.0.1", None])
def test_an_app_of_any_version_deletes_the_account(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
    version: str | None,
) -> None:
    """Every other route answers 426 to it. The recent sign-in is asked for all the same."""
    user = uploader()
    headers = auth_headers(user)
    del headers["X-App-Version"]
    if version is not None:
        headers["X-App-Version"] = version

    assert_error(api_client.get(f"{ME_PATH}/export", headers=headers), 426, "app_update_required")
    clock.advance(timedelta(minutes=6))
    assert_error(api_client.delete(ME_PATH, headers=headers), 403, "reauth_required")
    clock.advance(timedelta(minutes=-6))
    assert api_client.delete(ME_PATH, headers=headers).status_code == 204
    assert_gone(stack, stack_settings, user)


# --- recent sign-in and resuming -----------------------------------------------------------


def test_stale_sign_in_is_403_reauth_required(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    clock: FakeClock,
) -> None:
    """The token is still valid, but the sign-in in it is 6 minutes old: nothing changes, and
    the attempt is not even counted in the rate limit."""
    user = uploader()
    clock.advance(timedelta(minutes=6))

    response = delete_me(api_client, user)

    assert_error(response, 403, "reauth_required")
    assert auth_email(stack_settings, user) == user.email
    assert not tombstoned(stack, user)
    assert count_for_user(stack, "rate_limits", user) == 0
    assert deleted_events(stack, stack_settings, user) == 0


def test_a_bad_token_is_401(api_client: TestClient) -> None:
    response = api_client.delete(ME_PATH, headers={"X-App-Version": "1.0.0"})
    assert_error(response, 401, "unauthorized")


def test_tombstoned_profile_can_resume_deletion(
    stack: Stack, stack_settings: Settings, api_client: TestClient, uploader: Uploader
) -> None:
    """A deletion interrupted after its tombstone: the tombstoned caller may retry. The event
    belongs to the request that set the tombstone, so a resumed one writes none."""
    user = uploader()
    tombstone(stack, user)

    response = delete_me(api_client, user)

    assert response.status_code == 204
    assert_gone(stack, stack_settings, user)
    assert deleted_events(stack, stack_settings, user) == 0


def test_repeat_after_completion_answers_204_without_writes(
    stack: Stack, stack_settings: Settings, api_client: TestClient, uploader: Uploader
) -> None:
    """After step 5 the token still verifies until it expires, but nothing remains: no rate
    limit row (its foreign key needs the user), no event, no profile."""
    user = uploader()
    assert delete_me(api_client, user).status_code == 204

    response = delete_me(api_client, user)

    assert response.status_code == 204
    assert count_for_user(stack, "rate_limits", user) == 0
    assert deleted_events(stack, stack_settings, user) == 1
    assert_gone(stack, stack_settings, user)


def fresh_uuid(_: re.Match[str]) -> str:
    return str(uuid.uuid4())


def guarded_operations(app: FastAPI) -> list[tuple[str, str]]:
    """Every operation of the OpenAPI document that can answer 401, but `DELETE /v1/me` (which
    answers 204 once the account is gone), as (method, path) with each path parameter set to a
    fresh UUID."""
    operations: list[tuple[str, str]] = []
    for template, methods in app.openapi()["paths"].items():
        path = re.sub(r"\{[^}]+\}", fresh_uuid, template)
        for method, operation in methods.items():
            if "401" in operation["responses"] and (method, template) != ("delete", ME_PATH):
                operations.append((method.upper(), path))
    return operations


def test_a_deleted_accounts_token_is_401_on_every_guarded_route(
    stack: Stack, api_client: TestClient, uploader: Uploader
) -> None:
    """After step 5 the profile is gone with the Auth user, but the token still verifies until
    it expires. Every guarded route refuses it as it refuses a tombstoned caller (review I1):
    the rate limit's row cannot reference the gone user, which is a 401, never a 500."""
    user = uploader()
    assert delete_me(api_client, user).status_code == 204
    operations = guarded_operations(cast(FastAPI, api_client.app))
    assert len(operations) == 11  # a new guarded route joins this test by itself

    for method, path in operations:
        response = api_client.request(method, path, headers=auth_headers(user))

        assert_error(response, 401, "unauthorized")
        assert response.headers["WWW-Authenticate"] == "Bearer"
    assert count_for_user(stack, "rate_limits", user) == 0


def test_user_who_never_consented_can_delete(
    stack: Stack, stack_settings: Settings, api_client: TestClient, make_user: MakeUser
) -> None:
    """No profile at all: step 1 creates it tombstoned (so the event is written once), and the
    cascade removes it with the user."""
    user = make_user()

    response = delete_me(api_client, user)

    assert response.status_code == 204
    assert_gone(stack, stack_settings, user)
    assert deleted_events(stack, stack_settings, user) == 1


def test_delete_without_current_consent_is_allowed(
    stack: Stack, stack_settings: Settings, api_client: TestClient, uploader: Uploader
) -> None:
    """Withdrawing consent means deleting the account: an outdated consent does not block it."""
    user = uploader()
    admin_rows(
        stack,
        "update public.profiles set consent_version = 'an older notice' where id = %s returning id",
        (user.id,),
    )

    response = delete_me(api_client, user)

    assert response.status_code == 204
    assert_gone(stack, stack_settings, user)


def test_another_accounts_consent_rows_stay_unmarked(
    stack: Stack, stack_settings: Settings, api_client: TestClient, make_user: MakeUser
) -> None:
    """Only this account's rows are marked: a row of the same email older than this account's
    profile (a former account) is left as it is, like the export leaves it out."""
    user = make_user()
    insert_audit_row(stack, stack_settings, user.email, age="1 day")
    consent(api_client, stack_settings, user)

    assert delete_me(api_client, user).status_code == 204

    assert audit_marks(stack, stack_settings, user) == [False, True]


def test_the_email_auth_holds_now_is_hashed_not_the_tokens(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    auth_admin: AuthAdmin,
) -> None:
    """The account changed its email after the token was issued (Supabase Auth allows it) and
    consented again under the new address. The event names the address Auth holds now, never
    the token's. Both addresses' consent rows are marked: each was written inside the window
    the account held its address (M2c-2 spec 5.5)."""
    user = uploader()
    consent(api_client, stack_settings, user)  # a row under the token's (old) address
    current = auth_admin.change_email(user.id)
    # This account's row under the new address, from a session signed in under it.
    consent(api_client, stack_settings, auth_admin.sign_in(user.id))

    response = delete_me(api_client, user)

    assert response.status_code == 204
    assert audit_marks(stack, stack_settings, user) == [True]
    assert audit_marks_of(stack, stack_settings, current) == [True]
    assert deleted_events(stack, stack_settings, user) == 0
    _, subject = subject_hash(stack_settings, current)
    [(event_subject,)] = admin_rows(
        stack,
        "select subject_hash from public.security_events where event = %s and request_id = %s",
        (ACCOUNT_DELETED, response.headers["X-Request-ID"]),
    )
    assert event_subject == subject
    assert_gone(stack, stack_settings, user)


def test_an_auth_failure_reading_the_email_is_500_before_any_step(
    stack: Stack,
    stack_settings: Settings,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    log_output: io.StringIO,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The call has counted against the rate limit (charged before Auth is asked), but no
    step has run."""
    user = uploader()
    auth_email_down(api_app, monkeypatch)

    assert_error(delete_me(api_client, user), 500, "internal_error")

    assert not tombstoned(stack, user)
    assert count_for_user(stack, "rate_limits", user) == 1
    assert deleted_events(stack, stack_settings, user) == 0
    assert auth_email(stack_settings, user) == user.email
    logs = log_output.getvalue()
    assert "AuthAdminError" in logs
    for secret in (user.email, user.token, str(user.id)):
        assert secret not in logs


# --- concurrency, limits and pooled connections --------------------------------------------


def test_two_deletes_at_once_both_answer_204_with_one_event(
    stack: Stack, stack_settings: Settings, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: delete_me(api_client, user), range(2)))

    assert [r.status_code for r in responses] == [204, 204]
    assert_gone(stack, stack_settings, user)
    assert deleted_events(stack, stack_settings, user) == 1


def test_delete_me_rate_limited_after_3(
    stack: Stack,
    api_client: TestClient,
    uploader: Uploader,
    fail_after: Callable[[str], None],
) -> None:
    """Three attempts that fail after the tombstone each count; the fourth is refused before
    any step runs."""
    user = uploader()
    fail_after("tombstone")
    for _ in range(DELETE_LIMIT):
        assert_error(delete_me(api_client, user), 500, "internal_error")

    fail_after(NO_FAULT)
    response = delete_me(api_client, user)

    assert_error(response, 429, "rate_limited")
    assert 3590 <= int(response.headers["Retry-After"]) <= 3600
    assert tombstoned(stack, user)


def test_a_rate_limited_delete_never_calls_auth(
    stack: Stack,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The rate limit is charged before the email is read: calls past the limit are refused
    without a request to Auth."""
    user = uploader()
    calls = auth_email_down(api_app, monkeypatch)
    for _ in range(DELETE_LIMIT):
        assert_error(delete_me(api_client, user), 500, "internal_error")

    response = delete_me(api_client, user)

    assert_error(response, 429, "rate_limited")
    assert calls == [user.id] * DELETE_LIMIT
    assert not tombstoned(stack, user)


def test_delete_holds_one_pooled_connection_at_a_time(
    stack: Stack,
    stack_settings: Settings,
    api_app: FastAPI,
    api_client: TestClient,
    uploader: Uploader,
) -> None:
    """The rate-limit connection goes back before the steps take theirs, and no step holds a
    connection across the Storage and Auth calls: one pooled connection is enough."""
    user = uploader()
    with single_connection_pool(stack, api_app):
        response = delete_me(api_client, user)
    assert response.status_code == 204
    assert_gone(stack, stack_settings, user)


# --- failures and retries ------------------------------------------------------------------


@pytest.mark.usefixtures("parsed_upload")
@pytest.mark.parametrize("step", DELETION_STEPS)
def test_a_failure_after_each_step_is_finished_by_a_retry(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    fail_after: Callable[[str], None],
    log_output: io.StringIO,
    step: str,
) -> None:
    """A failure after any step answers 500 and leaves exactly the earlier steps done; a retry
    by the same (tombstoned or vanished) caller finishes the rest. The event is written once."""
    user = account_with_data(stack, stack_settings, api_client, uploader)
    done = DELETION_STEPS.index(step)
    fail_after(step)

    assert_error(delete_me(api_client, user), 500, "internal_error")

    if done < DELETION_STEPS.index("auth_user"):
        assert tombstoned(stack, user)
        assert audit_marks(stack, stack_settings, user) == [done >= 1]
        assert (count_for_user(stack, "user_keys", user) == 0) == (done >= 2)
        assert (stored_blobs(stack, user) == []) == (done >= 3)
        assert auth_email(stack_settings, user) == user.email
    else:
        assert_gone(stack, stack_settings, user)
    assert deleted_events(stack, stack_settings, user) == 1
    logs = log_output.getvalue()
    assert "InjectedFault" in logs
    for secret in (user.email, FAULT_MARKER, user.token):
        assert secret not in logs

    fail_after(NO_FAULT)
    assert delete_me(api_client, user).status_code == 204

    assert_gone(stack, stack_settings, user)
    assert audit_marks(stack, stack_settings, user) == [True]
    assert deleted_events(stack, stack_settings, user) == 1


# --- against an upload in flight -----------------------------------------------------------


# What the stalled upload answers once the deletion ran meanwhile, by where it stalled:
# - stored_result: a repeat of a finished upload, stalled before it reads the stored result;
#   the row is gone with the user, so it answers as for a row another attempt holds;
# - after_put: claimed before the tombstone; its ingest finds no profile (401);
# - an ingest point: it holds the profile lock, so the deletion waits and the upload commits;
# - after_commit: committed before the deletion began.
EXPECTED_UPLOAD_ANSWER: dict[str, tuple[int, str | None]] = {
    "stored_result": (409, "upload_in_progress"),
    "after_put": (401, "unauthorized"),
    **dict.fromkeys(INGEST_FAULT_POINTS, (201, None)),
    "after_commit": (201, None),
}


def test_every_upload_fault_point_has_an_expected_answer() -> None:
    assert set(EXPECTED_UPLOAD_ANSWER) == set(UPLOAD_FAULT_POINTS)


@pytest.mark.usefixtures("parsed_upload")
@pytest.mark.parametrize("point", UPLOAD_FAULT_POINTS)
def test_deletion_against_an_in_flight_upload(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    monkeypatch: pytest.MonkeyPatch,
    point: str,
) -> None:
    user = uploader()
    if point == "stored_result":  # only a repeat of a finished upload reaches it
        assert upload(api_client, user).status_code == 201
    reached, release = stall_upload_at(monkeypatch, point)
    holds_the_profile_lock = point in INGEST_FAULT_POINTS

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            in_flight = executor.submit(upload, api_client, user)
            assert reached.wait(LOCK_WAIT_SECONDS)
            deletion = executor.submit(delete_me, api_client, user)
            if holds_the_profile_lock:
                wait_until_blocked_on_a_lock(stack, PROFILE_LOCK_QUERY)
            else:
                deletion.result()  # it finishes while the upload is stalled
            release.set()
            upload_response, delete_response = in_flight.result(), deletion.result()
    finally:
        release.set()

    assert delete_response.status_code == 204
    status, code = EXPECTED_UPLOAD_ANSWER[point]
    if code is None:
        assert upload_response.status_code == status
    else:
        assert_error(upload_response, status, code)
    assert_gone(stack, stack_settings, user)
