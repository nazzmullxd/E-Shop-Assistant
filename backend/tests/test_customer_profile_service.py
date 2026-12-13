from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.errors import PermissionDeniedError, ResourceNotFoundError
from app.services.customer_profile import CustomerProfileService


class FakeUserRepository:
    def __init__(self, customer=None):  # type: ignore[no-untyped-def]
        self.customer = customer
        self.requested_user_id = None

    def get_active_customer_by_id(self, user_id: int):  # type: ignore[no-untyped-def]
        self.requested_user_id = user_id
        return self.customer


def make_principal(*, user_id: int = 17, role: str = "customer"):  # type: ignore[no-untyped-def]
    return SimpleNamespace(user=SimpleNamespace(id=user_id, role=role))


def test_customer_profile_service_returns_only_authenticated_customer_profile() -> None:
    customer = SimpleNamespace(id=17, role="customer", is_active=True, full_name="Amina Rahman")
    repository = FakeUserRepository(customer)
    service = CustomerProfileService(SimpleNamespace(users=repository))

    result = service.get_own_profile(principal=make_principal(user_id=17))

    assert result is customer
    assert repository.requested_user_id == 17


def test_customer_profile_service_rejects_staff_role() -> None:
    repository = FakeUserRepository(SimpleNamespace(id=17, role="manager", is_active=True))
    service = CustomerProfileService(SimpleNamespace(users=repository))

    with pytest.raises(PermissionDeniedError):
        service.get_own_profile(principal=make_principal(role="manager"))

    assert repository.requested_user_id is None


def test_customer_profile_service_returns_not_found_for_missing_or_inactive_customer() -> None:
    repository = FakeUserRepository(None)
    service = CustomerProfileService(SimpleNamespace(users=repository))

    with pytest.raises(ResourceNotFoundError):
        service.get_own_profile(principal=make_principal(user_id=88))

    assert repository.requested_user_id == 88


class FakeAuditRepository:
    def __init__(self) -> None:
        self.events = []

    def add(self, event):  # type: ignore[no-untyped-def]
        self.events.append(event)
        return event


class FakeUnitOfWork:
    def __init__(self) -> None:
        self.audit_logs = FakeAuditRepository()
        self.commits = 0
        self.rollbacks = 0
        self.fail_commit = False

    def commit(self) -> None:
        if self.fail_commit:
            raise RuntimeError("database write failed")
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


class FakeMutableUserRepository(FakeUserRepository):
    def __init__(self, customer=None):  # type: ignore[no-untyped-def]
        super().__init__(customer)
        self.locked_user_id = None

    def get_active_customer_by_id_for_update(self, user_id: int):  # type: ignore[no-untyped-def]
        self.locked_user_id = user_id
        return self.customer


def test_customer_profile_update_changes_name_and_phone_and_records_safe_audit() -> None:
    now = datetime(2026, 11, 18, 10, 0, tzinfo=UTC)
    customer = SimpleNamespace(
        id=17,
        role="customer",
        is_active=True,
        full_name="Amina Rahman",
        phone="01700000000",
        phone_verified_at=now,
        updated_at=now,
    )
    repository = FakeMutableUserRepository(customer)
    uow = FakeUnitOfWork()
    uow.users = repository
    service = CustomerProfileService(uow)  # type: ignore[arg-type]

    result = service.update_own_profile(
        principal=make_principal(user_id=17),
        updates={"full_name": "  Amina   Ahmed ", "phone": "+880 1700-000-001"},
    )

    assert result is customer
    assert repository.locked_user_id == 17
    assert customer.full_name == "Amina Ahmed"
    assert customer.phone == "+8801700000001"
    assert customer.phone_verified_at is None
    assert customer.updated_at > now
    assert uow.commits == 1
    assert uow.rollbacks == 0
    assert len(uow.audit_logs.events) == 1
    event = uow.audit_logs.events[0]
    assert event.action == "customer.profile.updated"
    assert event.entity_type == "customer_profile"
    assert event.entity_id == "17"
    assert event.after_data == {
        "changed_fields": ["full_name", "phone"],
        "phone_verification_reset": True,
    }
    assert "Amina Ahmed" not in str(event.after_data)
    assert "+8801700000001" not in str(event.after_data)


def test_customer_profile_update_can_clear_phone_and_keeps_name_unchanged() -> None:
    now = datetime(2026, 11, 18, 10, 0, tzinfo=UTC)
    customer = SimpleNamespace(
        id=17,
        role="customer",
        is_active=True,
        full_name="Amina Rahman",
        phone="01700000000",
        phone_verified_at=now,
        updated_at=now,
    )
    repository = FakeMutableUserRepository(customer)
    uow = FakeUnitOfWork()
    uow.users = repository
    service = CustomerProfileService(uow)  # type: ignore[arg-type]

    service.update_own_profile(principal=make_principal(user_id=17), updates={"phone": None})

    assert customer.full_name == "Amina Rahman"
    assert customer.phone is None
    assert customer.phone_verified_at is None
    assert uow.commits == 1
    assert uow.audit_logs.events[0].after_data["changed_fields"] == ["phone"]


def test_customer_profile_update_does_not_reset_phone_verification_when_unchanged() -> None:
    now = datetime(2026, 11, 18, 10, 0, tzinfo=UTC)
    customer = SimpleNamespace(
        id=17,
        role="customer",
        is_active=True,
        full_name="Amina Rahman",
        phone="+8801700000000",
        phone_verified_at=now,
        updated_at=now,
    )
    repository = FakeMutableUserRepository(customer)
    uow = FakeUnitOfWork()
    uow.users = repository
    service = CustomerProfileService(uow)  # type: ignore[arg-type]

    service.update_own_profile(
        principal=make_principal(user_id=17),
        updates={"phone": "+880 1700 000000"},
    )

    assert customer.phone == "+8801700000000"
    assert customer.phone_verified_at == now
    assert customer.updated_at == now
    assert uow.commits == 0
    assert uow.rollbacks == 1
    assert uow.audit_logs.events == []


def test_customer_profile_update_rejects_staff_before_database_access() -> None:
    repository = FakeMutableUserRepository(SimpleNamespace())
    uow = FakeUnitOfWork()
    uow.users = repository
    service = CustomerProfileService(uow)  # type: ignore[arg-type]

    with pytest.raises(PermissionDeniedError):
        service.update_own_profile(
            principal=make_principal(role="manager"), updates={"full_name": "Manager"}
        )

    assert repository.locked_user_id is None
    assert uow.commits == 0
    assert uow.rollbacks == 0


def test_customer_profile_update_returns_not_found_and_rolls_back_missing_customer() -> None:
    repository = FakeMutableUserRepository(None)
    uow = FakeUnitOfWork()
    uow.users = repository
    service = CustomerProfileService(uow)  # type: ignore[arg-type]

    with pytest.raises(ResourceNotFoundError):
        service.update_own_profile(
            principal=make_principal(user_id=99), updates={"full_name": "Amina"}
        )

    assert repository.locked_user_id == 99
    assert uow.commits == 0
    assert uow.rollbacks == 1


def test_customer_profile_update_rolls_back_when_commit_fails() -> None:
    customer = SimpleNamespace(
        id=17,
        role="customer",
        is_active=True,
        full_name="Amina Rahman",
        phone=None,
        phone_verified_at=None,
        updated_at=datetime(2026, 11, 18, 10, 0, tzinfo=UTC),
    )
    repository = FakeMutableUserRepository(customer)
    uow = FakeUnitOfWork()
    uow.fail_commit = True
    uow.users = repository
    service = CustomerProfileService(uow)  # type: ignore[arg-type]

    with pytest.raises(RuntimeError, match="database write failed"):
        service.update_own_profile(
            principal=make_principal(), updates={"full_name": "Amina Sultana"}
        )

    assert uow.rollbacks == 1
