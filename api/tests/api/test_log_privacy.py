"""What the API logs while it handles a consent, uploads (including failing ones), a PDF view, an
export, a feedback note, a correction, invoice and order deletes and the account's deletion.

Every log record is captured at every level and from every library that could name a request,
and none may carry personal data, credentials, PDF text, or anything the user uploaded: not
the e-mail, the token, the file name, the service-role key, the customer's words, the
merchant or dish names, the order ID, or the text of a database error (its DETAIL line quotes
row values). Nothing here comes from `samples/`.
"""

from __future__ import annotations

import io
import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
import pytest
from fastapi.testclient import TestClient
from tests.api.account_support import delete_me
from tests.api.support import CONSENT_PATH, consent_body
from tests.db_harness import (
    Stack,
    TestUser,
    admin_rows,
    auth_headers,
    delete_merchants,
    merchants_named_only_by,
)
from tests.fixtures.synth.generate import FAKE_PII_MARKERS
from tests.upload_support import (
    FAKE_UPLOAD_FILE_NAME,
    PARSED_PDF,
    UPLOAD_PATH,
    Uploader,
    created,
    fault_at,
    other_bytes,
    upload,
)

from app.api import upload as flow
from app.api.logging import build_log_handler
from app.config import Settings
from app.parsers.sandbox import parse_pdf_sandboxed

pytestmark = pytest.mark.db

# Libraries that log request URLs, headers or SQL when asked to: all held at DEBUG, so a leak
# at any level shows up here even though production keeps them quiet.
CHATTY_LIBRARIES = ("httpx", "httpcore", "uvicorn", "psycopg", "psycopg.pool")
# Words too common to prove a leak ("Test" is inside "testserver").
COMMON_WORDS = {"Test", "at", "1"}
# A real database error's text: its DETAIL line quotes the row's values (here a dish name).
DB_ERROR_TEXT = (
    'duplicate key value violates unique constraint "x"\n'
    "DETAIL:  Key (raw_name)=(Secret Biryani Dish) already exists."
)
# What the user writes: a feedback note naming a person, and a corrected dish name.
FEEDBACK_NOTE = "Ravi Kumar ring the bell"
CORRECTED_DISH = "Secret Corrected Dish"
# How many bytes of the served PDF, after its header line, must not reach a log.
PDF_SAMPLE_BYTES = 32


@contextmanager
def captured_logs() -> Iterator[io.StringIO]:
    """Everything logged inside the block, as text: the ``app`` loggers as production formats
    and redacts them, and every other logger raw (at the root, with any traceback)."""
    stream = io.StringIO()
    app_handler = build_log_handler(stream)
    root_handler = logging.StreamHandler(stream)
    root_handler.setFormatter(logging.Formatter("%(name)s %(levelname)s %(message)s"))
    root, app_logger = logging.getLogger(), logging.getLogger("app")
    chatty = [logging.getLogger(name) for name in CHATTY_LIBRARIES]
    levels = [(logger, logger.level) for logger in (root, app_logger, *chatty)]
    root.addHandler(root_handler)
    app_logger.addHandler(app_handler)
    for logger in (root, app_logger, *chatty):
        logger.setLevel(logging.DEBUG)
    try:
        yield stream
    finally:
        root.removeHandler(root_handler)
        app_logger.removeHandler(app_handler)
        for logger, level in levels:
            logger.setLevel(level)


def forbidden_texts(stack: Stack, user: TestUser) -> dict[str, str]:
    """Label -> text that must not appear in any log line (labels keep the failure message
    free of the values themselves)."""
    parsed = parse_pdf_sandboxed(PARSED_PDF).invoice
    assert parsed is not None
    texts = {
        "email": user.email,
        "token": user.token,
        "service-role key": stack.service_role_key,
        "file name": FAKE_UPLOAD_FILE_NAME,
        "order id": parsed.external_order_id,
        "database error": "Secret Biryani Dish",
        "injected fault": "secret dish name",
        "feedback note": FEEDBACK_NOTE,
        "corrected dish": CORRECTED_DISH,
    }
    assert parsed.merchant is not None
    texts["merchant name"] = parsed.merchant.name_raw
    texts |= {f"dish {i}": item.raw_name for i, item in enumerate(parsed.items)}
    # Every printed customer detail whole, and each distinctive word of it, of the file name and
    # of the customer's name (a log line could carry a fragment).
    texts |= {f"marker {i}": marker for i, marker in enumerate(FAKE_PII_MARKERS)}
    sources = [*FAKE_PII_MARKERS, FAKE_UPLOAD_FILE_NAME.removesuffix(".pdf")]
    words = {word for source in sources for word in source.split()} - COMMON_WORDS
    texts |= {f"word {i}": word for i, word in enumerate(sorted(words))}
    return texts


def test_logs_hold_no_pdf_text_names_tokens_or_emails(
    stack: Stack,
    stack_settings: Settings,
    api_client: TestClient,
    uploader: Uploader,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = uploader()
    # The account's deletion takes the user's name reports with it, but not the merchant they
    # name (a shared row): the uploader fixture could no longer find it, so this test deletes it.
    left_behind: list[uuid.UUID] = []
    try:
        with captured_logs() as stream:
            stored = upload(api_client, user)  # parsed and stored
            invoice_id = stored.json()["invoice_id"]
            order_id = stored.json()["order_id"]
            pdf = api_client.get(
                f"/v1/invoices/{invoice_id}/pdf", headers=auth_headers(user)
            )  # decrypted
            statuses = [
                api_client.post(
                    CONSENT_PATH, json=consent_body(stack_settings), headers=auth_headers(user)
                ).status_code,
                stored.status_code,
                pdf.status_code,
                upload(api_client, user, b"%not a pdf at all").status_code,  # not_a_pdf
                api_client.post(  # a rejected token (a security event)
                    UPLOAD_PATH, headers={**auth_headers(user), "Authorization": "Bearer not.a.jwt"}
                ).status_code,
            ]
            # A fault inside the ingest transaction, then a database error quoting a dish name.
            with monkeypatch.context() as faults:
                fault_at(faults, "children")
                statuses.append(upload(api_client, user, PARSED_PDF + b"\n% a\n").status_code)
            with monkeypatch.context() as faults:
                faults.setattr(flow, "ingest", _raise_database_error)
                statuses.append(upload(api_client, user, PARSED_PDF + b"\n% b\n").status_code)
            # The data-rights routes: what the user reads, writes and deletes.
            export = api_client.get("/v1/me/export", headers=auth_headers(user))
            [(item_id,)] = admin_rows(
                stack, "select id from public.order_items where order_id = %s", (order_id,)
            )
            second = created(api_client, user, other_bytes("c"))  # a 2nd invoice of the order
            assert second["order_id"] == order_id
            statuses += [
                export.status_code,
                api_client.post(
                    "/v1/feedback",
                    json={"invoice_id": invoice_id, "note": FEEDBACK_NOTE},
                    headers=auth_headers(user),
                ).status_code,
                api_client.patch(
                    f"/v1/orders/{order_id}",
                    json={"items": [{"id": str(item_id), "raw_name": CORRECTED_DISH}]},
                    headers=auth_headers(user),
                ).status_code,
                api_client.delete(
                    f"/v1/invoices/{second['invoice_id']}", headers=auth_headers(user)
                ).status_code,
                api_client.delete(f"/v1/orders/{order_id}", headers=auth_headers(user)).status_code,
            ]
            left_behind = merchants_named_only_by(stack, [user.id])
            statuses.append(delete_me(api_client, user).status_code)
    finally:
        delete_merchants(stack, left_behind)
    logs = stream.getvalue()

    assert statuses[:5] == [200, 201, 200, 415, 401], statuses
    assert statuses[5:7] == [500, 500], statuses
    assert statuses[7:] == [200, 201, 200, 204, 204, 204], statuses
    assert logs.count("\n") > len(
        statuses
    )  # the requests were logged, so the checks mean something
    header_end = pdf.content.index(b"\n") + 1
    forbidden = forbidden_texts(stack, user) | {
        "pdf bytes": pdf.content[header_end : header_end + PDF_SAMPLE_BYTES].decode("latin-1"),
        "export email": export.json()["account"]["email"],
    }
    leaks = [label for label, text in forbidden.items() if text.casefold() in logs.casefold()]
    assert not leaks, leaks


def _raise_database_error(*_args: object, **_kwargs: object) -> None:
    raise psycopg.errors.UniqueViolation(DB_ERROR_TEXT)
