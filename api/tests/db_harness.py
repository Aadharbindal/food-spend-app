"""Test harness for the local Supabase stack (the `db` marker's tests).

- The stack's URLs and keys come from `npx --no-install supabase status -o json`, read once per
  session. Keys stay in memory; nothing here writes them to disk or prints them.
- Users are created through the Auth admin API, signed in with the password grant and deleted
  afterwards, so every test owns its users (global constraints).
- `require_stack()` decides what a `db` test does when the stack is unreachable: skip, or fail
  when `FSA_REQUIRE_DB` is set (the quality gate sets it, so a down stack cannot pass silently).
"""

from __future__ import annotations

import base64
import json
import os
import random
import secrets
import shutil
import string
import subprocess
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from functools import cache, partial
from pathlib import Path
from typing import Any, Protocol

import httpx
import jwt
import psycopg
import pytest
from fastapi import FastAPI
from psycopg_pool import ConnectionPool
from pydantic import SecretStr

from app.api.auth import caller_from_claims
from app.config import KEY_BYTES, Settings, secret_key_headers
from app.db.pool import Conn
from app.db.subject_hashes import record_subject_hash
from app.identity import AuthAdminClient, Caller, subject_hash
from app.storage import DeletionLedger, SupabaseLedgerObjects

REPO_ROOT = Path(__file__).resolve().parents[2]
# The API's and the jobs' local login roles (created by supabase/seed.sql) are read from their
# env templates, so the local-only passwords stay in the files the seed's comment lists.
ENV_EXAMPLE = REPO_ROOT / "api" / ".env.example"
JOBS_ENV_EXAMPLE = REPO_ROOT / "api" / ".env.jobs.example"

# The app version the stack settings (`tests/conftest.py`) require; send it as X-App-Version.
STACK_APP_VERSION = "1.0.0"
STACK_UNREACHABLE = "local Supabase not reachable"
REQUIRE_DB_ENV = "FSA_REQUIRE_DB"
STATUS_TIMEOUT_SECONDS = 120
# Every test HTTP call to the stack (Auth, PostgREST, JWKS). The stack can answer slowly while
# the gate loads the machine; httpx's default is 5 seconds.
HTTP_TIMEOUT_SECONDS = 30
# The status keys the harness reads, as printed by Supabase CLI 3.5.0.
STATUS_KEYS = ("API_URL", "DB_URL", "PUBLISHABLE_KEY", "SECRET_KEY", "JWT_SECRET")
# How long a race test waits for a session to block on another one's lock.
LOCK_WAIT_SECONDS = 10


@dataclass(frozen=True)
class Stack:
    """What the tests need from the running local stack. Never printed: it holds keys."""

    api_url: str
    # Superuser connection, for test setup and assertions only (the API never uses it).
    postgres_url: str
    # The API's own login role, a member of fsa_api.
    api_database_url: str
    # The jobs' login role (fsa_jobs_local), a member of fsa_jobs.
    jobs_database_url: str
    publishable_key: str
    service_role_key: str
    # The legacy HS256 secret: only used to prove that HS256 tokens are refused.
    legacy_jwt_secret: str

    @property
    def jwt_issuer(self) -> str:
        return f"{self.api_url}/auth/v1"

    @property
    def jwks_url(self) -> str:
        return f"{self.jwt_issuer}/.well-known/jwks.json"

    def __repr__(self) -> str:  # keep keys out of pytest's failure output
        return f"Stack(api_url={self.api_url!r})"


@dataclass(frozen=True)
class TestUser:
    __test__ = False  # not a test class, despite the name

    id: uuid.UUID
    email: str
    token: str

    def __repr__(self) -> str:  # keep the token and email out of failure output
        return f"TestUser(id={self.id})"

    def caller(self) -> Caller:
        """The Caller that `current_caller` would build from this user's token (the token
        comes straight from local Auth, so its signature is not checked here)."""
        claims = jwt.decode(self.token, options={"verify_signature": False})
        return caller_from_claims(claims)


class InjectedFault(Exception):
    """Raised by a test's fault hook at a named step (fault injection is one of the two fakes
    the global constraints allow)."""


# The `make_user` fixture: `make_user(aud=None, role=None, email=None) -> TestUser`.
type MakeUser = Callable[..., TestUser]


def auth_headers(user: TestUser, request_id: str | None = None) -> dict[str, str]:
    """Headers for a signed-in /v1 request as `user`, with a fresh request ID by default."""
    return {
        "Authorization": f"Bearer {user.token}",
        "X-App-Version": STACK_APP_VERSION,
        "X-Request-ID": request_id or str(uuid.uuid4()),
    }


def supabase_ledger(stack: Stack, http: httpx.Client) -> DeletionLedger:
    """The deletion ledger in the local stack's own bucket, as the app opens it there."""
    key = SecretStr(stack.service_role_key)
    return DeletionLedger(
        SupabaseLedgerObjects(stack.api_url, partial(secret_key_headers, key), http)
    )


@contextmanager
def single_connection_pool(stack: Stack, app: FastAPI) -> Iterator[None]:
    """Replaces the app's pool with a one-connection pool (2 s timeout) for the block. A request
    that holds two pooled connections at once then times out (500) instead of passing."""
    with ConnectionPool(
        stack.api_database_url, kwargs={"autocommit": True}, min_size=1, max_size=1, timeout=2
    ) as pool:
        app.state.pool = pool  # replaces the lifespan's pool
        yield


def admin_rows(stack: Stack, query: str, params: tuple[Any, ...]) -> list[tuple[Any, ...]]:
    """Committed rows read as the superuser on a connection of their own: the tests' view of
    what the API wrote."""
    with psycopg.connect(stack.postgres_url) as admin:
        return admin.execute(query, params).fetchall()  # pyright: ignore[reportArgumentType]


def give_consent(
    stack: Stack, settings: Settings, user: TestUser, *, with_history: bool = True
) -> None:
    """Gives `user` a profile that accepted the stack settings' notice ("test") and records the
    hash of their email in the account's history, as `POST /v1/consent` would, without the API
    round trip or its rate limit. `with_history=False` leaves the history empty: a profile the
    gate refuses until it consents through the API (M2c-2 spec 5.5)."""
    with psycopg.connect(stack.postgres_url) as admin:
        admin.execute(
            "insert into public.profiles (id, consent_version, consented_at)"
            " values (%s, 'test', now())",
            (user.id,),
        )
        if with_history:
            kid, subject = subject_hash(settings, user.email)
            record_subject_hash(admin, user.id, subject, kid)


def insert_audit_row(stack: Stack, settings: Settings, email: str, age: str = "0 days") -> None:
    """A `consent_audit` row of `email` under the active HMAC key, created `age` ago (a Postgres
    interval), as `POST /v1/consent` writes one."""
    _, subject = subject_hash(settings, email)
    admin_rows(
        stack,
        "insert into public.consent_audit (subject_hash, hmac_key_id, notice_version,"
        " age_confirmed, granted_at, created_at)"
        " values (%s, %s, 'a notice', true, now() - %s::interval, now() - %s::interval)"
        " returning id",
        (subject, settings.active_hmac_kid, age, age),
    )


def tombstone(stack: Stack, user: TestUser) -> None:
    """What `DELETE /v1/me` (M2c) does first: the profile is tombstoned."""
    admin_rows(
        stack,
        "update public.profiles set tombstoned_at = now() where id = %s returning id",
        (user.id,),
    )


def connect_as_api(stack: Stack) -> Conn:
    """A connection of its own as the API's login role, in autocommit mode like pooled ones."""
    return psycopg.connect(stack.api_database_url, autocommit=True)


def wait_until(condition: Callable[[], bool], what: str) -> None:
    """Returns once `condition()` is true, polling; fails the test after `LOCK_WAIT_SECONDS`
    (the message says it never happened that `what`)."""
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.05)
    pytest.fail(f"it never happened that {what}")


def wait_until_blocked_on_a_lock(stack: Stack, query_like: str) -> None:
    """Returns once some session waits on a lock in a query matching `query_like` (an ILIKE
    pattern); fails the test after `LOCK_WAIT_SECONDS`. Race tests use it to hold the second
    caller inside its statement while the first one's transaction is still open."""
    with psycopg.connect(stack.postgres_url, autocommit=True) as admin:

        def waiting() -> bool:
            [(count,)] = admin.execute(
                "select count(*) from pg_stat_activity"
                " where wait_event_type = 'Lock' and query ilike %s",
                (query_like,),
            ).fetchall()
            return count > 0

        wait_until(waiting, f"a session waited on a lock in a query like {query_like!r}")


# Merchants named by these users' orders or name reports and by nobody else's.
_MERCHANTS_NAMED_ONLY_BY = """
select m.id from public.merchants m
where m.id in (
    select merchant_id from public.orders where user_id = any(%(users)s)
    union
    select merchant_id from public.merchant_name_reports where user_id = any(%(users)s)
  )
  and not exists (
    select from public.orders o where o.merchant_id = m.id and o.user_id <> all(%(users)s)
  )
  and not exists (
    select from public.merchant_name_reports r
    where r.merchant_id = m.id and r.user_id <> all(%(users)s)
  )
"""


def delete_merchants(stack: Stack, merchant_ids: list[uuid.UUID]) -> None:
    """Deletes these shared merchant rows, which outlive the test users, with the orders and
    name reports that name them first (those foreign keys are ON DELETE RESTRICT). Deleting an
    order deletes its invoices and children."""
    with psycopg.connect(stack.postgres_url) as admin:
        for table in ("orders", "merchant_name_reports"):
            admin.execute(
                f"delete from public.{table} where merchant_id = any(%s)",  # noqa: S608 - fixed table names
                (merchant_ids,),
            )
        admin.execute("delete from public.merchants where id = any(%s)", (merchant_ids,))


def merchants_named_only_by(stack: Stack, user_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    """The merchants that only these users' orders and name reports name. Read it before the
    users' accounts are deleted: the cascade takes the orders and reports that name them, and
    the merchants (shared rows) stay."""
    with psycopg.connect(stack.postgres_url) as admin:
        rows = admin.execute(_MERCHANTS_NAMED_ONLY_BY, {"users": user_ids}).fetchall()
    return [row[0] for row in rows]


def delete_merchants_named_only_by(stack: Stack, user_ids: list[uuid.UUID]) -> None:
    """Deletes the merchants that only these users' orders and name reports name, so no
    merchant (and no published name) the users' uploads created stays in the local database.
    A merchant someone else also names is left alone."""
    delete_merchants(stack, merchants_named_only_by(stack, user_ids))


class UserAdmin(Protocol):
    """What `users_made_by` needs of the Auth admin API and the deletion ledger (`AuthAdmin`)."""

    def create_user(
        self, *, aud: str | None = None, role: str | None = None, email: str | None = None
    ) -> TestUser: ...

    def delete_user(self, user_id: uuid.UUID) -> None: ...

    def remove_ledger_entry(self, user_id: uuid.UUID) -> None: ...


@contextmanager
def users_made_by(admin: UserAdmin) -> Iterator[MakeUser]:
    """`make_user(aud=None, role=None, email=None) -> TestUser` for the block; every user, and the
    deletion-ledger entry a test's account deletion wrote for them, is deleted on exit (so
    entries do not pile up in the ledger across the gate). Each delete is tried even if an
    earlier one fails, and the failure is raised after all have been tried, so one failed delete
    never leaks the other users."""
    with ExitStack() as cleanup:

        def make(
            *, aud: str | None = None, role: str | None = None, email: str | None = None
        ) -> TestUser:
            user = admin.create_user(aud=aud, role=role, email=email)
            cleanup.callback(admin.remove_ledger_entry, user.id)
            cleanup.callback(admin.delete_user, user.id)
            return user

        yield make


def random_gstin() -> str:
    """A well-formed GSTIN (app.parsers.gst.GSTIN_PATTERN) for state code 08 (Rajasthan), never
    reused."""
    letters = "".join(random.choices(string.ascii_uppercase, k=5))  # noqa: S311 - test data
    digits = "".join(random.choices(string.digits, k=4))  # noqa: S311 - test data
    return f"08{letters}{digits}A1Z5"


def random_fssai() -> str:
    return "".join(random.choices(string.digits, k=14))  # noqa: S311 - test data


def random_key() -> SecretStr:
    """A fresh key as `INVOICE_MASTER_KEYS` and `CONSENT_HMAC_KEYS` hold one: base64 of
    `KEY_BYTES` random bytes. Lives only in memory."""
    return SecretStr(base64.b64encode(os.urandom(KEY_BYTES)).decode())


# The `merchant_key` fixture: `merchant_key()` -> (gstin, fssai) for a merchant keyed on a fresh
# GSTIN; `merchant_key(gstin=False)` -> (None, fssai) for an unregistered one. Every merchant
# with these identifiers is deleted after the test.
type MerchantKey = Callable[..., tuple[str | None, str]]


def _database_url(env_example: Path) -> str:
    """The ``DATABASE_URL`` line of an env template."""
    for line in env_example.read_text(encoding="utf-8").splitlines():
        if line.startswith("DATABASE_URL="):
            return line.removeprefix("DATABASE_URL=").strip()
    raise RuntimeError(f"DATABASE_URL is missing from {env_example}")


def _supabase_status() -> dict[str, Any] | None:
    """The CLI's status as JSON, or None when the stack (or Docker) is not running."""
    npx = shutil.which("npx")
    if npx is None:
        return None
    try:
        result = subprocess.run(  # noqa: S603 - fixed arguments, no shell
            [npx, "--no-install", "supabase", "status", "-o", "json"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=STATUS_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    try:
        status = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    return status if isinstance(status, dict) else None


@cache
def load_stack() -> Stack | None:
    """The local stack, or None if it is not reachable. Runs the CLI once per session."""
    status = _supabase_status()
    if status is None:
        return None
    missing = [key for key in STATUS_KEYS if key not in status]
    if missing:
        # The stack is up, so this is a CLI change, not an outage: name the keys.
        raise RuntimeError(f"`supabase status -o json` no longer prints {', '.join(missing)}")
    stack = Stack(
        api_url=str(status["API_URL"]).rstrip("/"),
        postgres_url=str(status["DB_URL"]),
        api_database_url=_database_url(ENV_EXAMPLE),
        jobs_database_url=_database_url(JOBS_ENV_EXAMPLE),
        publishable_key=str(status["PUBLISHABLE_KEY"]),
        service_role_key=str(status["SECRET_KEY"]),
        legacy_jwt_secret=str(status["JWT_SECRET"]),
    )
    try:
        httpx.get(stack.jwks_url, timeout=HTTP_TIMEOUT_SECONDS).raise_for_status()
    except httpx.HTTPError:
        return None
    return stack


def require_stack() -> Stack:
    """The stack for a `db` test: skips without it, or fails under FSA_REQUIRE_DB."""
    stack = load_stack()
    if stack is not None:
        return stack
    if os.environ.get(REQUIRE_DB_ENV) == "1":
        pytest.fail(
            f"{STACK_UNREACHABLE}, and {REQUIRE_DB_ENV} is set: start Docker Desktop and run "
            "`npm run db:start`",
            pytrace=False,
        )
    pytest.skip(STACK_UNREACHABLE)


def new_test_email() -> str:
    """A fresh address no other test user has."""
    return f"fsa-test-{uuid.uuid4().hex}@example.com"


@dataclass(frozen=True)
class _SignIn:
    """How `AuthAdmin.sign_in` signs a test user in. Never printed: it holds the password."""

    email: str
    password: str
    aud: str | None

    def __repr__(self) -> str:
        return "_SignIn()"


class AuthAdmin:
    """Creates, signs in and deletes test users through the local Auth HTTP API."""

    def __init__(self, stack: Stack) -> None:
        self._stack = stack
        self._admin = httpx.Client(
            base_url=f"{stack.api_url}/auth/v1",
            headers={
                "apikey": stack.service_role_key,
                "Authorization": f"Bearer {stack.service_role_key}",
            },
            timeout=HTTP_TIMEOUT_SECONDS,
        )
        self._public = httpx.Client(
            base_url=f"{stack.api_url}/auth/v1",
            headers={"apikey": stack.publishable_key},
            timeout=HTTP_TIMEOUT_SECONDS,
        )
        # Deletes go through the API's own client: one implementation of "404 is already gone".
        self._http = httpx.Client(timeout=HTTP_TIMEOUT_SECONDS)
        self._users = AuthAdminClient(stack.api_url, SecretStr(stack.service_role_key), self._http)
        self._ledger = supabase_ledger(stack, self._http)
        # Each test user's sign-in, kept here only (never in `TestUser`), for `sign_in`.
        self._sign_ins: dict[uuid.UUID, _SignIn] = {}

    def create_user(
        self,
        *,
        aud: str | None = None,
        role: str | None = None,
        user_id: uuid.UUID | None = None,
        email: str | None = None,
    ) -> TestUser:
        """A confirmed user with a fresh password, signed in. `aud` and `role` override the
        values Auth puts in the token (both default to "authenticated"). `user_id` gives the
        user that id (Auth's admin API honours `id`; checked against the local stack), as a
        backup restore brings a deleted user back; by default Auth picks one. `email` gives the
        user that address (one another test user held before); by default a fresh one."""
        email = email or new_test_email()
        password = secrets.token_urlsafe(24)
        body: dict[str, Any] = {"email": email, "password": password, "email_confirm": True}
        if user_id is not None:
            body["id"] = str(user_id)
        if aud is not None:
            body["aud"] = aud
        if role is not None:
            body["role"] = role
        created = self._admin.post("/admin/users", json=body)
        created.raise_for_status()
        user_id = uuid.UUID(created.json()["id"])
        self._sign_ins[user_id] = _SignIn(email=email, password=password, aud=aud)
        try:
            return self.sign_in(user_id)
        except httpx.HTTPError:
            self.delete_user(user_id)
            raise

    def sign_in(self, user_id: uuid.UUID) -> TestUser:
        """Signs the user (made by `create_user`) in again with their password, under the email
        Auth holds now: a fresh token, as after an email change."""
        sign_in = self._sign_ins[user_id]
        # Auth looks the user up by audience, so a non-default one must be named on sign-in.
        headers = {"X-JWT-AUD": sign_in.aud} if sign_in.aud is not None else {}
        signed_in = self._public.post(
            "/token",
            params={"grant_type": "password"},
            json={"email": sign_in.email, "password": sign_in.password},
            headers=headers,
        )
        signed_in.raise_for_status()
        return TestUser(id=user_id, email=sign_in.email, token=signed_in.json()["access_token"])

    def change_email(self, user_id: uuid.UUID) -> str:
        """Gives the user a fresh, confirmed email in Auth and answers it. Tokens issued before
        keep the old one in their `email` claim until they expire."""
        email = new_test_email()
        response = self._admin.put(
            f"/admin/users/{user_id}", json={"email": email, "email_confirm": True}
        )
        response.raise_for_status()
        if user_id in self._sign_ins:
            self._sign_ins[user_id] = replace(self._sign_ins[user_id], email=email)
        return email

    def delete_user(self, user_id: uuid.UUID) -> None:
        """Deletes the user; one already gone (a test deleted its account) is fine."""
        self._users.delete_user(user_id)

    def remove_ledger_entry(self, user_id: uuid.UUID) -> None:
        """Removes the user's deletion-ledger entry, if a test's account deletion wrote one."""
        self._ledger.remove([user_id])

    def close(self) -> None:
        self._admin.close()
        self._public.close()
        self._http.close()
