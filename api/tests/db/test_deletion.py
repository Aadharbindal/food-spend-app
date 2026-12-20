"""`delete_account` against the real local stack, for the cases the route tests reach only by
racing two requests (pre-flight ruling F16)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import psycopg
import pytest
from tests.db_harness import (
    AuthAdmin,
    MakeUser,
    Stack,
    TestUser,
    admin_rows,
    give_consent,
    insert_audit_row,
    wait_until_blocked_on_a_lock,
)

from app.config import Settings
from app.db.deletion import (
    ACCOUNT_DELETED_EVENT,
    DELETION_STEPS,
    DeletionServices,
    delete_account,
)
from app.db.pool import Pool
from app.identity import open_auth_admin, subject_hash
from app.storage import DeletionLedger, open_invoice_store

pytestmark = pytest.mark.db


@pytest.fixture
def services(
    db_pool: Pool, stack_settings: Settings, ledger: DeletionLedger
) -> Iterator[DeletionServices]:
    with open_invoice_store(stack_settings) as store, open_auth_admin(stack_settings) as admin:
        yield DeletionServices(db_pool, store, ledger, admin, stack_settings)


def _delete(
    services: DeletionServices, user: TestUser, request_id: str, *, with_email: bool = True
) -> list[str]:
    """Runs the deletion for `user` (with their email, or none as when Auth has none); answers
    the steps it reached."""
    reached: list[str] = []
    delete_account(
        services,
        user_id=user.id,
        email=user.email if with_email else None,
        now=datetime.now(UTC),
        request_id=request_id,
        fault=reached.append,
    )
    return reached


def _deleted_events(stack: Stack, request_id: str) -> int:
    [(count,)] = admin_rows(
        stack,
        "select count(*) from public.security_events where event = %s and request_id = %s",
        (ACCOUNT_DELETED_EVENT, request_id),
    )
    return count


def test_a_user_gone_from_auth_is_already_deleted(
    stack: Stack, services: DeletionServices, make_user: MakeUser, auth_admin: AuthAdmin
) -> None:
    """Another request finished step 5 after this one passed its rate limit: the profile it
    would insert fails its foreign key, so the deletion is complete and no step runs."""
    user = make_user()
    auth_admin.delete_user(user.id)
    request_id = str(uuid.uuid4())

    assert _delete(services, user, request_id) == []

    assert admin_rows(stack, "select 1 from public.profiles where id = %s", (user.id,)) == []
    assert _deleted_events(stack, request_id) == 0


def test_a_tombstone_inserted_meanwhile_is_not_set_twice(
    stack: Stack, services: DeletionServices, make_user: MakeUser
) -> None:
    """A user without a profile, deleted by two requests: this one finds no profile to lock,
    and the other inserts the tombstoned profile first. This one's insert then meets that row
    and leaves it as it is: only the request that set the tombstone writes the event."""
    user = make_user()
    request_id = str(uuid.uuid4())
    with psycopg.connect(stack.postgres_url) as other:  # the other request's step 1, uncommitted
        other.execute(
            "insert into public.profiles (id, tombstoned_at) values (%s, now())", (user.id,)
        )
        with ThreadPoolExecutor(max_workers=1) as executor:
            deletion = executor.submit(_delete, services, user, request_id)
            wait_until_blocked_on_a_lock(stack, "%insert into public.profiles%")
            other.commit()
            assert deletion.result() == list(DELETION_STEPS)

    assert _deleted_events(stack, request_id) == 0


@pytest.mark.parametrize(
    "with_history", [False, True], ids=["no hash history", "with a hash history"]
)
def test_without_an_email_the_history_alone_names_the_rows_and_the_event_has_no_subject(
    stack: Stack, services: DeletionServices, make_user: MakeUser, with_history: bool
) -> None:
    """Auth had no email for the user. With no hash history either, nothing names their consent
    rows, so step 2 marks none (never under some other address). With a history, its hashes
    alone name them, and step 2 marks them (M2c-2 spec 5.5). Either way the event carries no
    subject and the other steps still run."""
    user = make_user()
    give_consent(stack, services.settings, user, with_history=with_history)
    insert_audit_row(stack, services.settings, user.email)
    _, subject = subject_hash(services.settings, user.email)
    request_id = str(uuid.uuid4())

    assert _delete(services, user, request_id, with_email=False) == list(DELETION_STEPS)

    marks = admin_rows(
        stack,
        "select account_deleted_at is not null from public.consent_audit where subject_hash = %s",
        (subject,),
    )
    assert marks == [(with_history,)]
    events = admin_rows(
        stack,
        "select subject_hash from public.security_events where event = %s and request_id = %s",
        (ACCOUNT_DELETED_EVENT, request_id),
    )
    assert events == [(None,)]
