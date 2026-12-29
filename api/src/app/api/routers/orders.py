"""The caller's orders.

- ``PATCH /v1/orders/{order_id}``: the user corrects one of their orders (M2c-1 spec 7.4; the
  writer is ``app.db.corrections``). Only the fields present in the body change; every changed
  field writes one audit row. Rate bucket ``correction`` (60 per user per hour).
- ``DELETE /v1/orders/{order_id}``: the user deletes one of their orders with its invoices and
  their PDFs (M2c-1 spec 7.7; the writer is ``app.db.item_deletion``). Rate bucket
  ``item_delete`` (60 per user per hour); each deletion is an ``order_deleted`` security event.

Order contents are never logged or echoed in an error.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from http import HTTPStatus
from typing import Annotated, Self, TypeVar

from fastapi import APIRouter, Depends, Request
from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from app.api.auth import current_caller
from app.api.consent import require_consent
from app.api.dependencies import enforce_rate_limit, get_conn, no_store, release_conn
from app.api.errors import ApiErrorCode, error_for, error_responses
from app.api.models import PlainText
from app.api.state import clock_of, invoice_store_of, settings_of
from app.config.logging import request_id_var
from app.db.corrections import (
    CHARGE_FIELDS,
    ITEM_FIELDS,
    MAX_AMOUNT_PAISE,
    ORDER_FIELDS,
    InvalidCorrection,
    LineChange,
    OrderChanges,
    correct_order,
)
from app.db.errors import NotFound
from app.db.item_deletion import delete_order
from app.db.orders import read_order
from app.db.pool import Conn
from app.identity import Caller, subject_hash
from app.parsers.models import ChargeKind, LineKind
from app.storage import delete_blobs_best_effort

__all__ = ["MAX_LINES_PER_PATCH", "ChargePatch", "ItemPatch", "OrderOut", "OrderPatch", "router"]

router = APIRouter(tags=["orders"])

# Matches what the parser can read and what a client needs to show.
MERCHANT_NAME_MAX_CHARS = 200
ITEM_NAME_MAX_CHARS = 500
VARIANT_MAX_CHARS = 200
# Lines one correction may name, per list: well above any real invoice, and a bound on the work
# one request can ask for.
MAX_LINES_PER_PATCH = 500

_T = TypeVar("_T")


def _refuse_null(value: object) -> object:
    if value is None:
        raise ValueError("may be left out, but not null")
    return value


# A field that may be left out (it then keeps its value) but not set to null. The schema shows
# only the value's type: null is the "left out" marker, never a value a client sends.
Omittable = Annotated[_T | SkipJsonSchema[None], BeforeValidator(_refuse_null)]

Amount = Annotated[StrictInt, Field(ge=0, le=MAX_AMOUNT_PAISE)]


class _Patch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    def changed(self, names: tuple[str, ...]) -> dict[str, object]:
        """The fields among ``names`` that the body set (an explicit null included)."""
        return {name: getattr(self, name) for name in names if name in self.model_fields_set}


class ItemPatch(_Patch):
    id: uuid.UUID
    raw_name: Omittable[
        Annotated[PlainText, Field(min_length=1, max_length=ITEM_NAME_MAX_CHARS)]
    ] = None
    variant_raw: Annotated[PlainText, Field(max_length=VARIANT_MAX_CHARS)] | None = None
    quantity: Omittable[
        Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3, allow_inf_nan=False)]
    ] = None
    unit_price: Omittable[Amount] = None
    line_total: Omittable[Amount] = None
    is_veg: StrictBool | None = None


class ChargePatch(_Patch):
    # The kind is stored as its value, as the database column takes it.
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    id: uuid.UUID
    kind: Omittable[ChargeKind] = None
    amount: Omittable[Annotated[StrictInt, Field(ge=-MAX_AMOUNT_PAISE, le=MAX_AMOUNT_PAISE)]] = None


class OrderPatch(_Patch):
    ordered_at: Omittable[AwareDatetime] = Field(
        default=None,
        description="Its precision (date or minute) stays as the invoice printed it.",
    )
    merchant_name_raw: (
        Annotated[PlainText, Field(min_length=1, max_length=MERCHANT_NAME_MAX_CHARS)] | None
    ) = None
    items: list[ItemPatch] = Field(default_factory=list[ItemPatch], max_length=MAX_LINES_PER_PATCH)
    charges: list[ChargePatch] = Field(
        default_factory=list[ChargePatch], max_length=MAX_LINES_PER_PATCH
    )

    @model_validator(mode="after")
    def _each_line_once(self) -> Self:
        for lines in (self.items, self.charges):
            ids = [line.id for line in lines]
            if len(set(ids)) != len(ids):
                raise ValueError("each line may appear once")
        return self

    def to_changes(self) -> OrderChanges:
        return OrderChanges(
            order=self.changed(ORDER_FIELDS),
            items=[LineChange(item.id, item.changed(ITEM_FIELDS)) for item in self.items],
            charges=[
                LineChange(charge.id, charge.changed(CHARGE_FIELDS)) for charge in self.charges
            ],
        )


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class ItemOut(_Out):
    id: uuid.UUID
    line_no: int
    line_kind: LineKind
    parent_item_id: uuid.UUID | None
    raw_name: str
    variant_raw: str | None
    is_veg: bool | None
    quantity: Decimal
    quantity_unit: str | None
    unit_price: int
    line_total: int


class ChargeOut(_Out):
    id: uuid.UUID
    kind: ChargeKind
    label_raw: str
    amount: int
    tax_component: str | None
    tax_rate_bp: int | None
    taxed_charge_kind: str | None
    discount_funder: str | None


class OrderOut(_Out):
    id: uuid.UUID
    platform: str
    brand: str | None
    external_order_id: str
    merchant_name_raw: str | None
    ordered_at: datetime
    ordered_at_precision: str
    currency: str
    completeness: str
    item_total: int
    discount_total: int
    fee_total: int
    tax_total: int
    grand_total: int
    corrected_at: datetime | None = Field(description="When the user last corrected the order.")
    items: list[ItemOut]
    charges: list[ChargeOut]


@router.patch(
    "/orders/{order_id}",
    dependencies=[
        Depends(enforce_rate_limit("correction")),
        Depends(require_consent),
        Depends(no_store),
    ],
    responses=error_responses(
        ApiErrorCode.UNAUTHORIZED,
        ApiErrorCode.CONSENT_REQUIRED,
        ApiErrorCode.NOT_FOUND,
        ApiErrorCode.RATE_LIMITED,
    ),
)
def correct_my_order(
    order_id: uuid.UUID,
    body: OrderPatch,
    request: Request,
    caller: Annotated[Caller, Depends(current_caller)],
    # The request's one connection, shared with the rate limit and the consent check.
    conn: Annotated[Conn, Depends(get_conn)],
) -> OrderOut:
    """Corrects fields of one of the caller's orders and answers the corrected order. Only the
    fields present change; a field equal to its stored value writes nothing. Every item or
    charge ID must be one of this order's lines (`not_found` otherwise, and nothing changes).
    A value the stored data's rules refuse (a positive discount, totals below zero) is a
    `validation_error`, and nothing changes. The totals are recomputed from the lines."""
    try:
        correct_order(
            conn,
            user_id=caller.user_id,
            order_id=order_id,
            changes=body.to_changes(),
            now=clock_of(request)(),
        )
    except NotFound:
        raise error_for(ApiErrorCode.NOT_FOUND) from None
    except InvalidCorrection:
        raise error_for(ApiErrorCode.VALIDATION_ERROR) from None
    order = read_order(conn, caller, order_id)
    if order is None:  # deleted between the correction's commit and this read
        raise error_for(ApiErrorCode.NOT_FOUND)
    return OrderOut.model_validate(order)


@router.delete(
    "/orders/{order_id}",
    status_code=HTTPStatus.NO_CONTENT,
    response_description="The order and everything that belonged to it are deleted.",
    dependencies=[
        Depends(enforce_rate_limit("item_delete")),
        Depends(require_consent),
        Depends(no_store),
    ],
    responses=error_responses(
        ApiErrorCode.UNAUTHORIZED,
        ApiErrorCode.CONSENT_REQUIRED,
        ApiErrorCode.NOT_FOUND,
        ApiErrorCode.RATE_LIMITED,
    ),
)
def delete_my_order(
    order_id: uuid.UUID,
    request: Request,
    caller: Annotated[Caller, Depends(current_caller)],
    # The request's one connection, shared with the rate limit and the consent check.
    conn: Annotated[Conn, Depends(get_conn)],
) -> None:
    """Deletes one of the caller's orders with everything that belongs to it: its items and
    charges, its invoices, their stored PDFs, feedback reports and correction history. Uploading
    the same invoice again later makes a new order."""
    _, subject = subject_hash(settings_of(request), caller.email)
    try:
        paths = delete_order(
            conn,
            user_id=caller.user_id,
            order_id=order_id,
            subject=subject,
            request_id=request_id_var.get(),
        )
    except NotFound:
        raise error_for(ApiErrorCode.NOT_FOUND) from None
    # Committed: the rows are gone. Storage is slow next to the database, so the pooled
    # connection goes back before the blobs are deleted.
    release_conn(request)
    delete_blobs_best_effort(invoice_store_of(request), paths)
