"""Phase 7 Part 6: transaction, authorization, default and audit service contracts."""

from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.errors import PermissionDeniedError, ResourceNotFoundError
from app.services.customer_addresses import CustomerAddressService

NOW = datetime(2026, 11, 18, 10, tzinfo=UTC)


def principal(user_id=17, role="customer"):
    return SimpleNamespace(user=SimpleNamespace(id=user_id, role=role))


def row(id, user_id=17, *, default=False, created_at=None):
    return SimpleNamespace(
        id=id,
        user_id=user_id,
        is_default=default,
        created_at=created_at or NOW,
        updated_at=NOW,
        recipient_name="Private Name",
        phone="+8801700000000",
        address_line1="Private Street",
        city="Dhaka",
    )


class FakeUsers:
    def __init__(self, trace):
        self.trace = trace
        self.active = True

    def get_active_customer_by_id_for_update(self, user_id):
        self.trace.append(("lock_user", user_id))
        return SimpleNamespace(id=user_id) if self.active else None


class FakeAddresses:
    def __init__(self, trace, rows):
        self.trace = trace
        self.rows = rows

    def get_owned_by_id_for_update(self, *, user_id, address_id):
        self.trace.append(("lock_address", user_id, address_id))
        return next((r for r in self.rows if r.user_id == user_id and r.id == address_id), None)

    def get_newest_other_owned_for_update(self, *, user_id, excluded_address_id):
        self.trace.append(("select_successor", user_id, excluded_address_id))
        matches = [r for r in self.rows if r.user_id == user_id and r.id != excluded_address_id]
        return max(matches, key=lambda r: (r.created_at, r.id), default=None)

    def clear_default_for_customer(self, *, user_id):
        self.trace.append(("clear_default", user_id))
        for r in self.rows:
            if r.user_id == user_id:
                r.is_default = False

    def delete(self, address):
        self.trace.append(("delete", address.id))
        self.rows.remove(address)


class FakeAudit:
    def __init__(self, trace):
        self.trace = trace
        self.events = []

    def add(self, event):
        self.trace.append(("audit", event.action))
        self.events.append(event)


class FakeUow:
    def __init__(self, trace, addresses):
        self.trace = trace
        self.addresses = addresses
        self.audit_logs = FakeAudit(trace)
        self.commits = 0
        self.rollbacks = 0
        self.fail_on_flush = False
        self.fail_on_commit = False
        self.snapshot = deepcopy(addresses.rows)

    def flush(self):
        self.trace.append(("flush",))
        if self.fail_on_flush:
            raise RuntimeError("simulated database flush failure")

    def commit(self):
        self.trace.append(("commit",))
        if self.fail_on_commit:
            raise RuntimeError("simulated commit failure")
        self.commits += 1
        self.snapshot = deepcopy(self.addresses.rows)

    def rollback(self):
        self.trace.append(("rollback",))
        self.rollbacks += 1
        self.addresses.rows[:] = deepcopy(self.snapshot)
        # This fake simulates the database discarding uncommitted audit events.
        self.audit_logs.events.clear()


def setup(*rows):
    trace = []
    users = FakeUsers(trace)
    addresses = FakeAddresses(trace, list(rows))
    uow = FakeUow(trace, addresses)
    uow.users = users
    uow.customer_addresses = addresses
    service = CustomerAddressService(uow=uow, serviceability=Mock())
    return service, users, addresses, uow, trace


def assert_single_default(addresses, user_id=17):
    rows = [r for r in addresses.rows if r.user_id == user_id]
    assert sum(bool(r.is_default) for r in rows) == (1 if rows else 0)


def test_delete_non_default_preserves_existing_default_and_ownership():
    service, _, addresses, uow, trace = setup(
        row(41, default=True), row(42), row(81, user_id=27, default=True)
    )
    assert service.delete_own_address(principal=principal(), address_id=42) is None
    assert [(r.id, r.is_default) for r in addresses.rows] == [(41, True), (81, True)]
    assert trace[0:2] == [("lock_user", 17), ("lock_address", 17, 42)]
    assert not any(item[0] == "select_successor" for item in trace)
    assert uow.commits == 1
    event = uow.audit_logs.events[0]
    assert event.action == "customer.address.deleted"
    assert event.after_data == {"was_default": False, "replacement_address_id": None}
    assert_single_default(addresses, 17)
    assert_single_default(addresses, 27)


def test_delete_default_promotes_newest_remaining_with_id_tie_break():
    service, _, addresses, uow, trace = setup(
        row(41, default=True, created_at=NOW),
        row(42, created_at=NOW + timedelta(minutes=3)),
        row(43, created_at=NOW + timedelta(minutes=3)),
        row(44, created_at=NOW + timedelta(minutes=1)),
        row(87, user_id=25, default=True),
    )
    service.delete_own_address(principal=principal(), address_id=41)
    assert [r.id for r in addresses.rows if r.user_id == 17 and r.is_default] == [43]
    assert 41 not in [r.id for r in addresses.rows]
    assert (
        trace.index(("delete", 41))
        < trace.index(("flush",))
        < trace.index(("audit", "customer.address.deleted"))
    )
    assert trace[0] == ("lock_user", 17)
    assert uow.audit_logs.events[0].after_data == {
        "was_default": True,
        "replacement_address_id": 43,
    }
    assert_single_default(addresses)
    assert_single_default(addresses, 25)


def test_delete_last_address_leaves_no_default():
    service, _, addresses, uow, trace = setup(row(41, default=True))
    service.delete_own_address(principal=principal(), address_id=41)
    assert addresses.rows == []
    assert uow.commits == 1
    assert ("select_successor", 17, 41) in trace
    assert uow.audit_logs.events[0].after_data["replacement_address_id"] is None


def test_set_default_clears_previous_one_and_updates_timestamp():
    service, _, addresses, uow, trace = setup(
        row(41, default=True), row(42), row(81, user_id=27, default=True)
    )
    selected = service.select_own_default_address(principal=principal(), address_id=42)
    assert selected.id == 42 and selected.is_default is True
    assert [(r.id, r.is_default) for r in addresses.rows] == [(41, False), (42, True), (81, True)]
    assert (
        trace.index(("clear_default", 17))
        < trace.index(("flush",))
        < trace.index(("audit", "customer.address.default_selected"))
    )
    assert uow.commits == 1
    assert uow.audit_logs.events[0].action == "customer.address.default_selected"
    assert uow.audit_logs.events[0].after_data == {"selected_as_default": True}
    assert_single_default(addresses)
    assert_single_default(addresses, 27)


def test_set_already_default_is_idempotent_and_not_audited():
    service, _, addresses, uow, trace = setup(row(41, default=True), row(42))
    selected = service.select_own_default_address(principal=principal(), address_id=41)
    assert selected.id == 41 and selected.is_default is True
    assert uow.rollbacks == 1 and uow.commits == 0
    assert uow.audit_logs.events == []
    assert ("clear_default", 17) not in trace
    assert ("flush",) not in trace
    assert_single_default(addresses)


@pytest.mark.parametrize("action", ["delete", "default"])
def test_unknown_and_foreign_owned_addresses_are_indistinguishable(action):
    service, _, addresses, uow, _ = setup(row(41, user_id=55, default=True))
    method = (
        service.delete_own_address if action == "delete" else service.select_own_default_address
    )
    for address_id in [41, 100500]:
        with pytest.raises(ResourceNotFoundError) as error:
            method(principal=principal(), address_id=address_id)
        assert error.value.code == "RESOURCE_NOT_FOUND"
        assert error.value.message == "Saved address was not found."
    assert uow.commits == 0 and uow.rollbacks == 2
    assert len(addresses.rows) == 1 and addresses.rows[0].is_default


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
@pytest.mark.parametrize("action", ["delete", "default"])
def test_staff_roles_denied_before_database_access(role, action):
    service, _, _, uow, trace = setup(row(41, default=True))
    method = (
        service.delete_own_address if action == "delete" else service.select_own_default_address
    )
    with pytest.raises(PermissionDeniedError):
        method(principal=principal(role=role), address_id=41)
    assert trace == []
    assert uow.commits == uow.rollbacks == 0


@pytest.mark.parametrize("action", ["delete", "default"])
def test_inactive_customer_denied_before_address_access(action):
    service, users, addresses, uow, trace = setup(row(41, default=True))
    users.active = False
    method = (
        service.delete_own_address if action == "delete" else service.select_own_default_address
    )
    with pytest.raises(ResourceNotFoundError):
        method(principal=principal(), address_id=41)
    assert trace == [("lock_user", 17), ("rollback",)]
    assert uow.commits == 0 and addresses.rows[0].is_default


@pytest.mark.parametrize("action", ["delete", "default"])
def test_commit_failure_rolls_back_address_and_audit(action):
    service, _, addresses, uow, _ = setup(row(41, default=True), row(42))
    uow.fail_on_commit = True
    method = (
        service.delete_own_address if action == "delete" else service.select_own_default_address
    )
    target = 41 if action == "delete" else 42
    with pytest.raises(RuntimeError, match="simulated commit failure"):
        method(principal=principal(), address_id=target)
    assert [(r.id, r.is_default) for r in addresses.rows] == [(41, True), (42, False)]
    assert uow.commits == 0 and uow.rollbacks == 1
    assert uow.audit_logs.events == []


@pytest.mark.parametrize("action", ["delete", "default"])
def test_flush_failure_rolls_back_address_and_audit(action):
    service, _, addresses, uow, _ = setup(row(41, default=True), row(42))
    uow.fail_on_flush = True
    method = (
        service.delete_own_address if action == "delete" else service.select_own_default_address
    )
    target = 41 if action == "delete" else 42
    with pytest.raises(RuntimeError, match="simulated database flush failure"):
        method(principal=principal(), address_id=target)
    assert [(r.id, r.is_default) for r in addresses.rows] == [(41, True), (42, False)]
    assert uow.rollbacks == 1 and uow.audit_logs.events == []


def test_audit_records_exclude_private_recipient_and_location_data():
    service, _, _, uow, _ = setup(row(41, default=True), row(42))
    service.select_own_default_address(principal=principal(), address_id=42)
    service.delete_own_address(principal=principal(), address_id=41)
    for event in uow.audit_logs.events:
        serialized = str(event.before_data) + str(event.after_data)
        assert "Private Name" not in serialized
        assert "Private Street" not in serialized
        assert "+880" not in serialized
        assert "Dhaka" not in serialized
