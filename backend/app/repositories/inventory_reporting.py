"""Read-only, bounded inventory reporting queries.

Reporting never locks, modifies, repairs, flushes, or commits stock. The live
PostgreSQL availability view is authoritative for *display*, not for checkout.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import (
    Date,
    Integer,
    Numeric,
    and_,
    case,
    cast,
    func,
    literal,
    null,
    or_,
    select,
    union_all,
)
from sqlalchemy.orm import Session

from app.models.catalog import Product, ProductVariant
from app.models.inventory import InventoryBatch, InventoryMovement, InventoryReservation
from app.models.views import VariantInventoryAvailability as Availability


class InventoryReportingRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def variant(self, variant_id: int):
        return self.session.get(ProductVariant, variant_id)

    def batch(self, batch_id: int):
        return self.session.get(InventoryBatch, batch_id)

    def availability(self, variant_id: int):
        return self.session.get(Availability, variant_id)

    def db_today(self) -> date:
        return self.session.scalar(select(func.current_date()))

    @staticmethod
    def _page(statement, session, page: int, per_page: int, *, order_by):
        subq = statement.subquery()
        total = session.scalar(select(func.count()).select_from(subq)) or 0
        rows = (
            session.execute(
                select(subq).order_by(*order_by(subq)).limit(per_page).offset((page - 1) * per_page)
            )
            .mappings()
            .all()
        )
        return [dict(row) for row in rows], total

    def _model_page(self, model, conditions, page: int, per_page: int, *order_by):
        total = self.session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0
        items = self.session.scalars(
            select(model)
            .where(*conditions)
            .order_by(*order_by)
            .limit(per_page)
            .offset((page - 1) * per_page)
        ).all()
        return list(items), total

    def batches(
        self,
        *,
        variant_id: int,
        page: int,
        per_page: int,
        status: str | None = None,
        expiring_before: date | None = None,
    ):
        conditions = [InventoryBatch.variant_id == variant_id]
        if status is not None:
            conditions.append(InventoryBatch.status == status)
        if expiring_before is not None:
            conditions += [
                InventoryBatch.expiry_date.is_not(None),
                InventoryBatch.expiry_date <= expiring_before,
            ]
        return self._model_page(
            InventoryBatch,
            conditions,
            page,
            per_page,
            InventoryBatch.received_at.desc(),
            InventoryBatch.id.desc(),
        )

    def movements(
        self,
        *,
        page: int,
        per_page: int,
        variant_id: int | None,
        batch_id: int | None,
        from_date: date | None,
        to_date: date | None,
        movement_type: str | None = None,
    ):
        conditions = []
        if variant_id is not None:
            conditions.append(InventoryMovement.variant_id == variant_id)
        if batch_id is not None:
            conditions.append(InventoryMovement.batch_id == batch_id)
        if movement_type is not None:
            conditions.append(InventoryMovement.movement_type == movement_type)
        if from_date is not None:
            conditions.append(
                InventoryMovement.created_at >= datetime.combine(from_date, time.min, tzinfo=UTC)
            )
        if to_date is not None:
            if to_date == date.max:
                conditions.append(InventoryMovement.created_at <= datetime.max.replace(tzinfo=UTC))
            else:
                conditions.append(
                    InventoryMovement.created_at
                    < datetime.combine(to_date + timedelta(days=1), time.min, tzinfo=UTC)
                )
        return self._model_page(
            InventoryMovement,
            conditions,
            page,
            per_page,
            InventoryMovement.created_at.desc(),
            InventoryMovement.id.desc(),
        )

    def alerts(
        self,
        *,
        page: int,
        per_page: int,
        days_ahead: int,
        kind: str | None = None,
        variant_id: int | None = None,
    ):
        today = self.db_today()
        number = Numeric(12, 3)
        no_batch = cast(null(), Integer)
        no_expiry = cast(null(), Date)
        no_threshold = cast(null(), number)
        # Only published, active variants produce low-stock prompts. A zero
        # reorder level still correctly flags zero available units.
        low = (
            select(
                literal("low_stock").label("kind"),
                ProductVariant.id.label("variant_id"),
                no_batch.label("batch_id"),
                Availability.available_quantity.label("quantity"),
                no_expiry.label("expiry_date"),
                ProductVariant.reorder_level.label("reorder_level"),
            )
            .join(Availability, Availability.variant_id == ProductVariant.id)
            .join(
                Product,
                Product.id == ProductVariant.product_id,
            )
            .where(
                Product.is_active.is_(True),
                ProductVariant.is_active.is_(True),
                Availability.available_quantity <= ProductVariant.reorder_level,
            )
        )

        def batch_alert(name: str, *conds):
            return select(
                literal(name).label("kind"),
                InventoryBatch.variant_id.label("variant_id"),
                InventoryBatch.id.label("batch_id"),
                InventoryBatch.remaining_quantity.label("quantity"),
                InventoryBatch.expiry_date.label("expiry_date"),
                no_threshold.label("reorder_level"),
            ).where(InventoryBatch.remaining_quantity > 0, *conds)

        statements = {
            "low_stock": low,
            "expiring": batch_alert(
                "expiring",
                InventoryBatch.status == "available",
                InventoryBatch.expiry_date >= today,
                InventoryBatch.expiry_date <= today + timedelta(days=days_ahead),
            ),
            "expired": batch_alert(
                "expired",
                or_(
                    InventoryBatch.status == "expired",
                    and_(InventoryBatch.status == "available", InventoryBatch.expiry_date < today),
                ),
            ),
            "quarantined": batch_alert("quarantined", InventoryBatch.status == "quarantined"),
        }
        chosen = [statements[kind]] if kind is not None else list(statements.values())
        if variant_id is not None:
            chosen = [q.where(q.selected_columns.variant_id == variant_id) for q in chosen]
        return self._page(
            union_all(*chosen) if len(chosen) > 1 else chosen[0],
            self.session,
            page,
            per_page,
            order_by=lambda q: (q.c.kind, q.c.variant_id, q.c.batch_id),
        )

    def reconciliation(self, *, page: int, per_page: int, variant_id: int | None = None):
        """Diagnostic-only: compare physical stock with last ledger snapshot,
        detect unbacked reserved quantities and invalid active/closed lots.

        'No movement' may represent legacy imports; never silently repair it.
        Includes expired-but-unclosed reservations in hold totals to align with
        stock writers (the customer availability view intentionally excludes them).
        """
        today = self.db_today()
        latest = select(
            InventoryMovement.batch_id.label("batch_id"),
            InventoryMovement.quantity_after.label("last_quantity_after"),
            func.row_number()
            .over(
                partition_by=InventoryMovement.batch_id,
                order_by=(InventoryMovement.created_at.desc(), InventoryMovement.id.desc()),
            )
            .label("rnum"),
        ).subquery()
        last = (
            select(latest.c.batch_id, latest.c.last_quantity_after)
            .where(latest.c.rnum == 1)
            .subquery()
        )
        holds = (
            select(
                InventoryReservation.batch_id.label("batch_id"),
                func.sum(InventoryReservation.reserved_quantity).label("reserved_quantity"),
                func.sum(
                    case(
                        (
                            InventoryReservation.expires_at <= func.now(),
                            InventoryReservation.reserved_quantity,
                        ),
                        else_=Decimal("0"),
                    )
                ).label("stale_reserved_quantity"),
            )
            .where(InventoryReservation.status == "reserved")
            .group_by(InventoryReservation.batch_id)
            .subquery()
        )
        held = func.coalesce(holds.c.reserved_quantity, Decimal("0"))
        stale = func.coalesce(holds.c.stale_reserved_quantity, Decimal("0"))
        issue = or_(
            last.c.batch_id.is_(None),
            last.c.last_quantity_after != InventoryBatch.remaining_quantity,
            held > InventoryBatch.remaining_quantity,
            stale > 0,
            and_(InventoryBatch.status == "closed", InventoryBatch.remaining_quantity > 0),
            and_(InventoryBatch.status == "available", InventoryBatch.expiry_date < today),
        )
        cols = [
            InventoryBatch.id.label("batch_id"),
            InventoryBatch.variant_id,
            InventoryBatch.status,
            InventoryBatch.expiry_date,
            InventoryBatch.remaining_quantity,
            last.c.last_quantity_after,
            held.label("reserved_quantity"),
            stale.label("stale_reserved_quantity"),
        ]
        base = (
            select(*cols)
            .outerjoin(last, last.c.batch_id == InventoryBatch.id)
            .outerjoin(holds, holds.c.batch_id == InventoryBatch.id)
            .where(issue)
        )
        if variant_id is not None:
            base = base.where(InventoryBatch.variant_id == variant_id)
        return self._page(
            base, self.session, page, per_page, order_by=lambda q: (q.c.variant_id, q.c.batch_id)
        )
