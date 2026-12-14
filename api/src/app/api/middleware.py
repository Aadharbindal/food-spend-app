"""Request context: the request ID, one access log line per request and the 500 safety net.

A pure ASGI middleware (not ``BaseHTTPMiddleware``) so the request ID context variable it sets
is visible to the handlers and endpoints of the same request.
"""

from __future__ import annotations

import logging
import re
import time
import traceback
import uuid
from http import HTTPStatus
from pathlib import Path

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.errors import ERROR_STATUS, ApiErrorCode, error_response
from app.api.logging import request_id_var

__all__ = ["REQUEST_ID_HEADER", "RequestContextMiddleware"]

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"
# An inbound ID is reused only if it is short and plain, so it is safe to log and echo.
INBOUND_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{1,64}")


def _request_id(scope: Scope) -> str:
    inbound = Headers(scope=scope).get(REQUEST_ID_HEADER)
    if inbound is not None and INBOUND_REQUEST_ID.fullmatch(inbound):
        return inbound
    return str(uuid.uuid4())


def _stack_summary(exc: BaseException) -> list[str]:
    """Where the error happened (file name, line, function), without the exception's message.

    File names only: full paths would add the deployment's directory layout to every log line.
    """
    return [
        f"{Path(frame.filename).name}:{frame.lineno} {frame.name}"
        for frame in traceback.extract_tb(exc.__traceback__)
    ]


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _request_id(scope)
        token = request_id_var.set(request_id)
        started_at = time.perf_counter()
        status = HTTPStatus.INTERNAL_SERVER_ERROR
        response_started = False

        async def send_with_request_id(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception as exc:
            # The exception text can quote user data: log only its type and location.
            logger.error(
                "unhandled error",
                extra={"fields": {"error_type": type(exc).__name__, "stack": _stack_summary(exc)}},
            )
            if response_started:  # too late for an error body; let the server drop the response
                raise
            code = ApiErrorCode.INTERNAL_ERROR
            response = error_response(code, ERROR_STATUS[code])
            await response(scope, receive, send_with_request_id)
        finally:
            # Path only: the query string can hold anything the client sent.
            duration_ms = round((time.perf_counter() - started_at) * 1000, 1)
            fields = {
                "method": scope["method"],
                "path": scope["path"],
                "status": status,
                "duration_ms": duration_ms,
            }
            logger.info("request", extra={"fields": fields})
            request_id_var.reset(token)
