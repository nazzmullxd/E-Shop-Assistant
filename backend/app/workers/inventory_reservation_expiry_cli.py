"""Expire stale pending COD orders and their FEFO holds in one transaction.

Run manually or from an external scheduler against the intended database.
The worker cancels an order only when every order-item reservation group is
terminally due; malformed or partially-live reservation groups are skipped.
"""

from __future__ import annotations

import argparse
import logging

from app.db.session import dispose_engine, get_session_factory
from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.services.order_management import OrderManagementService


def main() -> int:
    parser = argparse.ArgumentParser(description="Expire due pending COD orders once")
    parser.add_argument(
        "--limit", type=int, default=100, help="Maximum stale pending orders examined (1–1000)"
    )
    args = parser.parse_args()
    if not 1 <= args.limit <= 1000:
        parser.error("--limit must be 1–1000")
    try:
        with get_session_factory()() as session:
            uow = SqlAlchemyUnitOfWork(session)
            try:
                result = OrderManagementService(uow).expire_due_pending_orders(limit=args.limit)
            except Exception:
                uow.rollback()
                raise
            logging.getLogger(__name__).info(
                "Expired %s pending order(s); skipped %s inconsistent/not-yet-due order(s)",
                result.expired_orders,
                result.skipped_orders,
            )
        return 0
    finally:
        dispose_engine()


if __name__ == "__main__":
    raise SystemExit(main())
