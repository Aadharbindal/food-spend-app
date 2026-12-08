"""``GET /v1/health``: liveness. Needs only the app version header, no auth."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

__all__ = ["router"]

router = APIRouter(tags=["health"])


class HealthOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]


@router.get("/health")
def health() -> HealthOut:
    return HealthOut(status="ok")
