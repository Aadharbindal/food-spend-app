"""Session-wide fixtures for tests against the local Supabase stack (marker `db`).

- `stack`: the running stack's URLs and keys (see `tests/db_harness.py`).
- `make_user`: creates signed-in users and deletes them when the test ends.
- `db_pool`: a connection pool as the API's own login role (`fsa_api_local`).
- `api_conn`: one connection of its own as that role, in autocommit mode like pooled ones.
- `store`: the invoice store (Supabase Storage) of the local stack.
- `merchant_key`: fresh merchant identifiers; their merchants (shared rows that outlive the test
  users) are deleted afterwards.
- `uploader`: signed-in users who accepted the notice; their stored PDFs, and the merchants
  only their uploads name, are deleted afterwards.
- `log_output`: everything the `app` loggers write, formatted and redacted as in production.
- `api_client`: a `TestClient` for an app configured for the local stack, with master and HMAC
  keys generated for this session only (never written anywhere). The client runs the app's
  lifespan, so the app has its pool.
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
from tests.db_harness import (
    STACK_APP_VERSION,
    AuthAdmin,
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
from tests.upload_support import Uploader, stored_blobs

from app.api.app import create_app
from app.api.logging import build_log_handler
from app.config import KEY_BYTES, Settings
from app.db.pool import Conn, Pool, open_pool
from app.parsers.models import Merchant
from app.storage import InvoiceStore, open_invoice_store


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
    """`make_user(aud=None, role=None) -> TestUser`; every user is deleted after the test."""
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
        give_consent(stack, user)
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
