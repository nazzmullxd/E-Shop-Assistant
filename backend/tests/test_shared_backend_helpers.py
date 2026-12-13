"""Regression tests for shared service authorization and HTTP presentation."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from starlette.requests import Request
from starlette.responses import Response

from app.api.http import direct_peer_ip, pagination_meta, private_response
from app.errors import AppError, PermissionDeniedError, ResourceNotFoundError
from app.security.permissions import Permission
from app.services.authorization import active_actor, authorized_actor
from app.services.catalog_admin import require_product
from app.services.inventory_common import check_quantity_unit, validate_idempotency_key


@pytest.mark.parametrize("lock", [False, True])
def test_authorization_checks_current_role_and_preserves_lock(lock):
    users = Mock()
    actor = SimpleNamespace(id=7, role="manager", is_active=True)
    users.get_active_by_id.return_value = actor
    users.get_by_id_for_update.return_value = actor
    uow = SimpleNamespace(users=users)
    principal = SimpleNamespace(user=SimpleNamespace(id=7, role="customer"))
    assert authorized_actor(uow, principal, Permission.CATALOG_PRODUCTS_READ, lock=lock) is actor
    if lock:
        users.get_by_id_for_update.assert_called_once_with(7)
        users.get_active_by_id.assert_not_called()
    else:
        users.get_active_by_id.assert_called_once_with(7)
        users.get_by_id_for_update.assert_not_called()
    actor.role = "customer"
    with pytest.raises(PermissionDeniedError):
        authorized_actor(uow, principal, Permission.CATALOG_PRODUCTS_READ, lock=lock)


@pytest.mark.parametrize("actor", [None, SimpleNamespace(is_active=False)])
@pytest.mark.parametrize("lock", [False, True])
def test_inactive_or_missing_actor_denied(actor, lock):
    users = Mock()
    users.get_active_by_id.return_value = actor
    users.get_by_id_for_update.return_value = actor
    with pytest.raises(PermissionDeniedError):
        active_actor(
            SimpleNamespace(users=users), SimpleNamespace(user=SimpleNamespace(id=7)), lock=lock
        )


@pytest.mark.parametrize(
    "client, expected",
    [
        (None, None),
        (("not-an-ip", 3), None),
        (("127.0.0.1", 3), "127.0.0.1"),
        (("2001:0db8::1", 3), "2001:db8::1"),
    ],
)
def test_direct_peer_ignores_forwarded_headers(client, expected):
    request = Request(
        {"type": "http", "client": client, "headers": [(b"x-forwarded-for", b"192.0.2.1")]}
    )
    assert direct_peer_ip(request) == expected


def test_private_headers_preserve_other_headers():
    response = Response(headers={"X-Request-ID": "abc"})
    private_response(response)
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.headers["Pragma"] == "no-cache"
    assert response.headers["X-Request-ID"] == "abc"


@pytest.mark.parametrize(
    "page,total,pages,next_page,prev_page",
    [
        (1, 0, 0, False, False),
        (2, 0, 0, False, False),
        (1, 21, 2, True, False),
        (2, 21, 2, False, True),
        (3, 21, 2, False, True),
    ],
)
def test_pagination_preserves_empty_and_out_of_range_behavior(
    page, total, pages, next_page, prev_page
):
    result = pagination_meta(page, 20, total)
    assert (result.total_pages, result.has_next, result.has_previous) == (
        pages,
        next_page,
        prev_page,
    )


@pytest.mark.parametrize("lock", [False, True])
def test_product_lookup_preserves_lock_and_not_found(lock):
    repo = Mock()
    product = object()
    repo.get_admin_detail.return_value = product
    uow = SimpleNamespace(products=repo)
    assert require_product(uow, 9, lock=lock) is product
    repo.get_admin_detail.assert_called_once_with(9, for_update=lock)
    repo.get_admin_detail.return_value = None
    with pytest.raises(ResourceNotFoundError):
        require_product(uow, 9, lock=lock)


def test_inventory_shared_validators_preserve_contract():
    assert validate_idempotency_key("receipt-123") == "receipt-123"
    with pytest.raises(AppError) as exc:
        validate_idempotency_key("short")
    assert exc.value.code == "INVALID_IDEMPOTENCY_KEY"
    check_quantity_unit(Decimal("1.25"), True)
    check_quantity_unit(Decimal("2.00"), False)
    with pytest.raises(AppError) as exc:
        check_quantity_unit(Decimal("1.25"), False)
    assert exc.value.code == "INVALID_STOCK_QUANTITY"


@pytest.mark.parametrize("replayed,expected_status", [(False, 201), (True, 200)])
def test_idempotent_write_response_preserves_http_contract(replayed, expected_status):
    from app.api.http import idempotent_write_response

    response = Response(headers={"X-Request-ID": "abc"})
    idempotent_write_response(response, replayed)
    assert response.status_code == expected_status
    assert response.headers["Idempotent-Replayed"] == str(replayed).lower()
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.headers["Pragma"] == "no-cache"
    assert response.headers["X-Request-ID"] == "abc"


def test_named_pagination_contracts_reuse_calculation():
    from app.schemas.authentication import AuthenticationAuditPagination, SessionPaginationMeta
    from app.schemas.delivery import CustomerAddressPagination
    from app.schemas.staff import StaffPaginationMeta

    for model in (
        AuthenticationAuditPagination,
        SessionPaginationMeta,
        CustomerAddressPagination,
        StaffPaginationMeta,
    ):
        for page, total in ((1, 0), (2, 0), (1, 21), (2, 21), (3, 21)):
            result = pagination_meta(page, 20, total, model)
            assert type(result) is model
            assert result.model_dump() == pagination_meta(page, 20, total).model_dump()


def test_no_store_response_keeps_distinct_cache_contract():
    from app.api.http import no_store_response

    response = Response(headers={"X-Request-ID": "abc"})
    no_store_response(response)
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Pragma"] == "no-cache"
    assert response.headers["X-Request-ID"] == "abc"


@pytest.mark.parametrize("error", [ValueError("invalid"), ResourceNotFoundError("Order")])
def test_shared_rollback_preserves_original_exception(error):
    from app.errors import rollback_on_error

    uow = Mock()
    with pytest.raises(type(error)) as caught:
        with rollback_on_error(uow):
            raise error
    assert caught.value is error
    uow.rollback.assert_called_once_with()
    uow.commit.assert_not_called()


def test_shared_rollback_does_not_commit_or_rollback_success():
    from app.errors import rollback_on_error

    uow = Mock()
    with rollback_on_error(uow):
        uow.commit()
    uow.commit.assert_called_once_with()
    uow.rollback.assert_not_called()
