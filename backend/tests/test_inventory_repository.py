"""Proves the repository uses PostgreSQL row locking and deterministic FEFO."""
from sqlalchemy.dialects import postgresql
from app.models.inventory import InventoryReservation
from app.repositories.inventory import InventoryAllocationRepository


def _sql(statement):
    return str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


class SpySession:
    def __init__(self):
        self.statements = []

    def scalar(self, statement):
        self.statements.append(_sql(statement))
        return None

    def scalars(self, statement):
        self.statements.append(_sql(statement))
        return self

    def execute(self, statement):
        self.statements.append(_sql(statement))
        return self

    def all(self):
        return []

    def add(self, obj):
        pass


def test_order_and_reservation_locks_use_for_update():
    session = SpySession()
    repo = InventoryAllocationRepository(session)
    repo.lock_order(21)
    repo.lock_item_reservations(11)
    repo.lock_reservation(14)
    assert len(session.statements) == 3
    assert all("FOR UPDATE" in sql for sql in session.statements)
    assert "orders.id = 21" in session.statements[0]
    assert "inventory_reservations.order_item_id = 11" in session.statements[1]


def test_fefo_order_and_stable_sorted_due_candidates():
    session = SpySession()
    repo = InventoryAllocationRepository(session)
    repo.candidate_batch_ids(8)
    repo.due_reservation_candidates(__import__("datetime").datetime(2026, 11, 19, tzinfo=__import__("datetime").timezone.utc), 100)
    assert "expiry_date ASC NULLS LAST" in session.statements[0]
    assert "inventory_batches.id ASC" in session.statements[0]
    assert "inventory_reservations.status = 'reserved'" in session.statements[1]
    assert "GROUP BY inventory_reservations.order_item_id" in session.statements[1]
    assert "HAVING max(inventory_reservations.expires_at)" in session.statements[1]
    assert "ORDER BY min(inventory_reservations.expires_at), inventory_reservations.order_item_id" in session.statements[1]
    assert "LIMIT 100" in session.statements[1]


def test_uow_exposes_internal_allocation_repository_without_new_routes():
    from app.db.unit_of_work import SqlAlchemyUnitOfWork
    assert "inventory_allocations" in SqlAlchemyUnitOfWork.__init__.__code__.co_names
