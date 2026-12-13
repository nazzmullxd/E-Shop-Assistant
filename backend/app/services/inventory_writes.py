"""Inventory writes with consistent locking, ledger entries and idempotent retries."""

from __future__ import annotations

from decimal import Decimal

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import AppError, BusinessConflictError, ResourceNotFoundError, transaction_write
from app.models.audit import AuditLog
from app.models.inventory import InventoryBatch, InventoryMovement
from app.schemas.inventory_contracts import (
    BatchStatusChangeRequest,
    BatchStatusChangeResult,
    InventoryBatchRead,
    StockAdjustmentRequest,
    StockAdjustmentResult,
    StockReceiptRequest,
    StockReceiptResult,
)
from app.security.permissions import Permission
from app.services.authorization import authorized_actor
from app.services.inventory_common import (
    check_quantity_unit,
    inventory_digest,
    replay_stock,
    stage_stock_write,
    validate_idempotency_key,
)
from app.services.sessions import AuthenticatedPrincipal


def request_digest(variant_id: int, payload: StockReceiptRequest) -> str:
    return inventory_digest({"variant_id": variant_id, **payload.model_dump(mode="json")})


MAX_QUANTITY = Decimal("999999999.999")

_ALLOWED_TRANSITIONS = {
    "available": frozenset({"quarantined", "expired", "closed"}),
    "quarantined": frozenset({"available", "expired", "closed"}),
    "expired": frozenset({"closed"}),
    "closed": frozenset(),
}


def adjustment_digest(batch_id: int, payload: StockAdjustmentRequest) -> str:
    content = {"batch_id": batch_id, **payload.model_dump(mode="json")}
    # Equivalent decimal spellings are one logical request.
    content["quantity"] = str(payload.quantity.normalize())
    return inventory_digest(content)


class InventoryWriteService:
    def __init__(self, uow: SqlAlchemyUnitOfWork):
        self.uow = uow

    def _batch_with_variant(self, batch_id: int):
        repo = self.uow.inventory_writes
        variant_id = repo.find_batch_variant_id(batch_id)
        if variant_id is None:
            raise ResourceNotFoundError("Inventory batch")
        variant = repo.lock_variant(variant_id)
        if variant is None:
            raise ResourceNotFoundError("Product variant")
        batch = repo.lock_batch(batch_id)
        if batch is None or batch.variant_id != variant.id:
            raise BusinessConflictError("Inventory batch changed during the operation.")
        return variant, batch

    def _reserved(self, batch_id: int) -> Decimal:
        reserved = Decimal(str(self.uow.inventory_writes.active_reserved_quantity(batch_id)))
        if reserved < 0:
            raise BusinessConflictError("Inventory reservations are inconsistent.")
        return reserved

    def adjust(
        self,
        *,
        principal: AuthenticatedPrincipal,
        batch_id: int,
        payload: StockAdjustmentRequest,
        idempotency_key: str | None,
        ip_address: str | None = None,
    ) -> StockAdjustmentResult:
        key = validate_idempotency_key(idempotency_key)
        digest = adjustment_digest(batch_id, payload)
        with transaction_write(
            self.uow, "Inventory adjustment conflicts with a committed operation."
        ):
            actor = authorized_actor(self.uow, principal, Permission.INVENTORY_ADJUST, lock=True)
            repo = self.uow.inventory_writes
            replay = replay_stock(
                self.uow, actor.id, "stock_adjustment", key, digest, StockAdjustmentResult
            )
            if replay is not None:
                return replay

            variant, batch = self._batch_with_variant(batch_id)
            check_quantity_unit(payload.quantity, variant.allow_fractional_quantity)
            if not variant.is_active:
                raise BusinessConflictError(
                    "Inventory corrections require an active product variant."
                )
            if batch.status == "closed":
                raise BusinessConflictError("A closed batch cannot be adjusted.")
            if payload.movement_type == "adjustment_in" and batch.status != "available":
                raise BusinessConflictError("Positive corrections require an available batch.")

            today = repo.db_today()
            if payload.movement_type == "adjustment_in":
                if batch.expiry_date is not None and batch.expiry_date < today:
                    raise BusinessConflictError("Cannot add sellable stock to an expired batch.")
                if variant.product.requires_expiry_tracking and batch.expiry_date is None:
                    raise BusinessConflictError("Expiry-tracked stock must have an expiry date.")
            if payload.movement_type == "expiry_writeoff" and not (
                batch.status == "expired"
                or (batch.expiry_date is not None and batch.expiry_date < today)
            ):
                raise BusinessConflictError("An expiry write-off requires an expired lot.")

            reserved = self._reserved(batch.id)
            remaining = Decimal(batch.remaining_quantity)
            received = Decimal(batch.received_quantity)
            if remaining < reserved:
                raise BusinessConflictError(
                    "Batch reservations exceed physical stock; reconciliation required."
                )
            delta = payload.signed_delta
            updated_remaining = remaining + delta
            if delta < 0 and updated_remaining < reserved:
                raise BusinessConflictError("Cannot adjust stock held by active reservations.")
            updated_received = received + delta if delta > 0 else received
            if (
                updated_remaining < 0
                or updated_remaining > MAX_QUANTITY
                or updated_received > MAX_QUANTITY
            ):
                raise BusinessConflictError("Adjustment exceeds the allowed batch stock capacity.")

            batch.remaining_quantity = updated_remaining
            if delta > 0:
                # DB requires remaining <= received; receipt history remains in ledger.
                batch.received_quantity = updated_received
            movement = InventoryMovement(
                variant_id=variant.id,
                batch_id=batch.id,
                movement_type=payload.movement_type,
                quantity_delta=delta,
                quantity_after=updated_remaining,
                reason=payload.reason,
                actor_user_id=actor.id,
            )
            snapshot = stage_stock_write(
                self.uow,
                batch,
                movement,
                actor_id=actor.id,
                operation="stock_adjustment",
                key=key,
                digest=digest,
                result_type=StockAdjustmentResult,
                audit_action="inventory.batch.adjusted",
                before_data={"status": batch.status},
                audit_details={"movement_type": payload.movement_type},
                ip_address=ip_address,
            )
            self.uow.commit()
            return snapshot

    def change_status(
        self,
        *,
        principal: AuthenticatedPrincipal,
        batch_id: int,
        payload: BatchStatusChangeRequest,
        ip_address: str | None = None,
    ) -> BatchStatusChangeResult:
        with transaction_write(
            self.uow, "Inventory batch status change conflicts with existing data."
        ):
            actor = authorized_actor(
                self.uow, principal, Permission.INVENTORY_BATCHES_MANAGE, lock=True
            )
            variant, batch = self._batch_with_variant(batch_id)
            if not variant.is_active:
                raise BusinessConflictError(
                    "Batch status management requires an active product variant."
                )
            current = batch.status
            if current == payload.status:
                snapshot = BatchStatusChangeResult(
                    batch=InventoryBatchRead.model_validate(batch),
                    changed=False,
                )
                self.uow.rollback()  # no audit, no writes for an identical status
                return snapshot
            if payload.status not in _ALLOWED_TRANSITIONS.get(current, frozenset()):
                raise BusinessConflictError(
                    "This inventory batch status transition is not permitted."
                )
            if self._reserved(batch.id) != 0:
                raise BusinessConflictError(
                    "Resolve active batch reservations before changing status."
                )
            today = self.uow.inventory_writes.db_today()
            if payload.status == "available":
                if batch.expiry_date is not None and batch.expiry_date < today:
                    raise BusinessConflictError("An expired batch cannot become available.")
                if variant.product.requires_expiry_tracking and batch.expiry_date is None:
                    raise BusinessConflictError(
                        "Expiry-tracked stock requires a valid expiry date."
                    )
            if payload.status == "expired" and (
                batch.expiry_date is None or batch.expiry_date >= today
            ):
                raise BusinessConflictError(
                    "A batch may be marked expired only after its expiry date."
                )
            if payload.status == "closed" and Decimal(batch.remaining_quantity) != 0:
                raise BusinessConflictError("Write off remaining stock before closing a batch.")
            batch.status = payload.status
            snapshot = BatchStatusChangeResult(
                batch=InventoryBatchRead.model_validate(batch),
                changed=True,
            )
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=actor.id,
                    entity_type="inventory_batch",
                    entity_id=str(batch.id),
                    action="inventory.batch.status_changed",
                    before_data={"status": current},
                    after_data={"status": payload.status, "reason": payload.reason},
                    ip_address=ip_address,
                )
            )
            self.uow.commit()
            return snapshot

    def receive(
        self,
        *,
        principal: AuthenticatedPrincipal,
        variant_id: int,
        payload: StockReceiptRequest,
        idempotency_key: str | None,
        ip_address: str | None = None,
    ) -> StockReceiptResult:
        key = validate_idempotency_key(idempotency_key)
        digest = request_digest(variant_id, payload)
        with transaction_write(
            self.uow, "Inventory receipt conflicts with a committed batch or operation."
        ):
            # Also serializes retries from the same actor. A concurrent request
            # with the same actor+key cannot race the idempotency lookup.
            actor = authorized_actor(
                self.uow, principal, Permission.INVENTORY_BATCHES_MANAGE, lock=True
            )
            actor_id = actor.id

            replay = replay_stock(
                self.uow, actor_id, "stock_receipt", key, digest, StockReceiptResult
            )
            if replay is not None:
                return replay

            variant = self.uow.inventory_writes.lock_variant(variant_id)
            if variant is None:
                raise ResourceNotFoundError("Product variant")
            if not variant.is_active:
                raise BusinessConflictError(
                    "Cannot receive inventory into an inactive product variant."
                )
            check_quantity_unit(payload.quantity, variant.allow_fractional_quantity)
            # Lookup must happen in same session as the variant row lock.
            if (
                variant.product.requires_expiry_tracking
                and payload.status == "available"
                and payload.expiry_date is None
            ):
                raise AppError(
                    code="EXPIRY_REQUIRED",
                    status_code=422,
                    message="Available stock for this product requires an expiry date.",
                )
            business_today = self.uow.inventory_writes.db_today()
            if (
                payload.status == "available"
                and payload.expiry_date is not None
                and payload.expiry_date < business_today
            ):
                raise BusinessConflictError("An expired lot cannot be received as available stock.")
            if (
                payload.batch_code is not None
                and self.uow.inventory_writes.get_conflicting_batch_code(
                    variant_id, payload.batch_code
                )
                is not None
            ):
                raise BusinessConflictError("Batch code already exists for this product variant.")

            batch = InventoryBatch(
                variant_id=variant_id,
                batch_code=payload.batch_code,
                received_quantity=payload.quantity,
                remaining_quantity=payload.quantity,
                expiry_date=payload.expiry_date,
                status=payload.status,
                supplier_reference=payload.supplier_reference,
                created_by=actor_id,
            )
            self.uow.inventory_writes.add_batch(batch)
            self.uow.flush()
            movement = InventoryMovement(
                variant_id=variant_id,
                batch_id=batch.id,
                movement_type="receipt",
                quantity_delta=payload.quantity,
                quantity_after=payload.quantity,
                actor_user_id=actor_id,
            )
            snapshot = stage_stock_write(
                self.uow,
                batch,
                movement,
                actor_id=actor_id,
                operation="stock_receipt",
                key=key,
                digest=digest,
                result_type=StockReceiptResult,
                audit_action="inventory.batch.received",
                before_data=None,
                audit_details={"status": batch.status},
                ip_address=ip_address,
            )
            self.uow.commit()
            return snapshot
