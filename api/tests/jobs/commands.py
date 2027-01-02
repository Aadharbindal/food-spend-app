"""Every `fsa-jobs` command, for the tests that must hold for each one (spec 8, F8): a second
run while the lock is held exits 0, and a run logs no personal data.

To add a command, append a `CommandCase` to `CLI_COMMANDS`:
- its name;
- a `seed` that gives the user some data the command would act on, and returns the command's
  extra arguments (most commands take none);
- a `state` probe that reads back what the command could change for that user (any comparable
  value). A run while the lock is held must leave it equal.

`test_every_registered_command_is_listed` fails until a registered command is listed.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx
from pydantic import SecretStr
from tests.db_harness import (
    Stack,
    TestUser,
    admin_rows,
    connect_as_api,
    random_gstin,
    random_key,
    supabase_ledger,
)
from tests.order_support import (
    COMBINED,
    drop_snapshot,
    ingested_order,
    invoice_row,
    make_old,
    new_order_id,
    outcome_of,
    reseal_snapshot,
    seed_order,
    snapshot_of_seed_order,
)
from tests.upload_support import backdate_blob, put_blob, stored_blobs

from app.config import Settings
from app.crypto.keys import get_or_create_user_key
from app.parsers.models import Merchant
from app.storage import LEDGER_BUCKET, open_invoice_store, storage_path

# `seed(stack, settings, user, now)` -> the command's extra arguments. `settings` are the jobs'
# (the test stack's keys), for a seed that seals data under the user's own key.
type Seed = Callable[[Stack, Settings, TestUser, datetime], list[str]]
# `make(stack, user, now)` -> the id of one row of `user` that the command acts on.
type MakeRow = Callable[[Stack, TestUser, datetime], uuid.UUID]
# `state(stack, user)` -> what the command could change for the user, for comparison.
type State = Callable[[Stack, TestUser], object]


@dataclass(frozen=True)
class CommandCase:
    command: str
    seed: Seed
    state: State

    def __str__(self) -> str:  # the parametrize id
        return self.command


def seed_stuck_upload(stack: Stack, settings: Settings, user: TestUser, now: datetime) -> list[str]:
    """An upload row left `processing` a day ago: `reset-stuck` fails it."""
    admin_rows(
        stack,
        "insert into public.invoices (user_id, sha256, status, uploaded_at)"
        " values (%s, %s, 'processing', %s) returning id",
        (user.id, hashlib.sha256(uuid.uuid4().bytes).hexdigest(), now - timedelta(days=1)),
    )
    return []


def failed_upload(stack: Stack, user: TestUser, uploaded_at: datetime) -> uuid.UUID:
    """A `failed` upload row of `user`, uploaded at `uploaded_at`."""
    [(invoice_id,)] = admin_rows(
        stack,
        "insert into public.invoices (user_id, sha256, status, error_code, uploaded_at)"
        " values (%s, %s, 'failed', 'pdf_unprocessable', %s) returning id",
        (user.id, hashlib.sha256(uuid.uuid4().bytes).hexdigest(), uploaded_at),
    )
    return invoice_id


def old_failed_upload(stack: Stack, user: TestUser, now: datetime) -> uuid.UUID:
    """A failed upload row 91 days old: `purge-failed` deletes it."""
    return failed_upload(stack, user, now - timedelta(days=91))


def subject_hash_of(user: TestUser) -> str:
    """A subject hash for `user`'s seeded security events and consent_audit rows (not the
    API's HMAC: only a key to find them by)."""
    return hashlib.sha256(str(user.id).encode()).hexdigest()


def security_event(
    stack: Stack, now: datetime, age: str, subject_hash: str | None = None
) -> uuid.UUID:
    """A `test_event` security event `age` (a Postgres interval, for example `'1 year 1
    second'`) before `now`, measured in SQL as the purge measures it (a calendar year)."""
    [(event_id,)] = admin_rows(
        stack,
        "insert into public.security_events (event, subject_hash, at)"
        " values ('test_event', %s, %s::timestamptz - %s::interval) returning id",
        (subject_hash, now, age),
    )
    return event_id


def old_security_event(stack: Stack, user: TestUser, now: datetime) -> uuid.UUID:
    """A security event a year and a day old: `purge-security-events` deletes it."""
    return security_event(stack, now, "1 year 1 day", subject_hash_of(user))


def security_events_of(stack: Stack, user: TestUser) -> object:
    """The ids of the security events seeded for `user`."""
    return admin_rows(
        stack,
        "select id from public.security_events where subject_hash = %s order by id",
        (subject_hash_of(user),),
    )


def consent_audit_row(
    stack: Stack,
    now: datetime,
    granted_age: str,
    withdrawn_age: str | None = None,
    deleted_age: str | None = None,
    subject_hash: str | None = None,
) -> uuid.UUID:
    """A `consent_audit` row granted `granted_age` before `now` (a Postgres interval, as in
    `security_event`), and withdrawn or account-deleted that long before `now` when given. The
    subject hash is random unless given. A null age gives a null time."""
    [(row_id,)] = admin_rows(
        stack,
        "insert into public.consent_audit (subject_hash, hmac_key_id, notice_version,"
        " age_confirmed, granted_at, withdrawn_at, account_deleted_at)"
        " select %s, 'test-hmac-kid', 'test', true, at - %s::interval, at - %s::interval,"
        " at - %s::interval"
        " from (select %s::timestamptz as at) as frozen"
        " returning id",
        (
            subject_hash or hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
            granted_age,
            withdrawn_age,
            deleted_age,
            now,
        ),
    )
    return row_id


def old_consent_audit_row(stack: Stack, user: TestUser, now: datetime) -> uuid.UUID:
    """A consent_audit row last touched (withdrawn) 3 years and a day ago:
    `purge-consent-audit` deletes it."""
    return consent_audit_row(
        stack, now, "5 years", "3 years 1 day", subject_hash=subject_hash_of(user)
    )


def consent_audit_of(stack: Stack, user: TestUser) -> object:
    """The ids of the consent_audit rows seeded for `user`."""
    return admin_rows(
        stack,
        "select id from public.consent_audit where subject_hash = %s order by id",
        (subject_hash_of(user),),
    )


def expired_pdf(stack: Stack, user: TestUser, now: datetime) -> uuid.UUID:
    """A parsed upload row whose PDF retention ended a day ago, with no pin: `purge-pdfs`
    purges it. The row names a blob that was never stored (deleting a missing blob is not an
    error), so no upload is needed."""
    uploaded_at = now - timedelta(days=31)
    [(invoice_id,)] = admin_rows(
        stack,
        "insert into public.invoices (user_id, sha256, status, snapshot_status, uploaded_at,"
        " pdf_expires_at) values (%s, %s, 'parsed', 'skipped_unplaced_line', %s, %s)"
        " returning id",
        (
            user.id,
            hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
            uploaded_at,
            uploaded_at + timedelta(days=30),
        ),
    )
    admin_rows(
        stack,
        "update public.invoices set storage_path = %s where id = %s returning id",
        (storage_path(user.id, invoice_id, uploaded_at), invoice_id),
    )
    return invoice_id


def pdf_rows(stack: Stack, user: TestUser) -> object:
    """The user's upload rows: id, PDF path and when the PDF was deleted."""
    return admin_rows(
        stack,
        "select id, storage_path, pdf_deleted_at from public.invoices where user_id = %s"
        " order by id",
        (user.id,),
    )


def no_arguments(make_row: MakeRow) -> Seed:
    """A seed that makes one row with `make_row` and passes the command no extra arguments."""

    def seed(stack: Stack, settings: Settings, user: TestUser, now: datetime) -> list[str]:
        make_row(stack, user, now)
        return []

    return seed


def upload_rows(stack: Stack, user: TestUser) -> object:
    """The user's upload rows: id, status and error code."""
    return admin_rows(
        stack,
        "select id, status::text, error_code::text from public.invoices"
        " where user_id = %s order by id",
        (user.id,),
    )


def seed_orphan_blob(stack: Stack, settings: Settings, user: TestUser, now: datetime) -> list[str]:
    """A blob no row names, from an upload attempt a day ago: `sweep-orphans` deletes it."""
    path = storage_path(user.id, uuid.uuid4(), now - timedelta(days=1))
    put_blob(stack, path)
    backdate_blob(stack, path, now - timedelta(days=1))
    return []


def user_blobs(stack: Stack, user: TestUser) -> object:
    """The names of the objects under the user's prefix."""
    return sorted(stored_blobs(stack, user))


def seed_unfinished_deletion(
    stack: Stack, settings: Settings, user: TestUser, now: datetime
) -> list[str]:
    """The user's deletion was tombstoned an hour and a second ago and never finished:
    `finish-deletions` finishes it."""
    admin_rows(
        stack,
        "update public.profiles set tombstoned_at = %s where id = %s returning id",
        (now - timedelta(hours=1, seconds=1), user.id),
    )
    return []


def account_rows(stack: Stack, user: TestUser) -> object:
    """Whether the user's Auth user is there, and their profile's tombstone time."""
    users = admin_rows(stack, "select id from auth.users where id = %s", (user.id,))
    profiles = admin_rows(
        stack, "select tombstoned_at from public.profiles where id = %s", (user.id,)
    )
    return users, profiles


def recorded_deletion(age: timedelta) -> Seed:
    """A seed that writes the user's deletion-ledger entry, deleted `age` before `now`, through
    the app's own `DeletionLedger` (`make_user`'s teardown removes it)."""

    def seed(stack: Stack, settings: Settings, user: TestUser, now: datetime) -> list[str]:
        with httpx.Client(timeout=30) as http:
            supabase_ledger(stack, http).record(user.id, now - age)
        return []

    return seed


def account_and_ledger_rows(stack: Stack, user: TestUser) -> object:
    """The user's account (`account_rows`) and whether the ledger holds their entry."""
    entries = admin_rows(
        stack,
        "select name from storage.objects where bucket_id = %s and name = %s",
        (LEDGER_BUCKET, str(user.id)),
    )
    return account_rows(stack, user), entries


def seed_old_order(stack: Stack, settings: Settings, user: TestUser, now: datetime) -> list[str]:
    """An order (`seed_order`) whose two invoices an older parser read: the combined source
    with its snapshot (replayed) and the merchant-only one with only its held PDF (read from
    Storage and parsed in the sandbox). `reparse --order` re-parses and rebuilds it."""
    with open_invoice_store(settings) as store:
        order = seed_order(stack, settings, store, user)
    combined, merchant_only = order.invoice_ids
    reseal_snapshot(stack, user, combined, order.key, snapshot_of_seed_order(COMBINED))
    drop_snapshot(stack, merchant_only)
    make_old(stack, *order.invoice_ids)
    return ["--order", str(order.order_id)]


def order_parse_rows(stack: Stack, user: TestUser) -> object:
    """The user's invoices' parse fields and their orders' rows."""
    invoices = admin_rows(
        stack,
        "select to_jsonb(i) from public.invoices i where user_id = %s order by id",
        (user.id,),
    )
    orders = admin_rows(
        stack, "select to_jsonb(o) from public.orders o where user_id = %s order by id", (user.id,)
    )
    return invoices, orders


def seed_open_feedback(
    stack: Stack, settings: Settings, user: TestUser, now: datetime
) -> list[str]:
    """An open feedback report on one of the user's invoices: `resolve-feedback <id>` resolves
    it."""
    invoice_id = invoice_row(stack, user)
    [(feedback_id,)] = admin_rows(
        stack,
        "insert into public.parse_feedback (user_id, invoice_id) values (%s, %s) returning id",
        (user.id, invoice_id),
    )
    return [str(feedback_id)]


def feedback_rows(stack: Stack, user: TestUser) -> object:
    """The user's feedback reports: id, status and resolution time."""
    return admin_rows(
        stack,
        "select id, status::text, resolved_at from public.parse_feedback where user_id = %s"
        " order by id",
        (user.id,),
    )


def seed_published_merchant(
    stack: Stack, settings: Settings, user: TestUser, now: datetime
) -> list[str]:
    """An order of the user at a merchant of its own whose name is published:
    `clear-merchant-name <id>` clears it. The order names the merchant, so the `uploader`
    fixture deletes it afterwards even once its name reports are gone."""
    printed = Merchant(
        name_raw="Test Kitchen", gstin=random_gstin(), fssai=None, city=None, state=None
    )
    with connect_as_api(stack) as conn:
        order_id, _ = ingested_order(
            stack, conn, user, outcome_of(COMBINED, printed, new_order_id())
        )
    [(merchant_id,)] = admin_rows(
        stack,
        "update public.merchants set name_raw = 'Test Kitchen'"
        " where id = (select merchant_id from public.orders where id = %s) returning id",
        (order_id,),
    )
    return [str(merchant_id)]


def merchant_rows(stack: Stack, user: TestUser) -> object:
    """The published names and name-report counts of the merchants the user's orders name."""
    return admin_rows(
        stack,
        "select m.id, m.name_raw,"
        " (select count(*) from public.merchant_name_reports r where r.merchant_id = m.id)"
        " from public.merchants m"
        " where m.id in (select merchant_id from public.orders where user_id = %s) order by m.id",
        (user.id,),
    )


def seed_idle_account(stack: Stack, settings: Settings, user: TestUser, now: datetime) -> list[str]:
    """The user was last active 3 years and a day ago: `inactivity-report --ids` lists them."""
    admin_rows(
        stack,
        "update public.profiles set last_active_at = %s::timestamptz - interval '3 years 1 day'"
        " where id = %s returning id",
        (now, user.id),
    )
    return ["--ids"]


def profile_rows(stack: Stack, user: TestUser) -> object:
    """The user's profile: last activity and tombstone time."""
    return admin_rows(
        stack,
        "select last_active_at, tombstoned_at from public.profiles where id = %s",
        (user.id,),
    )


def with_master_keys(settings: Settings, active: str, keys: dict[str, SecretStr]) -> Settings:
    """`settings` with the master keyring `keys`, `active` the kid new DEKs are wrapped under."""
    return settings.model_copy(update={"invoice_master_keys": keys, "active_master_kid": active})


def key_on_kid(stack: Stack, settings: Settings, user: TestUser, kid: str) -> None:
    """Gives `user` a DEK wrapped under the master key `kid` of `settings`' keyring."""
    keyring = with_master_keys(settings, kid, settings.invoice_master_keys)
    with connect_as_api(stack) as conn:
        get_or_create_user_key(conn, keyring, user.id)


def seed_retired_key(stack: Stack, settings: Settings, user: TestUser, now: datetime) -> list[str]:
    """The user's DEK is wrapped under a kid other than the active one, whose key the jobs'
    settings do not hold: `rewrap-keys` tries to move it and counts it failed."""
    retired = {**settings.invoice_master_keys, "retired": random_key()}
    key_on_kid(
        stack, with_master_keys(settings, settings.active_master_kid, retired), user, "retired"
    )
    return []


def key_rows(stack: Stack, user: TestUser) -> object:
    """The user's key row: its DEK id, master kid and wrapped DEK."""
    return admin_rows(
        stack,
        "select dek_id, master_key_id, wrapped_dek from public.user_keys where user_id = %s",
        (user.id,),
    )


def seed_confirm_link(stack: Stack, settings: Settings, user: TestUser, now: datetime) -> list[str]:
    """An address whose link to confirm ended a minute ago: `purge-confirm-links` removes it."""
    admin_rows(
        stack,
        "insert into public.inbound_addresses (user_id, word_hash, confirm_url, confirm_until)"
        " values (%s, %s, 'https://mail.google.com/mail/vf-made-up', %s) returning user_id",
        (user.id, hashlib.sha256(user.id.bytes).hexdigest(), now - timedelta(minutes=1)),
    )
    return []


def confirm_links(stack: Stack, user: TestUser) -> object:
    return admin_rows(
        stack, "select confirm_url from public.inbound_addresses where user_id = %s", (user.id,)
    )


CLI_COMMANDS: list[CommandCase] = [
    CommandCase("reset-stuck", seed_stuck_upload, upload_rows),
    CommandCase("purge-confirm-links", seed_confirm_link, confirm_links),
    CommandCase("purge-failed", no_arguments(old_failed_upload), upload_rows),
    CommandCase("purge-security-events", no_arguments(old_security_event), security_events_of),
    CommandCase("purge-consent-audit", no_arguments(old_consent_audit_row), consent_audit_of),
    CommandCase("purge-pdfs", no_arguments(expired_pdf), pdf_rows),
    CommandCase("sweep-orphans", seed_orphan_blob, user_blobs),
    CommandCase("finish-deletions", seed_unfinished_deletion, account_rows),
    # The user's account is still there although the ledger records its deletion: as after a
    # restore, `replay-deletions` deletes it.
    CommandCase("replay-deletions", recorded_deletion(timedelta(0)), account_and_ledger_rows),
    # Deleted a year ago, far past the test settings' backup window plus 30 days.
    CommandCase(
        "purge-deletion-ledger", recorded_deletion(timedelta(days=365)), account_and_ledger_rows
    ),
    # The local stack has no vault, so nothing to seed; tests/jobs/test_purge_backups.py runs it.
    CommandCase("purge-backups", lambda *_: [], lambda *_: None),
    CommandCase("reparse", seed_old_order, order_parse_rows),
    CommandCase("resolve-feedback", seed_open_feedback, feedback_rows),
    CommandCase("clear-merchant-name", seed_published_merchant, merchant_rows),
    CommandCase("inactivity-report", seed_idle_account, profile_rows),
    CommandCase("rewrap-keys", seed_retired_key, key_rows),
]
