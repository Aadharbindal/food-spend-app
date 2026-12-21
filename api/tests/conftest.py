"""Session-wide fixtures for tests against the local Supabase stack (marker `db`).

- `stack`: the running stack's URLs and keys (see `tests/db_harness.py`).
- `make_user`: creates signed-in users and deletes them, and their deletion-ledger entries,
  when the test ends.
- `db_pool`: a connection pool as the API's own login role (`fsa_api_local`).
- `api_conn`: one connection of its own as that role, in autocommit mode like pooled ones.
- `store`: the invoice store (Supabase Storage) of the local stack.
- `ledger`: the deletion ledger (Supabase Storage) of the local stack.
- `merchant_key`: fresh merchant identifiers; their merchants (shared rows that outlive the test
  users) are deleted afterwards.
- `uploader`: signed-in users who accepted the notice; their stored PDFs, and the merchants
  only their uploads name, are deleted afterwards.
- `log_output`: everything the `app` loggers write, formatted and redacted as in production.
- `api_client`: a `TestClient` for an app configured for the local stack, with master and HMAC
  keys generated for this session only (never written anywhere). The client runs the app's
  lifespan, so the app has its pool.
- `parse_stub`, `cached_parse` and `parsed_upload`: the upload parses without the sandbox.
- `fail_after`: the account deletion's fault hook.

The upload and deletion fixtures are here, not in `tests/api`, because the job tests
(`tests/jobs`) drive uploads and deletions too.
"""

from __future__ import annotations

import base64
import hashlib
import io
import logging
import os
from collections.abc import Callable, Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import AnyHttpUrl, SecretStr
from tests.api.account_support import FAULT_MARKER, NO_FAULT
from tests.db_harness import (
    STACK_APP_VERSION,
    AuthAdmin,
    InjectedFault,
    MakeUser,
    MerchantKey,
    Stack,
    TestUser,
    admin_rows,
    connect_as_api,
    delete_merchants,
    delete_merchants_named_only_by,
    give_consent,
    random_fssai,
    random_gstin,
    require_stack,
    users_made_by,
)
from tests.fake_clock import FakeClock
from tests.order_support import COMBINED, new_order_id, outcome_of
from tests.upload_support import ParseStub, Uploader, parsed_outcome, stored_blobs

from app.api import upload as flow
from app.api.app import create_app
from app.api.routers import me
from app.config import KEY_BYTES, Settings
from app.config.logging import build_log_handler
from app.db.pool import Conn, Pool, open_pool
from app.parsers.models import Merchant
from app.parsers.pipeline import ParseOutcome
from app.storage import DeletionLedger, InvoiceStore, open_deletion_ledger, open_invoice_store


def pytest_runtest_setup(item: pytest.Item) -> None:
    """A `db` test skips (or fails under FSA_REQUIRE_DB) before its fixtures run."""
    if item.get_closest_marker("db") is not None:
        require_stack()


def _session_key() -> SecretStr:
    return SecretStr(base64.b64encode(os.urandom(KEY_BYTES)).decode())


@pytest.fixture(scope="session")
def stack() -> Stack:
    return require_stack()


@pytest.fixture(scope="session")
def stack_settings(stack: Stack) -> Settings:
    """Settings for the local stack. The keys are random per session and live only in memory."""
    return Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue] - pydantic-settings init option
        database_url=SecretStr(stack.api_database_url),
        supabase_url=AnyHttpUrl(stack.api_url),
        supabase_service_role_key=SecretStr(stack.service_role_key),
        jwt_issuer=stack.jwt_issuer,
        invoice_master_keys={"test": _session_key()},
        active_master_kid="test",
        consent_hmac_keys={"test": _session_key()},
        active_hmac_kid="test",
        consent_notice_version="test",
        consent_notice_sha256=hashlib.sha256(b"test notice").hexdigest(),
        min_app_version=STACK_APP_VERSION,
    )


@pytest.fixture(scope="session")
def db_pool(stack_settings: Settings) -> Iterator[Pool]:
    with open_pool(stack_settings) as pool:
        yield pool


@pytest.fixture
def api_conn(stack: Stack) -> Iterator[Conn]:
    with connect_as_api(stack) as conn:
        yield conn


@pytest.fixture
def store(stack_settings: Settings) -> Iterator[InvoiceStore]:
    with open_invoice_store(stack_settings) as invoice_store:
        yield invoice_store


@pytest.fixture
def ledger(stack_settings: Settings) -> Iterator[DeletionLedger]:
    with open_deletion_ledger(stack_settings) as deletion_ledger:
        yield deletion_ledger


@pytest.fixture
def merchant_key(stack: Stack) -> Iterator[MerchantKey]:
    gstins: list[str] = []
    fssais: list[str] = []

    def make(*, gstin: bool = True) -> tuple[str | None, str]:
        key_gstin = random_gstin() if gstin else None
        if key_gstin is not None:
            gstins.append(key_gstin)
        fssais.append(fssai := random_fssai())
        return key_gstin, fssai

    try:
        yield make
    finally:
        rows = admin_rows(
            stack,
            "select id from public.merchants where gstin = any(%s) or fssai = any(%s)",
            (gstins, fssais),
        )
        delete_merchants(stack, [row[0] for row in rows])


@pytest.fixture
def printed_merchant(merchant_key: MerchantKey) -> Callable[[], Merchant]:
    """``printed_merchant()``: a merchant as printed, keyed on fresh identifiers."""

    def make() -> Merchant:
        gstin, fssai = merchant_key()
        return Merchant(name_raw="Test Kitchen", gstin=gstin, fssai=fssai, city=None, state=None)

    return make


@pytest.fixture(scope="session")
def auth_admin(stack: Stack) -> Iterator[AuthAdmin]:
    admin = AuthAdmin(stack)
    try:
        yield admin
    finally:
        admin.close()


@pytest.fixture
def make_user(auth_admin: AuthAdmin) -> Iterator[MakeUser]:
    """`make_user(aud=None, role=None, email=None) -> TestUser`; every user is deleted after
    the test."""
    with users_made_by(auth_admin) as make:
        yield make


@pytest.fixture
def uploader(stack: Stack, stack_settings: Settings, make_user: MakeUser) -> Iterator[Uploader]:
    """`uploader()`: a signed-in user who accepted the current notice. Every blob stored under
    these users' prefixes is deleted after the test (deleting a user leaves Storage alone), and
    so is every merchant only these users' uploads name (merchants outlive their users, and a
    published name must not stay behind)."""
    users: list[TestUser] = []

    def make() -> TestUser:
        user = make_user()
        give_consent(stack, stack_settings, user)
        users.append(user)
        return user

    try:
        yield make
    finally:
        try:
            with open_invoice_store(stack_settings) as store:
                for user in users:
                    for name in stored_blobs(stack, user):
                        store.delete(name)
        finally:
            delete_merchants_named_only_by(stack, [user.id for user in users])


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def api_app(stack_settings: Settings, clock: FakeClock) -> FastAPI:
    return create_app(stack_settings, clock=clock)


@pytest.fixture
def api_client(api_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(api_app) as client:  # entering runs the lifespan, which opens the pool
        yield client


@pytest.fixture
def log_output() -> Iterator[io.StringIO]:
    """Everything the ``app`` loggers write, formatted and redacted as in production."""
    stream = io.StringIO()
    handler = build_log_handler(stream)
    logger = logging.getLogger("app")
    logger.addHandler(handler)
    try:
        yield stream
    finally:
        logger.removeHandler(handler)


@pytest.fixture
def parse_stub(monkeypatch: pytest.MonkeyPatch) -> ParseStub:
    """`parse_stub(fn)`: the upload parses with `fn` instead of the sandbox (fault injection)."""

    def install(fn: Callable[[bytes], ParseOutcome]) -> None:
        monkeypatch.setattr(flow, "parse_pdf_sandboxed", fn)

    return install


@pytest.fixture
def cached_parse(parse_stub: ParseStub) -> None:
    """For tests whose subject is not the parse: every upload gets `PARSED_PDF`'s real outcome
    without spawning the sandbox again (the parse itself is tested on real parses)."""
    parse_stub(lambda _pdf: parsed_outcome())


@pytest.fixture
def parsed_upload(parse_stub: ParseStub, printed_merchant: Callable[[], Merchant]) -> None:
    """Every upload in the test parses as the combined fixture of a merchant of this test's own
    (a new order each time), without the sandbox. The merchant is deleted after the test by
    its identifiers, so this suits a test that deletes the account (whose cascade leaves the
    shared merchant row with nothing naming it)."""
    merchant = printed_merchant()
    parse_stub(lambda _pdf: outcome_of(COMBINED, merchant, new_order_id()))


@pytest.fixture
def fail_after(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[str], None]]:
    """`fail_after(step)`: from now on the account deletion raises `InjectedFault` right after
    `step` (one of `DELETION_STEPS`); `fail_after(NO_FAULT)` stops it."""
    failing = {"step": NO_FAULT}

    def fault(step: str) -> None:
        if step == failing["step"]:
            raise InjectedFault(f"{FAULT_MARKER} at {step}")

    monkeypatch.setattr(me, "inject_fault", fault)

    def set_step(step: str) -> None:
        failing["step"] = step

    yield set_step
