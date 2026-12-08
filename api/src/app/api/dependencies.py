"""FastAPI dependencies shared by the /v1 routers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Header, Request

from app.api.errors import ApiError, ApiErrorCode
from app.api.settings import settings_of
from app.api.version import parse_version

__all__ = ["require_app_version"]

UPGRADE_REQUIRED = 426


def require_app_version(
    request: Request,
    x_app_version: Annotated[
        str | None, Header(description="The app's version, MAJOR.MINOR.PATCH.")
    ] = None,
) -> None:
    """426 ``app_update_required`` unless ``X-App-Version`` is at least ``MIN_APP_VERSION``.

    The header is optional in the schema so that a missing one gets 426, not 422.
    """
    version = parse_version(x_app_version or "")
    # Settings validation guarantees the minimum parses; the fallback only satisfies typing.
    minimum = parse_version(settings_of(request).min_app_version) or (0, 0, 0)
    if version is None or version < minimum:
        raise ApiError(ApiErrorCode.APP_UPDATE_REQUIRED, UPGRADE_REQUIRED)
