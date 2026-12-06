"""FastAPI dependency providers for application services."""

from __future__ import annotations

from collections.abc import Generator
from datetime import timedelta

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.db.session import get_db, get_session_factory
from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.security.passwords import PasswordManager
from app.security.tokens import TokenService
from app.services.authentication import AuthenticationService, LoginService, RefreshService
from app.services.catalog import CatalogService
from app.services.catalog_admin import CategoryAdministrationService, ProductAdministrationService
from app.services.catalog_admin_media import ProductImageAdministrationService, VariantAdministrationService
from app.services.media_storage import LocalMediaStore
from app.services.inventory_writes import InventoryWriteService
from app.services.inventory_reporting import InventoryReportingService
from app.services.order_management import (
    CustomerOrderService,
    OrderManagementService,
    CODCheckoutService,
)
from app.services.customer_cart import CustomerCartService
from app.services.customer_addresses import CustomerAddressService
from app.services.delivery_serviceability import (
    DeliveryServiceabilityResolver,
    DeliveryConfigurationService,
)
from app.services.customer_profile import CustomerProfileService, CustomerEmailChangeService
from app.services.email_outbox import EmailOutboxService
from app.services.rate_limiting import RateLimitService
from app.services.registration import CustomerRegistrationService, PasswordRecoveryService
from app.services.sessions import SessionService
from app.services.staff_administration import StaffAdministrationService
from app.services.customer_assistant import CustomerAssistantService
from app.services.support import SupportService, KnowledgeManagementService
from app.services.management_assistant import ManagementAgentService


def get_unit_of_work(db: Session = Depends(get_db)) -> SqlAlchemyUnitOfWork:
    """Share the request session; only business services commit writes."""
    return SqlAlchemyUnitOfWork(db)


def get_support_service(uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work)) -> SupportService:
    return SupportService(uow)


def get_knowledge_management_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> KnowledgeManagementService:
    return KnowledgeManagementService(uow)


def get_management_agent_service(
    request: Request, uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> ManagementAgentService:
    return ManagementAgentService(uow=uow, settings=request.app.state.settings)


def get_inventory_reporting_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> InventoryReportingService:
    return InventoryReportingService(uow=uow)


def get_inventory_adjustment_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> InventoryWriteService:
    return InventoryWriteService(uow=uow)


def get_inventory_receiving_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> InventoryWriteService:
    return InventoryWriteService(uow=uow)


def get_product_image_administration_service(
    request: Request,
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> ProductImageAdministrationService:
    return ProductImageAdministrationService(
        uow=uow, storage=LocalMediaStore(request.app.state.settings.media_storage_root),
    )


def get_variant_administration_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> VariantAdministrationService:
    return VariantAdministrationService(uow=uow)


def get_product_administration_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> ProductAdministrationService:
    return ProductAdministrationService(uow=uow)


def get_category_administration_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> CategoryAdministrationService:
    return CategoryAdministrationService(uow=uow)


def get_catalog_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> CatalogService:
    return CatalogService(products=uow.products, categories=uow.categories)


def get_customer_assistant_service(
    request: Request,
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> CustomerAssistantService:
    settings = request.app.state.settings
    return CustomerAssistantService(uow=uow, catalog=get_catalog_service(uow), settings=settings)


def get_customer_cart_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> CustomerCartService:
    return CustomerCartService(uow=uow)


def get_cod_checkout_service(uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work)) -> CODCheckoutService:
    return CODCheckoutService(uow=uow)


def get_customer_order_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> CustomerOrderService:
    return CustomerOrderService(orders=uow.orders)


def get_order_management_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> OrderManagementService:
    return OrderManagementService(uow=uow)

def get_delivery_configuration_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> DeliveryConfigurationService:
    return DeliveryConfigurationService(uow=uow)


def get_customer_address_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> CustomerAddressService:
    return CustomerAddressService(
        addresses=uow.customer_addresses, users=uow.users, uow=uow,
        serviceability=DeliveryServiceabilityResolver(uow.delivery_zone_coverages),
    )


def get_customer_profile_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> CustomerProfileService:
    return CustomerProfileService(users=uow.users, uow=uow)


def get_customer_email_change_service(
    request: Request,
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> CustomerEmailChangeService:
    settings = request.app.state.settings
    return CustomerEmailChangeService(
        uow=uow,
        passwords=PasswordManager(
            allow_legacy_plaintext=settings.auth_allow_legacy_plaintext_passwords
        ),
        email_outbox=EmailOutboxService(settings),
        token_ttl=timedelta(minutes=settings.customer_email_change_token_minutes),
    )


def get_login_service(
    request: Request,
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> LoginService:
    """Build login orchestration with one shared request transaction."""
    settings = request.app.state.settings
    authentication = AuthenticationService(
        users=uow.users,
        passwords=PasswordManager(
            allow_legacy_plaintext=settings.auth_allow_legacy_plaintext_passwords
        ),
        commit=uow.commit,
    )
    return LoginService(
        uow=uow,
        authentication=authentication,
        tokens=TokenService(settings),
        require_verified_customer_email=settings.auth_require_verified_email,
    )


def get_refresh_service(
    request: Request,
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> RefreshService:
    """Provide refresh orchestration on the request-scoped Unit of Work."""
    return RefreshService(uow=uow, tokens=TokenService(request.app.state.settings))


def get_session_service(
    request: Request,
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> SessionService:
    """Provide persisted-session validation and revocation use cases."""
    return SessionService(uow=uow, tokens=TokenService(request.app.state.settings))


def get_customer_registration_service(
    request: Request,
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> CustomerRegistrationService:
    settings = request.app.state.settings
    return CustomerRegistrationService(
        uow=uow,
        passwords=PasswordManager(),
        verification_ttl=timedelta(hours=settings.email_verification_token_hours),
        email_outbox=EmailOutboxService(settings),
    )



def get_password_recovery_service(
    request: Request,
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> PasswordRecoveryService:
    settings = request.app.state.settings
    return PasswordRecoveryService(
        uow=uow,
        passwords=PasswordManager(),
        reset_ttl=timedelta(minutes=settings.password_reset_token_minutes),
        email_outbox=EmailOutboxService(settings),
    )


def get_staff_administration_service(
    request: Request,
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> StaffAdministrationService:
    settings = request.app.state.settings
    return StaffAdministrationService(
        uow=uow,
        passwords=PasswordManager(),
        invitation_ttl=timedelta(hours=settings.staff_invitation_token_hours),
        email_outbox=EmailOutboxService(settings),
    )


def get_rate_limit_service(request: Request) -> Generator[RateLimitService, None, None]:
    """Provide a dedicated limiter session only when the feature is enabled.

    Keeping the limiter session separate prevents its counter commit from
    committing or rolling back a business transaction. Local/test configurations
    with rate limiting disabled do not initialize a PostgreSQL driver/session.
    """
    settings = request.app.state.settings
    if not settings.rate_limit_enabled:
        yield RateLimitService(session=None, settings=settings)
        return

    session = get_session_factory()()
    try:
        yield RateLimitService(session=session, settings=settings)
    finally:
        session.close()
