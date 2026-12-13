"""Permission-checked, read-only inventory reporting and discrepancy detection."""

from __future__ import annotations

from datetime import date

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import ResourceNotFoundError
from app.repositories.inventory_reporting import InventoryReportingRepository
from app.security.permissions import Permission
from app.services.authorization import authorized_actor
from app.services.sessions import AuthenticatedPrincipal


class InventoryReportingService:
    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow
        self.repo = InventoryReportingRepository(uow.session)

    def _authorize(self, principal: AuthenticatedPrincipal, permission: Permission) -> None:
        authorized_actor(self.uow, principal, permission, lock=False)

    def _require_variant(self, variant_id: int) -> None:
        if self.repo.variant(variant_id) is None:
            raise ResourceNotFoundError("Product variant")

    def availability(self, principal: AuthenticatedPrincipal, variant_id: int):
        self._authorize(principal, Permission.INVENTORY_READ)
        self._require_variant(variant_id)
        record = self.repo.availability(variant_id)
        if record is None:
            # The PostgreSQL view covers every variant. A missing row reflects
            # schema deployment drift, not zero inventory; do not hide it.
            from app.errors import BusinessConflictError

            raise BusinessConflictError("Inventory availability projection is missing.")
        return record

    def batches(
        self,
        principal: AuthenticatedPrincipal,
        variant_id: int,
        *,
        page: int,
        per_page: int,
        status: str | None,
        expiring_before: date | None,
    ):
        self._authorize(principal, Permission.INVENTORY_READ)
        self._require_variant(variant_id)
        return self.repo.batches(
            variant_id=variant_id,
            page=page,
            per_page=per_page,
            status=status,
            expiring_before=expiring_before,
        )

    def batch(self, principal: AuthenticatedPrincipal, batch_id: int):
        self._authorize(principal, Permission.INVENTORY_READ)
        record = self.repo.batch(batch_id)
        if record is None:
            raise ResourceNotFoundError("Inventory batch")
        return record

    def movements(
        self,
        principal: AuthenticatedPrincipal,
        *,
        page: int,
        per_page: int,
        variant_id: int | None,
        batch_id: int | None,
        from_date: date | None,
        to_date: date | None,
        movement_type: str | None = None,
    ):
        self._authorize(principal, Permission.INVENTORY_LEDGER_READ)
        if from_date and to_date and from_date > to_date:
            from app.errors import AppError

            raise AppError(
                code="INVALID_DATE_RANGE",
                message="from_date must not exceed to_date.",
                status_code=422,
            )
        if variant_id is not None:
            self._require_variant(variant_id)
        if batch_id is not None and self.repo.batch(batch_id) is None:
            raise ResourceNotFoundError("Inventory batch")
        return self.repo.movements(
            page=page,
            per_page=per_page,
            variant_id=variant_id,
            batch_id=batch_id,
            from_date=from_date,
            to_date=to_date,
            movement_type=movement_type,
        )

    def alerts(
        self,
        principal: AuthenticatedPrincipal,
        *,
        page: int,
        per_page: int,
        days_ahead: int,
        kind: str | None,
        variant_id: int | None,
    ):
        self._authorize(principal, Permission.INVENTORY_READ)
        if variant_id is not None:
            self._require_variant(variant_id)
        return self.repo.alerts(
            page=page, per_page=per_page, days_ahead=days_ahead, kind=kind, variant_id=variant_id
        )

    def reconciliation(
        self, principal: AuthenticatedPrincipal, *, page: int, per_page: int, variant_id: int | None
    ):
        self._authorize(principal, Permission.INVENTORY_LEDGER_READ)
        if variant_id is not None:
            self._require_variant(variant_id)
        rows, total = self.repo.reconciliation(page=page, per_page=per_page, variant_id=variant_id)
        today = self.repo.db_today()
        output = []
        for row in rows:
            issues = []
            if row["last_quantity_after"] is None:
                issues.append("missing_ledger")
            elif row["last_quantity_after"] != row["remaining_quantity"]:
                issues.append("ledger_balance_mismatch")
            if row["reserved_quantity"] > row["remaining_quantity"]:
                issues.append("over_reserved")
            if row["stale_reserved_quantity"] > 0:
                issues.append("stale_reservation")
            if row["status"] == "closed" and row["remaining_quantity"] > 0:
                issues.append("closed_with_stock")
            if (
                row["status"] == "available"
                and row["expiry_date"] is not None
                and row["expiry_date"] < today
            ):
                issues.append("available_but_expired")
            output.append({**row, "issues": issues})
        return output, total
