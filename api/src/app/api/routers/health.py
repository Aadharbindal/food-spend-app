"""``GET /v1/health``: liveness. Needs only the app version header, no auth. It names
the release, for the deploy."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict

from app.api.state import settings_of
from app.config import RELEASE_HEADER

__all__ = ["router"]

router = APIRouter(tags=["health"])


class HealthOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]


@router.get("/health")
def health(request: Request, response: Response) -> HealthOut:
    if release := settings_of(request).release:
        response.headers[RELEASE_HEADER] = release
    return HealthOut(status="ok")
