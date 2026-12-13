"""Part 5: service tests for transactional customer-owned address writes."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.errors import PermissionDeniedError, ResourceNotFoundError
from app.schemas.delivery import CustomerAddressCreateRequest, CustomerAddressUpdateRequest
from app.services.customer_addresses import CustomerAddressService


def principal(user_id=17, role="customer"):
    return SimpleNamespace(user=SimpleNamespace(id=user_id, role=role))


def create_payload(**overrides):
    values = dict(
        label="Home",
        recipient_name="Amina Rahman",
        phone="+8801700000000",
        address_line1="House 12, Road 4",
        city="Dhaka",
        area="Uttara",
    )
    values.update(overrides)
    return CustomerAddressCreateRequest(**values)


class FakeUsers:
    def __init__(self):
        self.locked = []
        self.exists = True

    def get_active_customer_by_id_for_update(self, user_id):
        self.locked.append(user_id)
        if not self.exists:
            return None
        return SimpleNamespace(id=user_id, role="customer", is_active=True)


class FakeAddresses:
    def __init__(self):
        self.rows = []
        self.locked = []
        self.cleared = []
        self.fail_on_add = False

    def count_for_customer(self, *, user_id):
        return sum(row.user_id == user_id for row in self.rows)

    def clear_default_for_customer(self, *, user_id):
        self.cleared.append(user_id)
        for row in self.rows:
            if row.user_id == user_id:
                row.is_default = False

    def add(self, record):
        if self.fail_on_add:
            raise RuntimeError("simulated write failure")
        record.id = len(self.rows) + 40
        record.created_at = datetime(2026, 11, 18, tzinfo=UTC)
        record.updated_at = record.created_at
        self.rows.append(record)

    def get_owned_by_id_for_update(self, *, user_id, address_id):
        self.locked.append((user_id, address_id))
        return next((x for x in self.rows if x.user_id == user_id and x.id == address_id), None)


class FakeAudit:
    def __init__(self):
        self.events = []

    def add(self, event):
        self.events.append(event)


class FakeUow:
    def __init__(self):
        self.audit_logs = FakeAudit()
        self.commits = 0
        self.rollbacks = 0
        self.flushes = 0

    def flush(self):
        self.flushes += 1

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def setup():
    users = FakeUsers()
    addresses = FakeAddresses()
    uow = FakeUow()
    uow.users = users
    uow.customer_addresses = addresses
    return CustomerAddressService(uow=uow, serviceability=Mock()), users, addresses, uow


def test_first_address_is_default_even_if_not_requested():
    service, users, addresses, uow = setup()
    created = service.create_own_address(principal=principal(), payload=create_payload())
    assert created.is_default is True
    assert created.user_id == 17
    assert users.locked == [17]
    assert addresses.cleared == []
    assert uow.commits == 1 and uow.flushes == 1
    assert uow.audit_logs.events[0].action == "customer.address.created"
    assert uow.audit_logs.events[0].after_data == {"set_as_default": True}


def test_following_address_is_not_default_unless_explicit():
    service, _, addresses, uow = setup()
    first = service.create_own_address(principal=principal(), payload=create_payload())
    second = service.create_own_address(
        principal=principal(), payload=create_payload(label="Office")
    )
    assert first.is_default is True and second.is_default is False
    assert uow.commits == 2


def test_create_explicit_default_unsets_old_default_without_touching_other_users():
    service, _, addresses, uow = setup()
    first = service.create_own_address(principal=principal(), payload=create_payload())
    other_owner = service.create_own_address(principal=principal(22), payload=create_payload())
    new = service.create_own_address(principal=principal(), payload=create_payload(is_default=True))
    assert first.is_default is False
    assert new.is_default is True
    assert other_owner.is_default is True
    assert addresses.cleared == [17]
    assert uow.commits == 3


def test_update_normalizes_text_and_phone_without_touching_default_flag():
    service, _, addresses, uow = setup()
    record = service.create_own_address(principal=principal(), payload=create_payload())
    changed = service.update_own_address(
        principal=principal(),
        address_id=record.id,
        payload=CustomerAddressUpdateRequest(
            city="  Chattogram  ", phone=" 017 1234 5678 ", label="Office"
        ),
    )
    assert changed is record
    assert changed.city == "Chattogram"
    assert changed.phone == "01712345678"
    assert changed.label == "Office"
    assert changed.is_default is True
    assert uow.commits == 2
    event = uow.audit_logs.events[-1]
    assert event.action == "customer.address.updated"
    assert event.after_data == {"changed_fields": ["city", "label", "phone"]}
    assert "Chattogram" not in str(event.after_data)


def test_update_can_clear_optional_fields():
    service, _, _, _ = setup()
    record = service.create_own_address(
        principal=principal(), payload=create_payload(area="Uttara")
    )
    result = service.update_own_address(
        principal=principal(),
        address_id=record.id,
        payload=CustomerAddressUpdateRequest(area=None, postal_code="  1230 "),
    )
    assert result.area is None and result.postal_code == "1230"


def test_noop_update_rolls_back_without_audit_noise():
    service, _, _, uow = setup()
    address = service.create_own_address(principal=principal(), payload=create_payload())
    result = service.update_own_address(
        principal=principal(),
        address_id=address.id,
        payload=CustomerAddressUpdateRequest(city="Dhaka"),
    )
    assert result is address
    assert uow.rollbacks == 1 and uow.commits == 1
    assert len(uow.audit_logs.events) == 1


def test_other_customers_address_returns_same_404_as_unknown():
    service, _, _, uow = setup()
    address = service.create_own_address(principal=principal(), payload=create_payload())
    for address_id in (address.id, 99999):
        with pytest.raises(ResourceNotFoundError):
            service.update_own_address(
                principal=principal(55),
                address_id=address_id,
                payload=CustomerAddressUpdateRequest(city="Elsewhere"),
            )
    assert address.city == "Dhaka"
    assert uow.rollbacks == 2


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
def test_staff_roles_denied_before_writes(role):
    service, users, _, uow = setup()
    with pytest.raises(PermissionDeniedError):
        service.create_own_address(principal=principal(role=role), payload=create_payload())
    assert users.locked == []
    assert uow.commits == 0


def test_missing_inactive_account_does_not_create_address():
    service, users, _, uow = setup()
    users.exists = False
    with pytest.raises(ResourceNotFoundError):
        service.create_own_address(principal=principal(), payload=create_payload())
    assert uow.rollbacks == 1 and uow.commits == 0


def test_write_failure_rolls_back():
    service, _, addresses, uow = setup()
    addresses.fail_on_add = True
    with pytest.raises(RuntimeError, match="simulated"):
        service.create_own_address(principal=principal(), payload=create_payload())
    assert uow.rollbacks == 1 and uow.commits == 0


def test_invalid_update_cannot_edit_role_owner_default_or_other_unlisted_fields():
    for payload in ({"user_id": 99}, {"role": "super_admin"}, {"is_default": True}, {}):
        with pytest.raises(ValueError):
            CustomerAddressUpdateRequest.model_validate(payload)


@pytest.mark.parametrize("bad", ["  ", "abc", "+880 123 456; drop table", "123"])
def test_bad_phone_rejected(bad):
    with pytest.raises(ValueError):
        create_payload(phone=bad)


def test_address_model_rejects_extra_fields_and_blank_required_fields():
    with pytest.raises(ValueError):
        create_payload(user_id=999)
    with pytest.raises(ValueError):
        create_payload(city=" \t ")
    with pytest.raises(ValueError):
        CustomerAddressUpdateRequest(city=None)


def test_updates_do_not_accept_empty_and_no_direct_default_switch():
    with pytest.raises(ValueError):
        CustomerAddressUpdateRequest.model_validate({})
    with pytest.raises(ValueError):
        CustomerAddressUpdateRequest(is_default=True)
