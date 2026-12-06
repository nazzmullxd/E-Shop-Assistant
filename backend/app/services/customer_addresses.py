"""Customer-owned saved address read and write use cases."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.models.audit import AuditLog
from app.schemas.delivery import (
    CustomerAddressCreateRequest, CustomerAddressUpdateRequest,
    CustomerAddressServiceabilityCheckRequest,
)

from app.models.delivery import CustomerAddress
from app.repositories.delivery import CustomerAddressRepository
from app.services.delivery_serviceability import DeliveryServiceabilityResolver, ServiceabilityResult
from app.repositories.identity import UserRepository
from app.security.permissions import Permission, ensure_role_has_permissions
from app.services.errors import InvalidPaginationError, ResourceNotFoundError, rollback_on_error
from app.services.sessions import AuthenticatedPrincipal


@dataclass(frozen=True, slots=True)
class CustomerAddressPage:
    """A bounded page of addresses belonging to one authenticated customer."""

    items: list[CustomerAddress]
    total: int
    page: int
    page_size: int


class CustomerAddressService:
    """Resolve address ownership from the authenticated customer, never input IDs."""

    def __init__(
        self,
        *,
        addresses: CustomerAddressRepository,
        users: UserRepository,
        uow: SqlAlchemyUnitOfWork | None = None,
        serviceability: DeliveryServiceabilityResolver | None = None,
    ) -> None:
        self.addresses = addresses
        self.users = users
        self.uow = uow
        self.serviceability = serviceability

    @staticmethod
    def _require_active_customer(principal: AuthenticatedPrincipal) -> int:
        ensure_role_has_permissions(
            principal.user.role, Permission.CUSTOMER_ADDRESSES_MANAGE_OWN
        )
        return principal.user.id

    def _ensure_customer(self, user_id: int, *, lock: bool = False) -> None:
        lookup = self.users.get_active_customer_by_id_for_update if lock else self.users.get_active_customer_by_id
        if lookup(user_id) is None:
            raise ResourceNotFoundError("Customer account")

    def _owned_address(self, user_id: int, address_id: int, *, lock: bool = False) -> CustomerAddress:
        lookup = self.addresses.get_owned_by_id_for_update if lock else self.addresses.get_owned_by_id
        address = lookup(user_id=user_id, address_id=address_id)
        if address is None:
            raise ResourceNotFoundError("Saved address")
        return address

    def _audit_change(self, user_id: int, address_id: int, action: str, after_data: dict) -> None:
        self.uow.audit_logs.add(AuditLog(
            actor_user_id=user_id, action=f"customer.address.{action}",
            entity_type="customer_address", entity_id=str(address_id),
            before_data=None, after_data=after_data,
        ))

    def list_own_addresses(
        self,
        *,
        principal: AuthenticatedPrincipal,
        page: int = 1,
        page_size: int = 20,
        is_default: bool | None = None,
    ) -> CustomerAddressPage:
        """List addresses for the current active customer only."""
        user_id = self._require_active_customer(principal)
        if page < 1 or page > 100_000 or not 1 <= page_size <= 100:
            raise InvalidPaginationError(
                "page must be positive and page_size must be between 1 and 100."
            )

        self._ensure_customer(user_id)

        items, total = self.addresses.list_for_customer(
            user_id=user_id,
            offset=(page - 1) * page_size,
            limit=page_size,
            is_default=is_default,
        )
        return CustomerAddressPage(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
        )

    def get_own_address(
        self,
        *,
        principal: AuthenticatedPrincipal,
        address_id: int,
    ) -> CustomerAddress:
        """Retrieve an address only when it belongs to the current active customer.

        Missing and other-customer addresses intentionally share the same 404
        response so the endpoint cannot be used to enumerate address identifiers.
        """
        user_id = self._require_active_customer(principal)
        if address_id <= 0:
            raise ResourceNotFoundError("Saved address")

        self._ensure_customer(user_id)

        return self._owned_address(user_id, address_id)


    def check_draft_serviceability(
        self, *, principal: AuthenticatedPrincipal,
        payload: CustomerAddressServiceabilityCheckRequest,
    ) -> ServiceabilityResult:
        """Evaluate a proposed locality for an active customer, without persisting it.

        An unsupported location can still be saved as an address. Checkout must
        check again at order placement because coverage can change at any time.
        """
        user_id = self._require_active_customer(principal)
        self._ensure_customer(user_id)
        if self.serviceability is None:
            raise RuntimeError("A delivery serviceability resolver is required.")
        validated = CustomerAddressServiceabilityCheckRequest.model_validate(payload)
        return self.serviceability.check(**validated.model_dump())

    def check_saved_address_serviceability(
        self, *, principal: AuthenticatedPrincipal, address_id: int,
    ) -> ServiceabilityResult:
        """Use an owner-scoped address lookup before evaluating delivery coverage."""
        address = self.get_own_address(principal=principal, address_id=address_id)
        if self.serviceability is None:
            raise RuntimeError("A delivery serviceability resolver is required.")
        return self.serviceability.check(
            city=address.city, area=address.area, postal_code=address.postal_code,
        )

    def create_own_address(
        self, *, principal: AuthenticatedPrincipal, payload: CustomerAddressCreateRequest
    ) -> CustomerAddress:
        """Create an address atomically, with one default per customer.

        The parent user row is locked to serialize all creates/default mutations
        for this customer, including simultaneous first-address requests.
        """
        user_id = self._require_active_customer(principal)
        if self.uow is None:
            raise RuntimeError("A Unit of Work is required for address writes.")
        fields = CustomerAddressCreateRequest.model_validate(payload).model_dump()
        with rollback_on_error(self.uow):
            self._ensure_customer(user_id, lock=True)

            is_first = self.addresses.count_for_customer(user_id=user_id) == 0
            explicitly_default = fields.pop("is_default")
            make_default = is_first or explicitly_default
            if make_default and not is_first:
                self.addresses.clear_default_for_customer(user_id=user_id)

            record = CustomerAddress(user_id=user_id, is_default=make_default, **fields)
            self.addresses.add(record)
            self.uow.flush()
            self._audit_change(user_id, record.id, "created", {"set_as_default": make_default})
            self.uow.commit()
            return record

    def update_own_address(
        self, *, principal: AuthenticatedPrincipal, address_id: int,
        payload: CustomerAddressUpdateRequest,
    ) -> CustomerAddress:
        """Update allowlisted address fields without changing the default flag."""
        user_id = self._require_active_customer(principal)
        if self.uow is None:
            raise RuntimeError("A Unit of Work is required for address writes.")
        if address_id <= 0:
            raise ResourceNotFoundError("Saved address")
        validated = CustomerAddressUpdateRequest.model_validate(payload.model_dump(exclude_unset=True))
        changes = validated.model_dump(exclude_unset=True, exclude={"is_default"})
        with rollback_on_error(self.uow):
            self._ensure_customer(user_id, lock=True)
            address = self._owned_address(user_id, address_id, lock=True)

            changed_fields = []
            for key, value in changes.items():
                if getattr(address, key) != value:
                    setattr(address, key, value)
                    changed_fields.append(key)

            if not changed_fields:
                self.uow.rollback()
                return address

            address.updated_at = datetime.now(UTC)
            self._audit_change(user_id, address.id, "updated", {"changed_fields": sorted(changed_fields)})
            self.uow.commit()
            return address


    def delete_own_address(
        self, *, principal: AuthenticatedPrincipal, address_id: int
    ) -> None:
        """Remove an owned address and promote a deterministic successor if needed.

        Lock the customer row before the address row to match the create/update
        lock order. Deleting the last address leaves the customer with no default.
        Removing a non-default address never changes the existing default.
        """
        user_id = self._require_active_customer(principal)
        if self.uow is None:
            raise RuntimeError("A Unit of Work is required for address writes.")
        if address_id <= 0:
            raise ResourceNotFoundError("Saved address")
        with rollback_on_error(self.uow):
            self._ensure_customer(user_id, lock=True)
            address = self._owned_address(user_id, address_id, lock=True)

            was_default = bool(address.is_default)
            successor = None
            if was_default:
                successor = self.addresses.get_newest_other_owned_for_update(
                    user_id=user_id, excluded_address_id=address_id
                )

            self.addresses.delete(address)
            if successor is not None:
                # Flush DELETE first so the partial unique index never observes
                # two defaults in the same customer, even transiently.
                self.uow.flush()
                successor.is_default = True
                successor.updated_at = datetime.now(UTC)

            self._audit_change(user_id, address_id, "deleted", {
                "was_default": was_default,
                "replacement_address_id": successor.id if successor is not None else None,
            })
            self.uow.commit()

    def select_own_default_address(
        self, *, principal: AuthenticatedPrincipal, address_id: int
    ) -> CustomerAddress:
        """Explicitly select an owned default address without creating a new one.

        PUT is idempotent: selecting the existing default changes nothing and
        creates no audit event. The previous default is cleared before setting
        the target so PostgreSQL's immediate partial unique index is respected.
        """
        user_id = self._require_active_customer(principal)
        if self.uow is None:
            raise RuntimeError("A Unit of Work is required for address writes.")
        if address_id <= 0:
            raise ResourceNotFoundError("Saved address")
        with rollback_on_error(self.uow):
            self._ensure_customer(user_id, lock=True)
            address = self._owned_address(user_id, address_id, lock=True)
            if address.is_default:
                self.uow.rollback()
                return address

            self.addresses.clear_default_for_customer(user_id=user_id)
            # Repository UPDATE executes before the target's ORM UPDATE; the
            # flush also makes the ordering explicit in this transaction.
            self.uow.flush()
            address.is_default = True
            address.updated_at = datetime.now(UTC)
            self._audit_change(user_id, address_id, "default_selected", {"selected_as_default": True})
            self.uow.commit()
            return address
