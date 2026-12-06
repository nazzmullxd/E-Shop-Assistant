"""Authoritative service-layer actor checks; callers own transaction and lock order."""
from __future__ import annotations

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.models.identity import User
from app.security.permissions import Permission, ensure_role_has_permissions
from app.services.errors import PermissionDeniedError
from app.services.sessions import AuthenticatedPrincipal


def active_actor(uow: SqlAlchemyUnitOfWork, principal: AuthenticatedPrincipal, *, lock: bool) -> User:
    """Re-read the actor from the database, never trust a stale principal role."""
    user_id = principal.user.id
    actor = (uow.users.get_by_id_for_update(user_id) if lock
             else uow.users.get_active_by_id(user_id))
    if actor is None or not actor.is_active:
        raise PermissionDeniedError()
    return actor


def authorized_actor(uow: SqlAlchemyUnitOfWork, principal: AuthenticatedPrincipal,
                     permission: Permission, *, lock: bool) -> User:
    actor = active_actor(uow, principal, lock=lock)
    ensure_role_has_permissions(actor.role, permission)
    return actor


def authorized_manager(uow: SqlAlchemyUnitOfWork, principal: AuthenticatedPrincipal,
                       permission: Permission, *, lock: bool) -> User:
    actor = authorized_actor(uow, principal, permission, lock=lock)
    if actor.role not in {"manager", "super_admin"}:
        raise PermissionDeniedError()
    return actor
