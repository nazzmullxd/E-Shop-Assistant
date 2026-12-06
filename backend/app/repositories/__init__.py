"""Persistence repositories grouped by business domain."""

from app.repositories.catalog import CategoryRepository, ProductRepository
from app.repositories.delivery import CustomerAddressRepository, DeliveryZoneCoverageRepository, DeliveryZoneRepository
from app.repositories.identity import EmailVerificationTokenRepository, UserRepository, UserSessionRepository
from app.repositories.orders import OrderRepository

__all__ = [
    "CategoryRepository",
    "CustomerAddressRepository",
    "DeliveryZoneCoverageRepository",
    "DeliveryZoneRepository",
    "EmailVerificationTokenRepository",
    "OrderRepository",
    "ProductRepository",
    "UserRepository",
    "UserSessionRepository",
]
