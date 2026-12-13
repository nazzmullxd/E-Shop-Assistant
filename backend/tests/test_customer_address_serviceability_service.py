"""Service boundary, authentication, account existence, and ownership tests."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.errors import PermissionDeniedError, ResourceNotFoundError
from app.schemas.delivery import CustomerAddressServiceabilityCheckRequest
from app.services.customer_addresses import CustomerAddressService
from app.services.delivery_serviceability import ServiceabilityResult


def principal(user_id=17, role="customer"):
    return SimpleNamespace(user=SimpleNamespace(id=user_id, role=role))


class Users:
    def __init__(self, active=True):
        self.active = active
        self.ids = []

    def get_active_customer_by_id(self, user_id):
        self.ids.append(user_id)
        return SimpleNamespace(id=user_id) if self.active else None


class Addresses:
    def __init__(self):
        self.calls = []

    def get_owned_by_id(self, *, user_id, address_id):
        self.calls.append((user_id, address_id))
        if user_id == 17 and address_id == 41:
            return SimpleNamespace(city="Dhaka", area="Uttara", postal_code="1230")
        return None


class Resolver:
    def __init__(self):
        self.calls = []

    def check(self, *, city, area, postal_code):
        self.calls.append((city, area, postal_code))
        return ServiceabilityResult(True, "SERVICEABLE", 4, "UTT", "Uttara")


def build(active=True):
    users, addresses, resolver = Users(active), Addresses(), Resolver()
    service = CustomerAddressService(
        uow=SimpleNamespace(users=users, customer_addresses=addresses), serviceability=resolver
    )
    return service, users, addresses, resolver


def draft():
    return CustomerAddressServiceabilityCheckRequest(
        city="Dhaka", area="Uttara", postal_code="1230"
    )


def test_draft_uses_active_customer_but_never_writes_or_leaks_ownership():
    service, users, addresses, resolver = build()
    result = service.check_draft_serviceability(principal=principal(), payload=draft())
    assert result.serviceable
    assert users.ids == [17]
    assert addresses.calls == []
    assert resolver.calls == [("Dhaka", "Uttara", "1230")]


def test_saved_address_is_looked_up_with_authenticated_owner():
    service, users, addresses, resolver = build()
    result = service.check_saved_address_serviceability(principal=principal(), address_id=41)
    assert result.zone_id == 4
    assert users.ids == [17]
    assert addresses.calls == [(17, 41)]
    assert resolver.calls == [("Dhaka", "Uttara", "1230")]


@pytest.mark.parametrize("address_id", [42, 9999999, 0, -1])
def test_foreign_or_invalid_address_looks_identical_to_unknown(address_id):
    service, users, addresses, resolver = build()
    with pytest.raises(ResourceNotFoundError) as caught:
        service.check_saved_address_serviceability(principal=principal(), address_id=address_id)
    assert caught.value.code == "RESOURCE_NOT_FOUND"
    assert resolver.calls == []
    assert addresses.calls == ([(17, address_id)] if address_id > 0 else [])


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
def test_staff_roles_denied_before_user_or_zone_queries(role):
    service, users, addresses, resolver = build()
    with pytest.raises(PermissionDeniedError):
        service.check_draft_serviceability(principal=principal(role=role), payload=draft())
    with pytest.raises(PermissionDeniedError):
        service.check_saved_address_serviceability(principal=principal(role=role), address_id=41)
    assert not users.ids and not addresses.calls and not resolver.calls


def test_inactive_customer_cannot_make_delivery_check():
    service, users, addresses, resolver = build(active=False)
    with pytest.raises(ResourceNotFoundError):
        service.check_draft_serviceability(principal=principal(), payload=draft())
    with pytest.raises(ResourceNotFoundError):
        service.check_saved_address_serviceability(principal=principal(), address_id=41)
    assert users.ids == [17, 17]
    assert not addresses.calls and not resolver.calls
