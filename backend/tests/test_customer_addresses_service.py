from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.errors import InvalidPaginationError, PermissionDeniedError, ResourceNotFoundError
from app.services.customer_addresses import CustomerAddressService

_UNSET = object()


def make_principal(*, user_id: int = 17, role: str = "customer"):
    return SimpleNamespace(user=SimpleNamespace(id=user_id, role=role))


def make_address(*, address_id: int = 41, user_id: int = 17, is_default: bool = True):
    now = datetime(2026, 11, 18, 10, 0, tzinfo=UTC)
    return SimpleNamespace(
        id=address_id,
        user_id=user_id,
        label="Home",
        recipient_name="Amina Rahman",
        phone="+8801700000000",
        address_line1="House 12, Road 4",
        address_line2="Apartment 3B",
        area="Uttara",
        city="Dhaka",
        postal_code="1230",
        delivery_instructions="Call on arrival",
        is_default=is_default,
        created_at=now,
        updated_at=now,
    )


class FakeUserRepository:
    def __init__(self, customer=_UNSET):
        self.customer = (
            SimpleNamespace(id=17, role="customer", is_active=True)
            if customer is _UNSET
            else customer
        )
        self.requested_user_ids: list[int] = []

    def get_active_customer_by_id(self, user_id: int):
        self.requested_user_ids.append(user_id)
        if self.customer is None or self.customer.id != user_id:
            return None
        return self.customer


class FakeAddressRepository:
    def __init__(self, addresses=None):
        self.addresses = addresses if addresses is not None else [make_address()]
        self.list_calls: list[dict] = []
        self.detail_calls: list[dict] = []

    def list_for_customer(self, **kwargs):
        self.list_calls.append(kwargs)
        filtered = [
            item
            for item in self.addresses
            if kwargs.get("is_default") is None or item.is_default is kwargs["is_default"]
        ]
        start = kwargs["offset"]
        return filtered[start : start + kwargs["limit"]], len(filtered)

    def get_owned_by_id(self, *, user_id: int, address_id: int):
        self.detail_calls.append({"user_id": user_id, "address_id": address_id})
        return next(
            (item for item in self.addresses if item.id == address_id and item.user_id == user_id),
            None,
        )


def make_service(*, customer=_UNSET, addresses=None):
    users = FakeUserRepository(customer=customer)
    address_repo = FakeAddressRepository(addresses=addresses)
    service = CustomerAddressService(
        uow=SimpleNamespace(users=users, customer_addresses=address_repo), serviceability=Mock()
    )
    return service, users, address_repo


def test_list_addresses_uses_authenticated_customer_and_default_first_page() -> None:
    first = make_address(address_id=41, is_default=True)
    second = make_address(address_id=42, is_default=False)
    service, users, repository = make_service(addresses=[first, second])

    result = service.list_own_addresses(principal=make_principal(user_id=17), page=1, page_size=1)

    assert result.items == [first]
    assert result.total == 2
    assert result.page == 1
    assert result.page_size == 1
    assert users.requested_user_ids == [17]
    assert repository.list_calls == [{"user_id": 17, "offset": 0, "limit": 1, "is_default": None}]


def test_list_addresses_passes_default_filter_and_page_offset() -> None:
    service, _, repository = make_service()

    result = service.list_own_addresses(
        principal=make_principal(user_id=17), page=2, page_size=10, is_default=False
    )

    assert result.total == 0
    assert repository.list_calls == [
        {"user_id": 17, "offset": 10, "limit": 10, "is_default": False}
    ]


def test_get_address_always_queries_with_authenticated_owner_id() -> None:
    address = make_address(address_id=91, user_id=17)
    service, _, repository = make_service(addresses=[address])

    result = service.get_own_address(principal=make_principal(user_id=17), address_id=91)

    assert result is address
    assert repository.detail_calls == [{"user_id": 17, "address_id": 91}]


def test_get_other_customers_address_returns_not_found() -> None:
    address = make_address(address_id=91, user_id=99)
    service, _, repository = make_service(addresses=[address])

    with pytest.raises(ResourceNotFoundError):
        service.get_own_address(principal=make_principal(user_id=17), address_id=91)

    assert repository.detail_calls == [{"user_id": 17, "address_id": 91}]


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
def test_staff_roles_are_rejected_before_customer_or_address_queries(role: str) -> None:
    service, users, repository = make_service()

    with pytest.raises(PermissionDeniedError):
        service.list_own_addresses(principal=make_principal(role=role))

    assert users.requested_user_ids == []
    assert repository.list_calls == []


@pytest.mark.parametrize("page,page_size", [(0, 20), (1, 0), (1, 101), (100001, 20)])
def test_invalid_pagination_is_rejected(page: int, page_size: int) -> None:
    service, _, repository = make_service()

    with pytest.raises(InvalidPaginationError):
        service.list_own_addresses(principal=make_principal(), page=page, page_size=page_size)

    assert repository.list_calls == []


def test_inactive_or_missing_customer_cannot_list_addresses() -> None:
    service, users, repository = make_service(customer=None)

    with pytest.raises(ResourceNotFoundError):
        service.list_own_addresses(principal=make_principal())

    assert users.requested_user_ids == [17]
    assert repository.list_calls == []


def test_non_positive_address_id_returns_not_found_without_repository_lookup() -> None:
    service, _, repository = make_service()

    with pytest.raises(ResourceNotFoundError):
        service.get_own_address(principal=make_principal(), address_id=0)

    assert repository.detail_calls == []
