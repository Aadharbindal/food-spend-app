"""The API error model: one JSON shape, stable codes and fixed messages that never echo input.

Body: ``{"error": {"code": "<ApiErrorCode>", "message": "<SAFE_MESSAGES[code]>",
"request_id": "<id>"}}``. The app maps codes to its own copy; the message is a fallback.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from enum import StrEnum
from http import HTTPStatus
from types import MappingProxyType
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config.logging import request_id_var
from app.db.profiles import Tombstoned
from app.parsers.pipeline import ErrorCode

__all__ = [
    "ERROR_RESPONSES",
    "ERROR_STATUS",
    "SAFE_MESSAGES",
    "ApiError",
    "ApiErrorCode",
    "ErrorResponse",
    "error_body",
    "error_for",
    "error_responses",
    "error_response",
    "install_error_handlers",
    "rate_limited",
    "unauthorized",
]

logger = logging.getLogger(__name__)


class ApiErrorCode(StrEnum):
    """Every code the API returns. The strings are part of the public contract."""

    # The parser's codes, by reference, so the two enums cannot drift apart.
    NOT_SUPPORTED_INVOICE = ErrorCode.NOT_SUPPORTED_INVOICE.value
    UNSUPPORTED_INVOICE_TYPE = ErrorCode.UNSUPPORTED_INVOICE_TYPE.value
    IMAGE_PDF_UNSUPPORTED = ErrorCode.IMAGE_PDF_UNSUPPORTED.value
    PDF_UNPROCESSABLE = ErrorCode.PDF_UNPROCESSABLE.value
    PASSWORD_PROTECTED_PDF = ErrorCode.PASSWORD_PROTECTED_PDF.value
    FILE_TOO_LARGE = ErrorCode.FILE_TOO_LARGE.value
    TOO_MANY_PAGES = ErrorCode.TOO_MANY_PAGES.value
    # API-only codes.
    UNAUTHORIZED = "unauthorized"
    CONSENT_REQUIRED = "consent_required"
    APP_UPDATE_REQUIRED = "app_update_required"
    RATE_LIMITED = "rate_limited"
    NOT_A_PDF = "not_a_pdf"
    UPLOAD_IN_PROGRESS = "upload_in_progress"
    VALIDATION_ERROR = "validation_error"
    NOT_FOUND = "not_found"
    INTERNAL_ERROR = "internal_error"
    PDF_NOT_AVAILABLE = "pdf_not_available"
    REAUTH_REQUIRED = "reauth_required"
    INVOICE_PROCESSING = "invoice_processing"
    TRY_LATER = "try_later"


SAFE_MESSAGES: dict[ApiErrorCode, str] = {
    ApiErrorCode.NOT_SUPPORTED_INVOICE: "This file is not a supported invoice.",
    ApiErrorCode.UNSUPPORTED_INVOICE_TYPE: "This type of invoice is not supported yet.",
    ApiErrorCode.IMAGE_PDF_UNSUPPORTED: "Scanned or image-only PDFs are not supported.",
    ApiErrorCode.PDF_UNPROCESSABLE: "The PDF could not be processed.",
    ApiErrorCode.PASSWORD_PROTECTED_PDF: "Password-protected PDFs are not supported.",
    ApiErrorCode.FILE_TOO_LARGE: "The file is too large.",
    ApiErrorCode.TOO_MANY_PAGES: "The PDF has too many pages.",
    ApiErrorCode.UNAUTHORIZED: "Sign in again to continue.",
    ApiErrorCode.CONSENT_REQUIRED: "Accept the current privacy notice to continue.",
    ApiErrorCode.APP_UPDATE_REQUIRED: "Update the app to continue.",
    ApiErrorCode.RATE_LIMITED: "Too many requests. Try again later.",
    ApiErrorCode.NOT_A_PDF: "The file is not a PDF.",
    ApiErrorCode.UPLOAD_IN_PROGRESS: "This file is already being uploaded. Try again shortly.",
    ApiErrorCode.VALIDATION_ERROR: "The request is not valid.",
    ApiErrorCode.NOT_FOUND: "Not found.",
    ApiErrorCode.INTERNAL_ERROR: "Something went wrong. Try again.",
    ApiErrorCode.PDF_NOT_AVAILABLE: "The PDF of this invoice is no longer kept.",
    ApiErrorCode.REAUTH_REQUIRED: "Sign in again to confirm it is you.",
    ApiErrorCode.INVOICE_PROCESSING: "This invoice is still being processed. Try again shortly.",
    ApiErrorCode.TRY_LATER: "Not possible right now. Try again later.",
}


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: ApiErrorCode
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail


# Every code the API answers with as an HTTP error: its status and what the OpenAPI document
# says it means. The parser's codes are not here: they are ``error_code`` values in a 2xx body.
_HTTP_ERRORS: dict[ApiErrorCode, tuple[HTTPStatus, str]] = {
    ApiErrorCode.UNAUTHORIZED: (HTTPStatus.UNAUTHORIZED, "No valid access token"),
    ApiErrorCode.CONSENT_REQUIRED: (
        HTTPStatus.FORBIDDEN,
        "The current privacy notice has not been accepted",
    ),
    ApiErrorCode.REAUTH_REQUIRED: (
        HTTPStatus.FORBIDDEN,
        "The last sign-in is not recent enough for this action",
    ),
    ApiErrorCode.TRY_LATER: (
        HTTPStatus.SERVICE_UNAVAILABLE,
        "An email cannot be taken now; the sender may try again",
    ),
    ApiErrorCode.NOT_FOUND: (HTTPStatus.NOT_FOUND, "No such resource for this user"),
    ApiErrorCode.UPLOAD_IN_PROGRESS: (
        HTTPStatus.CONFLICT,
        "The same file is being uploaded by another request",
    ),
    ApiErrorCode.PDF_NOT_AVAILABLE: (HTTPStatus.CONFLICT, "The invoice's PDF is no longer kept"),
    ApiErrorCode.INVOICE_PROCESSING: (
        HTTPStatus.CONFLICT,
        "The invoice is being processed or changed meanwhile; try again",
    ),
    ApiErrorCode.FILE_TOO_LARGE: (
        HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
        "The file is larger than 5 MiB",
    ),
    ApiErrorCode.NOT_A_PDF: (HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "The file is not a PDF"),
    ApiErrorCode.VALIDATION_ERROR: (HTTPStatus.UNPROCESSABLE_ENTITY, "The request is not valid"),
    ApiErrorCode.APP_UPDATE_REQUIRED: (
        HTTPStatus.UPGRADE_REQUIRED,
        "The app is too old or sent no version",
    ),
    ApiErrorCode.RATE_LIMITED: (
        HTTPStatus.TOO_MANY_REQUESTS,
        "Too many requests; see `Retry-After`",
    ),
    ApiErrorCode.INTERNAL_ERROR: (HTTPStatus.INTERNAL_SERVER_ERROR, "Unexpected error"),
}

# The HTTP status each error code is answered with.
ERROR_STATUS: Mapping[ApiErrorCode, HTTPStatus] = MappingProxyType(
    {code: status for code, (status, _) in _HTTP_ERRORS.items()}
)


def error_responses(*codes: ApiErrorCode) -> dict[int | str, dict[str, Any]]:
    """The ``responses`` entry documenting these error codes with the error body: one entry per
    status, whose description names every code given for it. A route that can refuse a token can
    also limit refused tokens, so ``UNAUTHORIZED`` brings ``RATE_LIMITED`` with it."""
    descriptions: dict[int | str, list[str]] = {}
    limited = (ApiErrorCode.RATE_LIMITED,) if ApiErrorCode.UNAUTHORIZED in codes else ()
    for code in dict.fromkeys((*codes, *limited)):
        status, meaning = _HTTP_ERRORS[code]
        descriptions.setdefault(status, []).append(f"{meaning} (`{code.value}`).")
    return {
        status: {"model": ErrorResponse, "description": " ".join(lines)}
        for status, lines in descriptions.items()
    }


# Documented on every /v1 route; also replaces FastAPI's default 422 schema.
ERROR_RESPONSES = error_responses(ApiErrorCode.VALIDATION_ERROR, ApiErrorCode.INTERNAL_ERROR)


class ApiError(Exception):
    """Raise anywhere in a request to answer with this code, status and optional headers."""

    def __init__(
        self, code: ApiErrorCode, status: int, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(code.value)
        self.code = code
        self.status = status
        self.headers = headers


def error_for(code: ApiErrorCode, headers: dict[str, str] | None = None) -> ApiError:
    """``code`` with the status ``ERROR_STATUS`` gives it (so the two cannot drift apart), and
    optional response headers."""
    return ApiError(code, ERROR_STATUS[code], headers)


def rate_limited(retry_after_seconds: int) -> ApiError:
    """429 ``rate_limited``, with ``Retry-After`` saying how many seconds to wait."""
    return error_for(ApiErrorCode.RATE_LIMITED, {"Retry-After": str(retry_after_seconds)})


def unauthorized() -> ApiError:
    """401 ``unauthorized``, asking for a bearer token: no valid token, or the account is being
    deleted (tombstoned)."""
    return error_for(ApiErrorCode.UNAUTHORIZED, {"WWW-Authenticate": "Bearer"})


def error_body(code: ApiErrorCode, request_id: str) -> dict[str, Any]:
    detail = ErrorDetail(code=code, message=SAFE_MESSAGES[code], request_id=request_id)
    return ErrorResponse(error=detail).model_dump(mode="json")


def error_response(
    code: ApiErrorCode, status: int, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    """The error body for the current request (its ID comes from ``request_id_var``)."""
    return JSONResponse(error_body(code, request_id_var.get()), status, headers)


def _code_for_http_status(status: int) -> ApiErrorCode:
    """Framework errors (unknown path, wrong method, ...) mapped onto our codes.

    Only for errors the framework raises itself. Anything that has its own code (401
    unauthorized, 413 file_too_large, 429 rate_limited, ...) must be raised as ``ApiError``:
    a plain ``HTTPException`` with those statuses would come out as ``validation_error``.
    """
    if status in (404, 405):
        return ApiErrorCode.NOT_FOUND
    if status < 500:
        return ApiErrorCode.VALIDATION_ERROR
    return ApiErrorCode.INTERNAL_ERROR


def install_error_handlers(app: FastAPI) -> None:
    """Every handled error uses the error body. Unhandled exceptions are turned into 500
    ``internal_error`` by ``RequestContextMiddleware``, which also sets the request ID header."""

    @app.exception_handler(ApiError)
    async def api_error(_: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.code, exc.status, exc.headers)

    # A write's profile lock found the account being deleted after ``current_caller`` let the
    # request in: the same 401 ``current_caller`` gives a tombstoned caller (M2c-1 spec 7.3).
    @app.exception_handler(Tombstoned)
    async def tombstoned(_: Request, __: Tombstoned) -> JSONResponse:
        error = unauthorized()
        return error_response(error.code, error.status, error.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # The errors hold the rejected input, so only the request ID is logged.
        logger.info("request validation failed")
        code = ApiErrorCode.VALIDATION_ERROR
        return error_response(code, ERROR_STATUS[code])

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _code_for_http_status(exc.status_code)
        return error_response(code, exc.status_code, exc.headers)
