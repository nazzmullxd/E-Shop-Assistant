from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies import (
    get_current_principal,
    get_customer_address_service,
    get_session_service,
)
from app.errors import ResourceNotFoundError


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


class FakeCustomerAddressService:
    def __init__(self) -> None:
        self.addresses = [make_address(), make_address(address_id=42, is_default=False)]
        self.list_calls: list[dict] = []
        self.detail_calls: list[dict] = []
        self.missing_detail = False

    def list_own_addresses(self, **kwargs):
        self.list_calls.append(kwargs)
        selected = [
            address
            for address in self.addresses
            if kwargs.get("is_default") is None or address.is_default is kwargs["is_default"]
        ]
        offset = (kwargs["page"] - 1) * kwargs["page_size"]
        return SimpleNamespace(
            items=selected[offset : offset + kwargs["page_size"]],
            total=len(selected),
            page=kwargs["page"],
            page_size=kwargs["page_size"],
        )

    def get_own_address(self, *, principal, address_id: int):
        self.detail_calls.append({"user_id": principal.user.id, "address_id": address_id})
        if self.missing_detail:
            raise ResourceNotFoundError("Saved address")
        return (
            next(
                (address for address in self.addresses if address.id == address_id),
                None,
            )
            or self._not_found()
        )

    @staticmethod
    def _not_found():
        raise ResourceNotFoundError("Saved address")


def install_customer_auth(app, *, role: str = "customer", user_id: int = 17) -> None:
    principal = SimpleNamespace(user=SimpleNamespace(id=user_id, role=role))
    app.dependency_overrides[get_current_principal] = lambda: principal


def test_customer_can_list_own_addresses_with_pagination_and_private_headers(app) -> None:
    service = FakeCustomerAddressService()
    install_customer_auth(app)
    app.dependency_overrides[get_customer_address_service] = lambda: service

    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me/addresses?page=1&page_size=1")

    assert response.status_code == 200
    body = response.json()
    assert len(body["data"]) == 1
    assert body["data"][0]["id"] == 41
    assert body["data"][0]["recipient_name"] == "Amina Rahman"
    assert "user_id" not in body["data"][0]
    assert "password_hash" not in body["data"][0]
    assert body["pagination"] == {
        "page": 1,
        "page_size": 1,
        "total_items": 2,
        "total_pages": 2,
        "has_next": True,
        "has_previous": False,
    }
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["pragma"] == "no-cache"
    assert service.list_calls[0]["principal"].user.id == 17
    app.dependency_overrides.clear()


def test_customer_can_filter_to_default_addresses(app) -> None:
    service = FakeCustomerAddressService()
    install_customer_auth(app)
    app.dependency_overrides[get_customer_address_service] = lambda: service

    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me/addresses?is_default=true")

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["data"]] == [41]
    assert service.list_calls[0]["is_default"] is True
    app.dependency_overrides.clear()


def test_customer_can_retrieve_own_address(app) -> None:
    service = FakeCustomerAddressService()
    install_customer_auth(app, user_id=17)
    app.dependency_overrides[get_customer_address_service] = lambda: service

    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me/addresses/41")

    assert response.status_code == 200
    assert response.json()["data"]["id"] == 41
    assert response.json()["data"]["city"] == "Dhaka"
    assert "user_id" not in response.json()["data"]
    assert response.headers["cache-control"] == "private, no-store"
    assert service.detail_calls == [{"user_id": 17, "address_id": 41}]
    app.dependency_overrides.clear()


def test_address_not_found_returns_404(app) -> None:
    service = FakeCustomerAddressService()
    service.missing_detail = True
    install_customer_auth(app)
    app.dependency_overrides[get_customer_address_service] = lambda: service

    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me/addresses/999")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    app.dependency_overrides.clear()


@pytest.mark.parametrize("staff_role", ["support", "inventory", "manager", "super_admin"])
def test_staff_cannot_list_or_retrieve_customer_addresses(app, staff_role: str) -> None:
    service = FakeCustomerAddressService()
    install_customer_auth(app, role=staff_role)
    app.dependency_overrides[get_customer_address_service] = lambda: service

    with TestClient(app) as client:
        list_response = client.get("/api/v1/customers/me/addresses")
        detail_response = client.get("/api/v1/customers/me/addresses/41")

    assert list_response.status_code == 403
    assert detail_response.status_code == 403
    assert list_response.json()["error"]["code"] == "PERMISSION_DENIED"
    assert service.list_calls == []
    assert service.detail_calls == []
    app.dependency_overrides.clear()


def test_addresses_require_authentication(app) -> None:
    app.dependency_overrides[get_session_service] = lambda: object()
    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me/addresses")
    assert response.status_code == 401
    app.dependency_overrides.clear()


@pytest.mark.parametrize("query", ["?page=0", "?page_size=0", "?page_size=101"])
def test_address_list_rejects_invalid_pagination(app, query: str) -> None:
    service = FakeCustomerAddressService()
    install_customer_auth(app)
    app.dependency_overrides[get_customer_address_service] = lambda: service

    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me/addresses" + query)

    assert response.status_code == 422
    assert service.list_calls == []
    app.dependency_overrides.clear()


def test_non_positive_address_id_is_rejected_by_path_validation(app) -> None:
    service = FakeCustomerAddressService()
    install_customer_auth(app)
    app.dependency_overrides[get_customer_address_service] = lambda: service

    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me/addresses/0")

    assert response.status_code == 422
    assert service.detail_calls == []
    app.dependency_overrides.clear()


def test_caller_supplied_user_id_does_not_change_address_owner(app) -> None:
    service = FakeCustomerAddressService()
    install_customer_auth(app, user_id=17)
    app.dependency_overrides[get_customer_address_service] = lambda: service

    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me/addresses?user_id=999")

    assert response.status_code == 200
    assert service.list_calls[0]["principal"].user.id == 17
    app.dependency_overrides.clear()


def test_openapi_documents_customer_address_routes(client) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "get" in paths["/api/v1/customers/me/addresses"]
    assert "get" in paths["/api/v1/customers/me/addresses/{address_id}"]
