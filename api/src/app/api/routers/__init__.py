"""The /v1 routers. Every /v1 route sits behind the app version gate."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.dependencies import require_app_version
from app.api.errors import ERROR_RESPONSES
from app.api.routers import consent, feedback, health, invoices, me, orders

__all__ = ["build_v1_router"]


def build_v1_router() -> APIRouter:
    router = APIRouter(
        prefix="/v1", dependencies=[Depends(require_app_version)], responses=ERROR_RESPONSES
    )
    router.include_router(health.router)
    router.include_router(consent.router)
    router.include_router(invoices.router)
    router.include_router(feedback.router)
    router.include_router(orders.router)
    router.include_router(me.router)
    return router
