from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.errors import (
    BusinessConflictError,
    InvalidStaffInvitationError,
    PermissionDeniedError,
)
from app.security.tokens import hash_staff_invitation_token
from app.services.staff_administration import StaffAdministrationService


class FakeUserRepository:
    def __init__(self, users=None):
        self.users = {user.id: user for user in (users or [])}
        self.added = []
        self.next_id = max(self.users, default=0) + 1
        self.locks = 0
        self.active_super_admin_count_override = None

    def lock_staff_administration(self):
        self.locks += 1

    def lock_email_address(self, email):
        return None

    def get_by_id_for_update(self, user_id):
        return self.users.get(user_id)

    def get_active_by_id(self, user_id):
        user = self.users.get(user_id)
        return user if user and user.is_active else None

    def get_staff_by_id_for_update(self, user_id):
        user = self.users.get(user_id)
        if user and user.role in {"support", "inventory", "manager", "super_admin"}:
            return user
        return None

    def get_by_email(self, email):
        return next((u for u in self.users.values() if (u.email or "").lower() == email), None)

    def get_by_username(self, username):
        return next(
            (u for u in self.users.values() if (u.username or "").lower() == username), None
        )

    def add(self, user):
        user.id = self.next_id
        self.next_id += 1
        self.users[user.id] = user
        self.added.append(user)
        return user

    def count_active_super_admins(self):
        if self.active_super_admin_count_override is not None:
            return self.active_super_admin_count_override
        return sum(1 for u in self.users.values() if u.role == "super_admin" and u.is_active)

    def count_super_admins(self):
        return sum(1 for u in self.users.values() if u.role == "super_admin")

    def list_staff(self, **kwargs):
        staff = [
            u
            for u in self.users.values()
            if u.role in {"support", "inventory", "manager", "super_admin"}
        ]
        role = kwargs.get("role")
        active = kwargs.get("is_active")
        search = kwargs.get("search")
        if role:
            staff = [u for u in staff if u.role == role]
        if active is not None:
            staff = [u for u in staff if u.is_active is active]
        if search:
            term = search.lower()
            staff = [
                u
                for u in staff
                if term in u.full_name.lower()
                or term in (u.email or "").lower()
                or term in (u.username or "").lower()
            ]
        staff.sort(key=lambda u: (u.created_at, u.id), reverse=True)
        total = len(staff)
        offset, limit = kwargs["offset"], kwargs["limit"]
        return staff[offset : offset + limit], total


class FakeCustomerEmailChangeRepository:
    def __init__(self):
        self.pending = []

    def get_pending_by_email_for_update(self, *, email):
        return next(
            (
                item
                for item in self.pending
                if item.requested_email.lower() == email.lower()
                and item.consumed_at is None
                and item.revoked_at is None
            ),
            None,
        )

    def revoke_expired_for_email(self, *, email, revoked_at):
        count = 0
        for item in self.pending:
            if (
                item.requested_email.lower() == email.lower()
                and item.consumed_at is None
                and item.revoked_at is None
                and item.expires_at <= revoked_at
            ):
                item.revoked_at = revoked_at
                count += 1
        return count


class FakeInvitationRepository:
    def __init__(self):
        self.items = []
        self.next_id = 1

    def add(self, invitation):
        invitation.id = self.next_id
        self.next_id += 1
        self.items.append(invitation)
        return invitation

    def revoke_pending_for_user(self, *, user_id, revoked_at):
        count = 0
        for item in self.items:
            if item.user_id == user_id and item.accepted_at is None and item.revoked_at is None:
                item.revoked_at = revoked_at
                count += 1
        return count

    def get_by_hash(self, token_hash):
        return next((item for item in self.items if item.token_hash == token_hash), None)

    def get_by_hash_for_update(self, token_hash):
        return self.get_by_hash(token_hash)

    def has_pending_for_user(self, *, user_id, now):
        return any(
            item.user_id == user_id
            and item.accepted_at is None
            and item.revoked_at is None
            and item.expires_at > now
            for item in self.items
        )

    def has_invitation_history(self, *, user_id):
        return any(item.user_id == user_id for item in self.items)


class FakeSessionRepository:
    def __init__(self):
        self.revoked = []

    def revoke_all_active_for_user(self, *, user_id, revoked_at):
        self.revoked.append((user_id, revoked_at))
        return 2


class FakeAuditRepository:
    def __init__(self):
        self.items = []

    def add(self, item):
        self.items.append(item)
        return item


class FakeUow:
    def __init__(self, users):
        self.users = FakeUserRepository(users)
        self.staff_invitations = FakeInvitationRepository()
        self.customer_email_change_requests = FakeCustomerEmailChangeRepository()
        self.user_sessions = FakeSessionRepository()
        self.audit_logs = FakeAuditRepository()
        self.commits = 0
        self.rollbacks = 0
        self.flushes = 0
        self.events = []

    def flush(self):
        self.flushes += 1

    def commit(self):
        self.events.append("commit")
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakePasswords:
    def hash_password(self, password):
        return f"argon2id-test::{password}"


@pytest.fixture
def actor():
    return SimpleNamespace(
        id=1,
        full_name="Root Administrator",
        username="root.admin",
        email="root@example.com",
        role="super_admin",
        is_active=True,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        email_verified_at=datetime.now(UTC),
    )


def make_service(users):
    uow = FakeUow(users)
    service = StaffAdministrationService(
        uow=uow, passwords=FakePasswords(), invitation_ttl=timedelta(hours=48), email_outbox=Mock()
    )
    return service, uow


def test_create_staff_creates_inactive_account_and_hashed_one_time_invitation(actor):
    service, uow = make_service([actor])
    result = service.create_staff(
        actor_id=actor.id,
        full_name="  Stock   Operator ",
        username=" Stock.Operator ",
        email=" STOCK@Example.COM ",
        phone=" +8801700000000 ",
        role="inventory",
        ip_address="127.0.0.1",
    )

    staff = result.staff
    invitation = uow.staff_invitations.items[0]
    assert staff.id == 2
    assert staff.full_name == "Stock Operator"
    assert staff.username == "stock.operator"
    assert staff.email == "stock@example.com"
    assert staff.phone == "+8801700000000"
    assert staff.role == "inventory"
    assert staff.is_active is False
    assert staff.email_verified_at is None
    assert staff.password_hash.startswith("argon2id-test::")
    assert result.invitation_token.startswith("si_")
    assert invitation.token_hash == hash_staff_invitation_token(result.invitation_token)
    assert invitation.token_hash != result.invitation_token
    assert uow.commits == 1
    assert uow.audit_logs.items[0].action == "staff.created"
    assert "password" not in str(uow.audit_logs.items[0].after_data).lower()


def test_staff_creation_rejects_duplicate_email_or_username(actor):
    existing = SimpleNamespace(
        id=2,
        full_name="Existing",
        username="stock.operator",
        email="stock@example.com",
        role="inventory",
        is_active=True,
    )
    service, uow = make_service([actor, existing])
    with pytest.raises(BusinessConflictError):
        service.create_staff(
            actor_id=actor.id,
            full_name="New",
            username="stock.operator",
            email="new@example.com",
            phone=None,
            role="support",
        )
    assert not uow.users.added
    assert uow.rollbacks == 1


def test_non_super_admin_cannot_manage_staff():
    manager = SimpleNamespace(id=3, role="manager", is_active=True)
    service, _ = make_service([manager])
    with pytest.raises(PermissionDeniedError):
        service.list_staff(actor_id=manager.id)


def test_create_staff_rejects_customer_role(actor):
    service, uow = make_service([actor])
    with pytest.raises(BusinessConflictError):
        service.create_staff(
            actor_id=actor.id,
            full_name="Customer",
            username="customer.one",
            email="customer@example.com",
            phone=None,
            role="customer",
        )
    assert uow.rollbacks == 0


def test_staff_list_filters_and_paginates(actor):
    support = SimpleNamespace(
        id=2,
        full_name="Support One",
        username="support.one",
        email="support@example.com",
        role="support",
        is_active=True,
        created_at=datetime.now(UTC),
    )
    inventory = SimpleNamespace(
        id=3,
        full_name="Stock One",
        username="stock.one",
        email="stock@example.com",
        role="inventory",
        is_active=False,
        created_at=datetime.now(UTC),
    )
    service, _ = make_service([actor, support, inventory])
    result = service.list_staff(
        actor_id=actor.id, role="inventory", is_active=False, page=1, page_size=10
    )
    assert result.total == 1
    assert result.items == [inventory]


def test_staff_role_change_revokes_sessions_and_audits(actor):
    target = SimpleNamespace(
        id=2,
        full_name="Support User",
        username="support.user",
        email="support@example.com",
        role="support",
        is_active=True,
        updated_at=datetime.now(UTC),
    )
    service, uow = make_service([actor, target])
    result = service.update_staff_role(
        actor_id=actor.id, staff_id=target.id, new_role="manager", ip_address="127.0.0.1"
    )
    assert result.staff.role == "manager"
    assert uow.user_sessions.revoked[0][0] == target.id
    assert uow.audit_logs.items[0].action == "staff.role_changed"
    assert uow.commits == 1


def test_super_admin_cannot_change_own_role(actor):
    service, uow = make_service([actor])
    with pytest.raises(BusinessConflictError, match="own staff role"):
        service.update_staff_role(actor_id=actor.id, staff_id=actor.id, new_role="manager")
    assert uow.commits == 0


def test_last_active_super_admin_cannot_be_demoted(actor):
    target = SimpleNamespace(
        id=2,
        full_name="Second Root",
        username="root.two",
        email="root2@example.com",
        role="super_admin",
        is_active=True,
        updated_at=datetime.now(UTC),
    )
    service, uow = make_service([actor, target])
    uow.users.active_super_admin_count_override = 1
    with pytest.raises(BusinessConflictError, match="last active Super Admin"):
        service.update_staff_role(actor_id=actor.id, staff_id=target.id, new_role="manager")
    assert target.role == "super_admin"
    assert uow.rollbacks == 1


def test_last_active_super_admin_cannot_be_deactivated(actor):
    target = SimpleNamespace(
        id=2,
        full_name="Second Root",
        username="root.two",
        email="root2@example.com",
        role="super_admin",
        is_active=True,
        updated_at=datetime.now(UTC),
    )
    service, uow = make_service([actor, target])
    uow.users.active_super_admin_count_override = 1
    with pytest.raises(BusinessConflictError, match="last active Super Admin"):
        service.set_staff_active(actor_id=actor.id, staff_id=target.id, is_active=False)
    assert target.is_active is True
    assert uow.rollbacks == 1


def test_super_admin_cannot_deactivate_self(actor):
    service, uow = make_service([actor])
    with pytest.raises(BusinessConflictError, match="own account"):
        service.set_staff_active(actor_id=actor.id, staff_id=actor.id, is_active=False)
    assert uow.commits == 0


def test_deactivation_revokes_sessions_and_audits(actor):
    target = SimpleNamespace(
        id=2,
        full_name="Manager",
        username="manager.one",
        email="manager@example.com",
        role="manager",
        is_active=True,
        updated_at=datetime.now(UTC),
    )
    service, uow = make_service([actor, target])
    service.set_staff_active(actor_id=actor.id, staff_id=target.id, is_active=False)
    assert target.is_active is False
    assert uow.user_sessions.revoked[0][0] == target.id
    assert uow.audit_logs.items[0].action == "staff.deactivated"
    assert uow.commits == 1


def test_pending_invitation_cannot_be_manually_activated(actor):
    target = SimpleNamespace(
        id=2,
        full_name="New Staff",
        username="new.staff",
        email="new@example.com",
        role="support",
        is_active=False,
        email_verified_at=None,
        updated_at=datetime.now(UTC),
    )
    service, uow = make_service([actor, target])
    token = "si_" + "a" * 64
    uow.staff_invitations.add(
        SimpleNamespace(
            user_id=target.id,
            token_hash=hash_staff_invitation_token(token),
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            accepted_at=None,
            revoked_at=None,
        )
    )
    with pytest.raises(BusinessConflictError, match="accept the pending invitation"):
        service.set_staff_active(actor_id=actor.id, staff_id=target.id, is_active=True)
    assert target.is_active is False


def test_pending_invitation_can_be_cancelled(actor):
    target = SimpleNamespace(
        id=2,
        full_name="New Staff",
        username="new.staff",
        email="new@example.com",
        role="support",
        is_active=False,
        email_verified_at=None,
        updated_at=datetime.now(UTC),
    )
    service, uow = make_service([actor, target])
    token = "si_" + "b" * 64
    uow.staff_invitations.add(
        SimpleNamespace(
            user_id=target.id,
            token_hash=hash_staff_invitation_token(token),
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            accepted_at=None,
            revoked_at=None,
        )
    )
    service.set_staff_active(actor_id=actor.id, staff_id=target.id, is_active=False)
    assert uow.staff_invitations.items[0].revoked_at is not None
    assert uow.audit_logs.items[0].action == "staff.invitation_cancelled"


def test_resend_invitation_revokes_old_token_and_creates_new_one(actor):
    service, uow = make_service([actor])
    first = service.create_staff(
        actor_id=actor.id,
        full_name="New Staff",
        username="new.staff",
        email="new@example.com",
        phone=None,
        role="support",
    )
    second = service.resend_invitation(actor_id=actor.id, staff_id=first.staff.id)
    assert second.invitation_token != first.invitation_token
    assert uow.staff_invitations.items[0].revoked_at is not None
    assert uow.staff_invitations.items[1].revoked_at is None
    assert uow.audit_logs.items[-1].action == "staff.invitation_resent"


def test_accept_invitation_activates_staff_and_sets_password(actor):
    service, uow = make_service([actor])
    created = service.create_staff(
        actor_id=actor.id,
        full_name="New Staff",
        username="new.staff",
        email="new@example.com",
        phone=None,
        role="inventory",
    )
    staff = created.staff
    accepted = service.accept_invitation(
        raw_token=created.invitation_token,
        new_password="strong-initial-password-42",
    )
    invitation = uow.staff_invitations.items[0]
    assert accepted.id == staff.id
    assert staff.is_active is True
    assert staff.email_verified_at is not None
    assert staff.password_hash == "argon2id-test::strong-initial-password-42"
    assert invitation.accepted_at is not None
    assert uow.audit_logs.items[-1].action == "staff.invitation_accepted"
    assert uow.commits == 2


def test_staff_invitation_is_one_time(actor):
    service, _ = make_service([actor])
    created = service.create_staff(
        actor_id=actor.id,
        full_name="New Staff",
        username="new.staff",
        email="new@example.com",
        phone=None,
        role="support",
    )
    service.accept_invitation(
        raw_token=created.invitation_token, new_password="strong-password-123"
    )
    with pytest.raises(InvalidStaffInvitationError):
        service.accept_invitation(
            raw_token=created.invitation_token, new_password="strong-password-456"
        )


def test_expired_staff_invitation_is_rejected(actor):
    service, uow = make_service([actor])
    created = service.create_staff(
        actor_id=actor.id,
        full_name="New Staff",
        username="new.staff",
        email="new@example.com",
        phone=None,
        role="support",
    )
    uow.staff_invitations.items[0].expires_at = datetime.now(UTC) - timedelta(seconds=1)
    with pytest.raises(InvalidStaffInvitationError):
        service.accept_invitation(
            raw_token=created.invitation_token, new_password="strong-password-123"
        )


def test_invalid_staff_invitation_does_not_activate_account(actor):
    service, _ = make_service([actor])
    with pytest.raises(InvalidStaffInvitationError):
        service.accept_invitation(raw_token="si_" + "z" * 64, new_password="strong-password-123")


def test_acceptance_serializes_with_staff_administration_lock(actor):
    service, uow = make_service([actor])
    created = service.create_staff(
        actor_id=actor.id,
        full_name="New Staff",
        username="new.staff",
        email="new@example.com",
        phone=None,
        role="super_admin",
    )
    service.accept_invitation(
        raw_token=created.invitation_token, new_password="strong-password-123"
    )
    assert uow.users.locks >= 2


def test_first_super_admin_bootstrap_creates_verified_active_account(actor):
    from app.services.super_admin_bootstrap import SuperAdminBootstrapService

    service, uow = make_service([])
    created = SuperAdminBootstrapService(uow=uow, passwords=FakePasswords()).bootstrap(
        full_name=" First   Administrator ",
        username=" Root.Admin ",
        email=" ROOT@example.com ",
        password="strong-first-admin-password-42",
    )
    assert created.role == "super_admin"
    assert created.is_active is True
    assert created.email_verified_at is not None
    assert created.username == "root.admin"
    assert created.email == "root@example.com"
    assert created.password_hash == "argon2id-test::strong-first-admin-password-42"
    assert uow.audit_logs.items[0].action == "staff.super_admin_bootstrapped"
    assert uow.audit_logs.items[0].actor_user_id is None
    assert uow.commits == 1


def test_first_super_admin_bootstrap_is_one_time(actor):
    from app.services.super_admin_bootstrap import SuperAdminBootstrapService

    service, uow = make_service([actor])
    with pytest.raises(BusinessConflictError, match="already exists"):
        SuperAdminBootstrapService(uow=uow, passwords=FakePasswords()).bootstrap(
            full_name="Another Root",
            username="root.two",
            email="root2@example.com",
            password="strong-first-admin-password-42",
        )
    assert uow.commits == 0
    assert uow.rollbacks == 1


def test_pending_super_admin_invitation_does_not_count_as_active_super_admin(actor):
    service, uow = make_service([actor])
    created = service.create_staff(
        actor_id=actor.id,
        full_name="Second Administrator",
        username="root.second",
        email="root.second@example.com",
        phone=None,
        role="super_admin",
    )
    assert created.staff.is_active is False
    assert uow.users.count_active_super_admins() == 1


def test_cancelled_staff_invitation_cannot_be_accepted(actor):
    service, uow = make_service([actor])
    created = service.create_staff(
        actor_id=actor.id,
        full_name="New Staff",
        username="new.staff",
        email="new@example.com",
        phone=None,
        role="support",
    )
    service.set_staff_active(actor_id=actor.id, staff_id=created.staff.id, is_active=False)
    with pytest.raises(InvalidStaffInvitationError):
        service.accept_invitation(
            raw_token=created.invitation_token, new_password="strong-password-123"
        )
    assert created.staff.is_active is False


class RecordingEmailOutbox:
    def enqueue(self, uow, **kwargs):
        uow.events.append(("outbox", kwargs))


def test_staff_invitation_email_is_staged_in_staff_creation_transaction(actor):
    uow = FakeUow([actor])
    service = StaffAdministrationService(
        uow=uow,
        passwords=FakePasswords(),
        email_outbox=RecordingEmailOutbox(),
    )
    result = service.create_staff(
        actor_id=actor.id,
        full_name="Support Agent",
        username="support.agent",
        email="support@example.com",
        phone=None,
        role="support",
    )
    assert result.invitation_token
    assert uow.events[0][0] == "outbox"
    assert uow.events[0][1]["template"] == "staff_invitation"
    assert uow.events[0][1]["token"] == result.invitation_token
    assert uow.events[-1] == "commit"


def test_staff_provisioning_cannot_claim_a_pending_customer_email_change_address(actor):
    service, uow = make_service([actor])
    pending = SimpleNamespace(
        requested_email="reserved@example.com",
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        consumed_at=None,
        revoked_at=None,
    )
    uow.customer_email_change_requests.pending.append(pending)

    with pytest.raises(BusinessConflictError):
        service.create_staff(
            actor_id=actor.id,
            full_name="New Support",
            username="new.support",
            email="reserved@example.com",
            phone=None,
            role="support",
        )

    assert not uow.users.added
    assert uow.rollbacks == 1
