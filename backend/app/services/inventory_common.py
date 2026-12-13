"""Shared inventory validation, durable replay and stock-write staging."""

import hashlib
import json
import re
from decimal import Decimal
from typing import TypeVar

from pydantic import BaseModel

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import AppError, BusinessConflictError
from app.models.audit import AuditLog
from app.models.inventory import InventoryBatch, InventoryMovement, InventoryOperationRequest
from app.schemas.inventory_contracts import InventoryBatchRead, InventoryMovementRead

_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")


def validate_idempotency_key(key: str | None) -> str:
    if key is None or not _KEY.fullmatch(key):
        raise AppError(
            code="INVALID_IDEMPOTENCY_KEY",
            status_code=422,
            message=(
                "Idempotency-Key is required (8–128 ASCII letters, digits, '.', '_', ':' or '-')."
            ),
        )
    return key


def check_quantity_unit(quantity: Decimal, fractional: bool) -> None:
    if not fractional and quantity != quantity.to_integral_value():
        raise AppError(
            code="INVALID_STOCK_QUANTITY",
            status_code=422,
            message="This product variant only accepts whole-unit stock quantities.",
        )


_Result = TypeVar("_Result", bound=BaseModel)


def inventory_digest(content: dict[str, object]) -> str:
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def replay_stock(
    uow: SqlAlchemyUnitOfWork,
    actor_id: int,
    operation: str,
    key: str,
    digest: str,
    result_type: type[_Result],
) -> _Result | None:
    """Only call after locking the actor; replay never stages a write."""
    existing = uow.inventory_writes.get_operation(actor_id, operation, key)
    if existing is None:
        return None
    if existing.request_hash != digest:
        raise BusinessConflictError(
            "Idempotency-Key was already used for a different inventory request."
        )
    snapshot = result_type.model_validate(existing.response_data)
    uow.rollback()
    return snapshot.model_copy(update={"replayed": True})


def stage_stock_write(
    uow: SqlAlchemyUnitOfWork,
    batch: InventoryBatch,
    movement: InventoryMovement,
    *,
    actor_id: int,
    operation: str,
    key: str,
    digest: str,
    result_type: type[_Result],
    audit_action: str,
    before_data: dict | None,
    audit_details: dict,
    ip_address: str | None,
) -> _Result:
    """Stage movement, audit and durable result together; caller owns commit and rollback."""
    uow.inventory_writes.add_movement(movement)
    uow.flush()
    snapshot = result_type(
        batch=InventoryBatchRead.model_validate(batch),
        movement=InventoryMovementRead.model_validate(movement),
    )
    uow.audit_logs.add(
        AuditLog(
            actor_user_id=actor_id,
            entity_type="inventory_batch",
            entity_id=str(batch.id),
            action=audit_action,
            before_data=before_data,
            ip_address=ip_address,
            after_data={
                "variant_id": movement.variant_id,
                "batch_id": batch.id,
                "movement_id": movement.id,
                **audit_details,
            },
        )
    )
    uow.inventory_writes.add_operation(
        InventoryOperationRequest(
            actor_user_id=actor_id,
            operation_type=operation,
            idempotency_key=key,
            request_hash=digest,
            batch_id=batch.id,
            movement_id=movement.id,
            response_data=snapshot.model_dump(mode="json"),
        )
    )
    return snapshot
