"""Request IDs, the JSON log format and the redaction of personal data and credentials."""

import io
import json
import logging
import sys
import uuid
from collections.abc import Iterator

import anyio
import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send
from tests.api.support import CURRENT_VERSION

from app.api.middleware import RequestContextMiddleware
from app.config.logging import JsonFormatter, RedactingFilter, configure_logging, request_id_var

# Fake values only. The JWT is deliberately short so that secret scanners do not flag it.
SENSITIVE = [
    "someone@example.com",
    "9876543210",
    "+91 98765 43210",
    "eyJhbGciOiJFUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl",
    "Bearer abc.def-ghi",
    "sb_secret_abcDEF123",
]


def format_record(message: str, *args: object, fields: dict[str, object] | None = None) -> str:
    record = logging.LogRecord("app.test", logging.INFO, __file__, 1, message, args, None)
    if fields is not None:
        record.fields = fields
    assert RedactingFilter().filter(record)
    return JsonFormatter().format(record)


@pytest.mark.parametrize("value", SENSITIVE)
def test_redacting_filter_masks(value: str) -> None:
    assert value not in format_record("lookup for %s failed", value)
    assert value not in format_record("plain message", fields={"detail": value})
    assert value not in format_record(f"inline {value} in the message")


@pytest.mark.parametrize("value", SENSITIVE)
def test_redacting_filter_masks_nested_fields(value: str) -> None:
    fields: dict[str, object] = {
        "stack": [f"file.py:1 {value}"],
        "nested": {"inner": (value, 7), value: "as a key"},
        "count": 3,
    }
    output = format_record("plain message", fields=fields)
    assert value not in output
    assert json.loads(output)["count"] == 3


def test_redaction_keeps_ordinary_numbers() -> None:
    output = json.loads(format_record("took %d ms for 3 items", 1234567))
    assert output["message"] == "took 1234567 ms for 3 items"


def test_exception_text_is_never_formatted() -> None:
    try:
        raise ValueError("exception text 4f2a")
    except ValueError:
        record = logging.LogRecord(
            "app.test", logging.ERROR, __file__, 1, "failed", None, sys.exc_info()
        )
    assert RedactingFilter().filter(record)
    assert "exception text 4f2a" not in JsonFormatter().format(record)


def test_formatter_carries_request_id() -> None:
    token = request_id_var.set("req-123")
    try:
        output = json.loads(format_record("hello", fields={"status": 200}))
    finally:
        request_id_var.reset(token)
    assert output["request_id"] == "req-123"
    assert output["message"] == "hello"
    assert output["status"] == 200
    assert output["level"] == "INFO"


def test_fields_cannot_overwrite_the_standard_keys() -> None:
    output = json.loads(format_record("real", fields={"message": "fake", "request_id": "x"}))
    assert output["message"] == "real"
    assert output["request_id"] != "x"


def test_new_request_id_is_a_uuid(client: TestClient) -> None:
    response = client.get("/v1/health", headers=CURRENT_VERSION)
    uuid.UUID(response.headers["X-Request-ID"])


def test_good_inbound_request_id_is_echoed(client: TestClient) -> None:
    headers = {**CURRENT_VERSION, "X-Request-ID": "Abc-123-def"}
    assert client.get("/v1/health", headers=headers).headers["X-Request-ID"] == "Abc-123-def"


@pytest.mark.parametrize("bad", ["", "a" * 65, "has space", "semi;colon", "under_score", "é"])
def test_bad_inbound_request_id_is_replaced(client: TestClient, bad: str) -> None:
    headers = {**CURRENT_VERSION, "X-Request-ID": bad.encode("utf-8")}  # bytes: non-ASCII too
    returned = client.get("/v1/health", headers=headers).headers["X-Request-ID"]
    assert returned != bad
    uuid.UUID(returned)


def test_each_request_is_logged_once_with_its_id(
    client: TestClient, log_output: io.StringIO
) -> None:
    response = client.get("/v1/health?email=someone@example.com", headers=CURRENT_VERSION)
    lines = [json.loads(line) for line in log_output.getvalue().splitlines()]
    assert len(lines) == 1
    assert lines[0]["request_id"] == response.headers["X-Request-ID"]
    assert lines[0]["method"] == "GET"
    assert lines[0]["path"] == "/v1/health"
    assert lines[0]["status"] == 200
    assert "someone@example.com" not in log_output.getvalue()


def test_request_id_is_set_during_and_cleared_after_the_request() -> None:
    """Drives the middleware in this task's own context (TestClient would use another one)."""
    seen: list[str] = []

    async def endpoint(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(request_id_var.get())
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Message) -> None:
        pass

    async def one_request() -> str:
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/x",
            "headers": [(b"x-request-id", b"req-42")],
        }
        await RequestContextMiddleware(endpoint)(scope, receive, send)
        return request_id_var.get()

    after = anyio.run(one_request)
    assert seen == ["req-42"]
    assert after == "-"


def test_lifespan_events_pass_through(app: FastAPI) -> None:
    with TestClient(app) as client:  # entering runs the ASGI lifespan protocol
        assert client.get("/v1/health", headers=CURRENT_VERSION).status_code == 200


def test_error_after_the_response_started_is_not_masked(
    app: FastAPI, log_output: io.StringIO
) -> None:
    """Once headers are sent no error body can follow, so the error reaches the server."""

    def body() -> Iterator[bytes]:
        yield b"partial"
        raise RuntimeError("mid-stream failure")

    @app.get("/test/stream")
    def stream() -> StreamingResponse:
        return StreamingResponse(body())

    with pytest.raises(RuntimeError):
        TestClient(app).get("/test/stream")
    lines = [json.loads(line) for line in log_output.getvalue().splitlines()]
    assert [line["message"] for line in lines] == ["unhandled error", "request"]
    assert lines[0]["error_type"] == "RuntimeError"
    assert lines[1]["status"] == 200


@pytest.mark.parametrize("library", ["httpx", "httpcore"])
def test_http_client_libraries_log_warnings_only(library: str) -> None:
    configure_logging()
    # Its own level, so a root logger set to INFO or DEBUG cannot lower it.
    assert logging.getLogger(library).level == logging.WARNING


def test_httpx_does_not_log_request_urls_at_info(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """httpx logs every request's URL at INFO; Storage URLs hold user and invoice ids. Even
    with the root logger at INFO (a uvicorn log config, say) that line must not appear."""
    configure_logging()
    marker = uuid.uuid4().hex
    with caplog.at_level(logging.INFO):
        client.get(f"/v1/health?probe={marker}", headers=CURRENT_VERSION)
    assert marker not in caplog.text
