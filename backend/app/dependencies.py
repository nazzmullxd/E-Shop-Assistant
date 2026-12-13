"""Request dependencies: transactions, configured services and persisted authorization."""

from __future__ import annotations

from collections.abc import Callable, Generator
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db.session import get_db, get_session_factory
from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import AuthenticationRequiredError
from app.security.passwords import PasswordManager
from app.security.permissions import (
    Permission,
    ensure_role_has_any_permission,
    ensure_role_has_permissions,
)
from app.security.tokens import TokenService
from app.services.authentication import LoginService, RefreshService
from app.services.catalog import CatalogService
from app.services.catalog_admin import CategoryAdministrationService, ProductAdministrationService
from app.services.catalog_admin_media import (
    ProductImageAdministrationService,
    VariantAdministrationService,
)
from app.services.checkout import CODCheckoutService
from app.services.customer_addresses import CustomerAddressService
from app.services.customer_assistant import CustomerAssistantService
from app.services.customer_cart import CustomerCartService
from app.services.customer_profile import CustomerEmailChangeService, CustomerProfileService
from app.services.delivery_serviceability import (
    DeliveryConfigurationService,
    DeliveryServiceabilityResolver,
)
from app.services.email_outbox import EmailOutboxService
from app.services.inventory_reporting import InventoryReportingService
from app.services.inventory_writes import InventoryWriteService
from app.services.management_assistant import ManagementAgentService
from app.services.media_storage import LocalMediaStore
from app.services.order_management import CustomerOrderService, OrderManagementService
from app.services.rate_limiting import RateLimitService
from app.services.registration import CustomerRegistrationService, PasswordRecoveryService
from app.services.sessions import AuthenticatedPrincipal, SessionService
from app.services.staff_administration import StaffAdministrationService
from app.services.support import KnowledgeManagementService, SupportService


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
    request: Request,
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> ManagementAgentService:
    return ManagementAgentService(uow=uow, settings=request.app.state.settings)


def get_inventory_reporting_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> InventoryReportingService:
    return InventoryReportingService(uow=uow)


def get_inventory_write_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> InventoryWriteService:
    return InventoryWriteService(uow=uow)


def get_product_image_administration_service(
    request: Request,
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> ProductImageAdministrationService:
    return ProductImageAdministrationService(
        uow=uow,
        storage=LocalMediaStore(request.app.state.settings.media_storage_root),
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


def get_cod_checkout_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> CODCheckoutService:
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
        uow=uow,
        serviceability=DeliveryServiceabilityResolver(uow.delivery_zone_coverages),
    )


def get_customer_profile_service(
    uow: SqlAlchemyUnitOfWork = Depends(get_unit_of_work),
) -> CustomerProfileService:
    return CustomerProfileService(uow)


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
    return LoginService(
        uow=uow,
        passwords=PasswordManager(
            allow_legacy_plaintext=settings.auth_allow_legacy_plaintext_passwords
        ),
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


_bearer_scheme = HTTPBearer(auto_error=False, scheme_name="BearerAuth")


def get_current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    service: Annotated[SessionService, Depends(get_session_service)],
) -> AuthenticatedPrincipal:
    """Validate JWT signature and the corresponding live PostgreSQL session."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return service.authenticate_access_token(encoded_token=credentials.credentials)
    except AuthenticationRequiredError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication is required or the session is no longer active.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None


PrincipalDependency = Annotated[AuthenticatedPrincipal, Depends(get_current_principal)]


def require_permissions(*permissions: Permission | str) -> Callable[..., AuthenticatedPrincipal]:
    """Require every listed permission and return the authenticated principal."""
    if not permissions:
        raise ValueError("require_permissions needs at least one permission.")

    def dependency(principal: PrincipalDependency) -> AuthenticatedPrincipal:
        ensure_role_has_permissions(principal.user.role, *permissions)
        return principal

    dependency.__name__ = "require_permissions_" + "_".join(
        str(permission).replace(".", "_") for permission in permissions
    )
    return dependency


def require_any_permission(*permissions: Permission | str) -> Callable[..., AuthenticatedPrincipal]:
    """Require at least one listed permission and return the authenticated principal."""
    if not permissions:
        raise ValueError("require_any_permission needs at least one permission.")

    def dependency(principal: PrincipalDependency) -> AuthenticatedPrincipal:
        ensure_role_has_any_permission(principal.user.role, *permissions)
        return principal

    dependency.__name__ = "require_any_permission_" + "_".join(
        str(permission).replace(".", "_") for permission in permissions
    )
    return dependency
