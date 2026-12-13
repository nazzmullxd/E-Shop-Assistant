"""Exact delivery coverage, authoritative pricing and manager configuration."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import BusinessConflictError, ResourceNotFoundError
from app.models.audit import AuditLog
from app.repositories.delivery import DeliveryZoneCoverageRepository
from app.security.permissions import Permission
from app.services.authorization import authorized_manager
from app.services.sessions import AuthenticatedPrincipal


def normalize_locality(value: str | None) -> str | None:
    """Produce a stable comparison key without broad/fuzzy place-name matching."""
    if value is None:
        return None
    normalized = " ".join(unicodedata.normalize("NFKC", value).split()).casefold()
    return normalized or None


def normalize_postal_code(value: str | None) -> str | None:
    """Postal keys are case-insensitive and ignore whitespace, not punctuation."""
    if value is None:
        return None
    normalized = "".join(unicodedata.normalize("NFKC", value).split()).upper()
    return normalized or None


@dataclass(frozen=True, slots=True)
class ServiceabilityResult:
    serviceable: bool
    reason: str
    zone_id: int | None = None
    zone_code: str | None = None
    zone_name: str | None = None


class DeliveryServiceabilityResolver:
    """Find the most specific matching active rule; reject cross-zone ambiguity.

    Only manually configured, active coverage rows authorize delivery.
    An area rule requires exact area equality, a postal rule exact postal
    equality, and city-only rules deliberately cover the entire named city.
    Scores: city=0, area=1, postal=1, area+postal=2. Two zones tied at the
    highest score fail closed; duplicate rules within a single zone do not.
    """

    def __init__(self, coverage: DeliveryZoneCoverageRepository) -> None:
        self.coverage = coverage

    def check(
        self, *, city: str, area: str | None, postal_code: str | None
    ) -> ServiceabilityResult:
        city_key = normalize_locality(city)
        area_key = normalize_locality(area)
        postal_key = normalize_postal_code(postal_code)
        if not city_key:
            raise ValueError("city must not be empty")

        eligible: list[tuple[int, int, str, str]] = []
        for rule, zone in self.coverage.list_active_for_city(city_key=city_key):
            if rule.area_key is not None and rule.area_key != area_key:
                continue
            if rule.postal_code_key is not None and rule.postal_code_key != postal_key:
                continue
            specificity = int(rule.area_key is not None) + int(rule.postal_code_key is not None)
            eligible.append((specificity, zone.id, zone.code, zone.name))

        if eligible:
            highest = max(item[0] for item in eligible)
            winners = {(item[1], item[2], item[3]) for item in eligible if item[0] == highest}
            if len(winners) != 1:
                return ServiceabilityResult(False, "AMBIGUOUS_COVERAGE")
            zone_id, zone_code, zone_name = next(iter(winners))
            return ServiceabilityResult(True, "SERVICEABLE", zone_id, zone_code, zone_name)

        if not self.coverage.has_any_active_coverage():
            return ServiceabilityResult(False, "COVERAGE_NOT_CONFIGURED")
        return ServiceabilityResult(False, "OUTSIDE_DELIVERY_AREA")


_CENTS = Decimal("0.01")
_MAX_MONEY = Decimal("9999999999.99")


class DeliveryZonePricing(Protocol):
    delivery_fee: Decimal
    minimum_order_amount: Decimal
    free_delivery_threshold: Decimal | None


@dataclass(frozen=True, slots=True)
class DeliveryPrice:
    subtotal_amount: Decimal
    delivery_fee: Decimal
    total_amount: Decimal
    minimum_order_amount: Decimal
    free_delivery_threshold: Decimal | None
    free_delivery_applied: bool
    meets_minimum_order: bool


def _money(value: Decimal | int | str, *, field: str) -> Decimal:
    try:
        amount = Decimal(value).quantize(_CENTS, rounding=ROUND_HALF_UP)
    except Exception as exc:  # pragma: no cover - defensive boundary for corrupt DB values
        raise BusinessConflictError(f"The configured {field} is invalid.") from exc
    if not amount.is_finite() or amount < 0 or amount > _MAX_MONEY:
        raise BusinessConflictError(f"The configured {field} is outside the supported range.")
    return amount


def calculate_delivery_price(*, subtotal: Decimal, zone: DeliveryZonePricing) -> DeliveryPrice:
    """Calculate a current quote; callers must persist the returned fee on the order.

    This helper intentionally does not decide whether the address is serviceable.
    Checkout must resolve and lock an active zone before calling it. Preview quotes
    are non-binding; checkout repeats the calculation while holding the zone lock.
    """
    subtotal_amount = _money(subtotal, field="subtotal")
    configured_fee = _money(zone.delivery_fee, field="delivery fee")
    minimum = _money(zone.minimum_order_amount, field="minimum order amount")
    threshold = (
        None
        if zone.free_delivery_threshold is None
        else _money(zone.free_delivery_threshold, field="free-delivery threshold")
    )
    free_applied = threshold is not None and subtotal_amount >= threshold
    fee = Decimal("0.00") if free_applied else configured_fee
    total = _money(subtotal_amount + fee, field="order total")
    return DeliveryPrice(
        subtotal_amount=subtotal_amount,
        delivery_fee=fee,
        total_amount=total,
        minimum_order_amount=minimum,
        free_delivery_threshold=threshold,
        free_delivery_applied=free_applied,
        meets_minimum_order=subtotal_amount >= minimum,
    )


class DeliveryConfigurationService:
    def __init__(self, *, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow

    def _actor(self, principal: AuthenticatedPrincipal, *, lock: bool):
        return authorized_manager(self.uow, principal, Permission.DELIVERY_MANAGE, lock=lock)

    @staticmethod
    def _snapshot(zone) -> dict[str, object]:
        return {
            "delivery_fee": str(zone.delivery_fee),
            "free_delivery_threshold": (
                str(zone.free_delivery_threshold)
                if zone.free_delivery_threshold is not None
                else None
            ),
            "minimum_order_amount": str(zone.minimum_order_amount),
            "is_active": zone.is_active,
        }

    def list_zones(self, *, principal: AuthenticatedPrincipal) -> list[tuple[object, int]]:
        self._actor(principal, lock=False)
        return self.uow.delivery_zones.list_for_management()

    def update_zone(
        self,
        *,
        principal: AuthenticatedPrincipal,
        zone_id: int,
        changes: dict[str, object],
    ):
        try:
            actor = self._actor(principal, lock=True)
            zone = self.uow.delivery_zones.get_for_update(zone_id)
            if zone is None:
                raise ResourceNotFoundError("Delivery zone")
            before = self._snapshot(zone)
            for field, value in changes.items():
                if field not in {
                    "delivery_fee",
                    "free_delivery_threshold",
                    "minimum_order_amount",
                    "is_active",
                }:
                    raise ValueError("Unsupported delivery-zone field.")
                if field == "free_delivery_threshold" and value is not None:
                    value = Decimal(value)
                elif field in {"delivery_fee", "minimum_order_amount"}:
                    value = Decimal(value)
                setattr(zone, field, value)
            zone.updated_at = datetime.now(UTC)
            after = self._snapshot(zone)
            if before == after:
                coverage_count = self.uow.delivery_zones.active_coverage_count(zone.id)
                self.uow.rollback()
                return zone, coverage_count
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=actor.id,
                    action="delivery.zone.pricing.updated",
                    entity_type="delivery_zone",
                    entity_id=str(zone.id),
                    before_data=before,
                    after_data=after,
                )
            )
            self.uow.flush()
            self.uow.commit()
            return zone, self.uow.delivery_zones.active_coverage_count(zone.id)
        except Exception:
            if not self.uow.committed:
                self.uow.rollback()
            raise
