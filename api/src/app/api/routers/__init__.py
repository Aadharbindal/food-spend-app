"""The /v1 routers. Every /v1 route sits behind the app version gate, except ``DELETE /v1/me``: a
user whose phone cannot take the update must still be able to delete their account, and
``POST /v1/inbound-email``, which is not called by the app."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.dependencies import require_app_version
from app.api.errors import ERROR_RESPONSES, ApiErrorCode, error_responses
from app.api.routers import consent, feedback, health, inbound, invoices, me, orders

__all__ = ["build_v1_router"]


def build_v1_router() -> APIRouter:
    gated = APIRouter(
        dependencies=[Depends(require_app_version)],
        responses=error_responses(ApiErrorCode.APP_UPDATE_REQUIRED),
    )
    for module in (health, consent, invoices, feedback, orders, me, inbound):
        gated.include_router(module.router)
    router = APIRouter(prefix="/v1", responses=ERROR_RESPONSES)
    router.include_router(gated)
    router.include_router(me.deletion_router)
    router.include_router(inbound.service_router)
    return router
