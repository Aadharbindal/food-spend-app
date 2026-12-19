"""Shared fixtures for the API tests: placeholder settings, an app, the upload's parse stub
(and `parsed_upload`, which uses it) and the account deletion's fault hook (`fail_after`)."""

from collections.abc import Callable, Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.api.account_support import FAULT_MARKER, NO_FAULT
from tests.api.support import ParseStub
from tests.db_harness import InjectedFault
from tests.order_support import COMBINED, new_order_id, outcome_of

from app.api import upload as flow
from app.api.app import create_app
from app.api.routers import me
from app.config import Settings
from app.parsers.models import Merchant
from app.parsers.pipeline import ParseOutcome


@pytest.fixture
def settings() -> Settings:
    """Placeholder settings that require app version 1.0.0."""
    return Settings.placeholder().model_copy(update={"min_app_version": "1.0.0"})


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


@pytest.fixture
def parse_stub(monkeypatch: pytest.MonkeyPatch) -> ParseStub:
    """`parse_stub(fn)`: the upload parses with `fn` instead of the sandbox (fault injection)."""

    def install(fn: Callable[[bytes], ParseOutcome]) -> None:
        monkeypatch.setattr(flow, "parse_pdf_sandboxed", fn)

    return install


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
