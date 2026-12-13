"""One error shape for every failure; messages are fixed and never echo input."""

import io
from http import HTTPStatus

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict
from tests.api.support import CURRENT_VERSION

from app.api.errors import (
    SAFE_MESSAGES,
    ApiError,
    ApiErrorCode,
    error_body,
    rate_limited,
    unauthorized,
)
from app.parsers.pipeline import ErrorCode

ECHO_MARKER = "user-typed-value-9x7"


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: int


def add_test_routes(app: FastAPI) -> None:
    @app.post("/test/validate")
    def validate(payload: Payload) -> dict[str, int]:
        return {"amount": payload.amount}

    @app.get("/test/crash")
    def crash() -> None:
        raise RuntimeError(f"database said: {ECHO_MARKER}")

    @app.get("/test/api-error")
    def api_error() -> None:
        raise ApiError(ApiErrorCode.RATE_LIMITED, 429, headers={"Retry-After": "60"})


@pytest.fixture
def test_client(app: FastAPI) -> TestClient:
    add_test_routes(app)
    return TestClient(app)


def assert_error(response_json: dict[str, object], code: ApiErrorCode, request_id: str) -> None:
    assert response_json == error_body(code, request_id)


def test_every_parser_error_code_is_an_api_error_code() -> None:
    assert {code.value for code in ErrorCode} <= {code.value for code in ApiErrorCode}


def test_every_code_has_a_safe_message() -> None:
    assert set(SAFE_MESSAGES) == set(ApiErrorCode)


def test_error_body_shape() -> None:
    assert error_body(ApiErrorCode.NOT_FOUND, "abc") == {
        "error": {
            "code": "not_found",
            "message": SAFE_MESSAGES[ApiErrorCode.NOT_FOUND],
            "request_id": "abc",
        }
    }


def test_api_error_uses_its_status_code_and_headers(test_client: TestClient) -> None:
    response = test_client.get("/test/api-error")
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"
    assert_error(response.json(), ApiErrorCode.RATE_LIMITED, response.headers["X-Request-ID"])


def test_unhandled_error_is_generic_500(test_client: TestClient, log_output: io.StringIO) -> None:
    response = test_client.get("/test/crash")
    assert response.status_code == 500
    assert_error(response.json(), ApiErrorCode.INTERNAL_ERROR, response.headers["X-Request-ID"])
    assert ECHO_MARKER not in response.text
    assert "RuntimeError" not in response.text


def test_unhandled_error_is_logged_with_request_id_only(
    test_client: TestClient, log_output: io.StringIO
) -> None:
    response = test_client.get("/test/crash")
    logged = log_output.getvalue()
    assert response.headers["X-Request-ID"] in logged
    assert "RuntimeError" in logged
    assert ECHO_MARKER not in logged


def test_validation_error_does_not_echo_input(
    test_client: TestClient, log_output: io.StringIO
) -> None:
    response = test_client.post("/test/validate", json={"amount": ECHO_MARKER})
    assert response.status_code == 422
    assert_error(response.json(), ApiErrorCode.VALIDATION_ERROR, response.headers["X-Request-ID"])
    assert ECHO_MARKER not in response.text
    assert ECHO_MARKER not in log_output.getvalue()
    assert response.headers["X-Request-ID"] in log_output.getvalue()


def test_unknown_field_is_a_validation_error(test_client: TestClient) -> None:
    response = test_client.post("/test/validate", json={"amount": 1, ECHO_MARKER: 1})
    assert response.status_code == 422
    assert ECHO_MARKER not in response.text


def test_unknown_path_is_not_found(client: TestClient) -> None:
    response = client.get("/v1/no-such-thing", headers=CURRENT_VERSION)
    assert response.status_code == 404
    assert_error(response.json(), ApiErrorCode.NOT_FOUND, response.headers["X-Request-ID"])


def test_wrong_method_is_not_found_and_keeps_allow(client: TestClient) -> None:
    response = client.delete("/v1/health", headers=CURRENT_VERSION)
    assert response.status_code == 405
    assert response.headers["Allow"] == "GET"
    assert_error(response.json(), ApiErrorCode.NOT_FOUND, response.headers["X-Request-ID"])


@pytest.mark.parametrize(
    ("status", "code"),
    [(400, ApiErrorCode.VALIDATION_ERROR), (503, ApiErrorCode.INTERNAL_ERROR)],
)
def test_other_http_errors_keep_their_status(app: FastAPI, status: int, code: ApiErrorCode) -> None:
    @app.get("/test/http-error")
    def http_error() -> None:
        raise HTTPException(status_code=status, detail=ECHO_MARKER)

    response = TestClient(app).get("/test/http-error")
    assert response.status_code == status
    assert_error(response.json(), code, response.headers["X-Request-ID"])
    assert ECHO_MARKER not in response.text


def test_rate_limited_names_when_to_retry() -> None:
    error = rate_limited(42)
    assert (error.code, error.status, error.headers) == (
        ApiErrorCode.RATE_LIMITED,
        HTTPStatus.TOO_MANY_REQUESTS,
        {"Retry-After": "42"},
    )


def test_unauthorized_asks_for_a_bearer_token() -> None:
    error = unauthorized()
    assert (error.code, error.status, error.headers) == (
        ApiErrorCode.UNAUTHORIZED,
        HTTPStatus.UNAUTHORIZED,
        {"WWW-Authenticate": "Bearer"},
    )
