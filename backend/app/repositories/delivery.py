"""Customer-owned delivery address persistence queries."""

from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.delivery import CustomerAddress, DeliveryZone, DeliveryZoneCoverage
from app.repositories.base import BaseRepository


class CustomerAddressRepository(BaseRepository[CustomerAddress]):
    """Address queries always require the owning customer identifier."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, CustomerAddress)

    def list_for_customer(
        self,
        *,
        user_id: int,
        offset: int = 0,
        limit: int = 20,
        is_default: bool | None = None,
    ) -> tuple[list[CustomerAddress], int]:
        """Return one customer's addresses and total count, never a cross-user page."""
        filters = [CustomerAddress.user_id == user_id]
        if is_default is not None:
            filters.append(CustomerAddress.is_default.is_(is_default))

        return self._filtered_page(
            *filters,
            offset=offset,
            limit=limit,
            order_by=(
                CustomerAddress.is_default.desc(),
                CustomerAddress.created_at.desc(),
                CustomerAddress.id.desc(),
            ),
        )

    def get_owned_by_id(self, *, user_id: int, address_id: int) -> CustomerAddress | None:
        """Fetch an address only when it belongs to the authenticated customer."""
        return self.session.scalar(self._owned_statement(user_id, address_id))

    @staticmethod
    def _owned_statement(user_id: int, address_id: int):
        return select(CustomerAddress).where(
            CustomerAddress.id == address_id, CustomerAddress.user_id == user_id
        )

    def count_for_customer(self, *, user_id: int) -> int:
        """Count saved addresses while the owning user row is locked by the service."""
        return int(
            self.session.scalar(
                select(func.count())
                .select_from(CustomerAddress)
                .where(CustomerAddress.user_id == user_id)
            )
            or 0
        )

    def get_owned_by_id_for_update(
        self, *, user_id: int, address_id: int
    ) -> CustomerAddress | None:
        """Acquire an address row lock and refresh fields for a safe partial update."""
        return self.session.scalar(
            self._owned_statement(user_id, address_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def clear_default_for_customer(self, *, user_id: int) -> None:
        """Clear an existing default before inserting a new one (partial unique index)."""
        self.session.execute(
            update(CustomerAddress)
            .where(CustomerAddress.user_id == user_id, CustomerAddress.is_default.is_(True))
            .values(is_default=False)
        )

    def get_newest_other_owned_for_update(
        self, *, user_id: int, excluded_address_id: int
    ) -> CustomerAddress | None:
        """Lock the deterministic successor when the current default is deleted.

        Address writes are serialized by the owning customer's users row. The
        newest remaining address wins; ID breaks equal creation-time ties.
        """
        statement = (
            select(CustomerAddress)
            .where(
                CustomerAddress.user_id == user_id,
                CustomerAddress.id != excluded_address_id,
            )
            .order_by(CustomerAddress.created_at.desc(), CustomerAddress.id.desc())
            .limit(1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self.session.scalar(statement)


class DeliveryZoneCoverageRepository(BaseRepository[DeliveryZoneCoverage]):
    """Read only ACTIVE coverage rules connected to ACTIVE delivery zones."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, DeliveryZoneCoverage)

    def list_active_for_city(
        self, *, city_key: str
    ) -> list[tuple[DeliveryZoneCoverage, DeliveryZone]]:
        statement = (
            select(DeliveryZoneCoverage, DeliveryZone)
            .join(DeliveryZone, DeliveryZone.id == DeliveryZoneCoverage.delivery_zone_id)
            .where(
                DeliveryZoneCoverage.city_key == city_key,
                DeliveryZoneCoverage.is_active.is_(True),
                DeliveryZone.is_active.is_(True),
            )
            .order_by(DeliveryZoneCoverage.id)
        )
        return list(self.session.execute(statement).all())

    def has_any_active_coverage(self) -> bool:
        statement = (
            select(DeliveryZoneCoverage.id)
            .join(DeliveryZone, DeliveryZone.id == DeliveryZoneCoverage.delivery_zone_id)
            .where(
                DeliveryZoneCoverage.is_active.is_(True),
                DeliveryZone.is_active.is_(True),
            )
            .limit(1)
        )
        return self.session.scalar(statement) is not None


class DeliveryZoneRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_for_management(self) -> list[tuple[DeliveryZone, int]]:
        active_coverage_count = (
            select(func.count(DeliveryZoneCoverage.id))
            .where(
                DeliveryZoneCoverage.delivery_zone_id == DeliveryZone.id,
                DeliveryZoneCoverage.is_active.is_(True),
            )
            .correlate(DeliveryZone)
            .scalar_subquery()
        )
        statement = select(
            DeliveryZone, active_coverage_count.label("active_coverage_count")
        ).order_by(DeliveryZone.name.asc(), DeliveryZone.id.asc())
        return [(row[0], int(row[1] or 0)) for row in self.session.execute(statement).all()]

    def get_active_by_id(self, zone_id: int) -> DeliveryZone | None:
        return self.session.scalar(
            select(DeliveryZone).where(
                DeliveryZone.id == zone_id,
                DeliveryZone.is_active.is_(True),
            )
        )

    def active_coverage_count(self, zone_id: int) -> int:
        return int(
            self.session.scalar(
                select(func.count(DeliveryZoneCoverage.id)).where(
                    DeliveryZoneCoverage.delivery_zone_id == zone_id,
                    DeliveryZoneCoverage.is_active.is_(True),
                )
            )
            or 0
        )

    def get_for_update(self, zone_id: int) -> DeliveryZone | None:
        return self.session.scalar(
            select(DeliveryZone)
            .where(DeliveryZone.id == zone_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
