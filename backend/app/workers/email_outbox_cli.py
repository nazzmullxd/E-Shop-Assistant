"""Command-line entry point for the durable email-outbox worker."""

from __future__ import annotations

import argparse
import logging

from app.config import get_settings
from app.db.session import dispose_engine, get_session_factory
from app.workers.email_outbox import EmailOutboxWorker


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Process encrypted eShop Assistant email outbox messages"
    )
    parser.add_argument("--once", action="store_true", help="Process one batch and exit")
    parser.add_argument("--batch-size", type=int, help="Override the configured batch size")
    parser.add_argument("--poll-seconds", type=float, help="Override idle polling interval")
    parser.add_argument("--log-level", default=None)
    args = parser.parse_args()

    settings = get_settings()
    if args.batch_size is not None:
        settings.email_outbox_batch_size = args.batch_size
    if args.log_level:
        settings.log_level = args.log_level.upper()
    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    try:
        worker = EmailOutboxWorker(session_factory=get_session_factory(), settings=settings)
        if args.once:
            result = worker.process_batch()
            logging.getLogger(__name__).info(
                (
                    "Email outbox one-shot complete; claimed=%s sent=%s retried=%s "
                    "dead=%s lease_lost=%s"
                ),
                result.claimed,
                result.sent,
                result.retried,
                result.dead,
                result.lease_lost,
            )
        else:
            worker.run_forever(poll_seconds=args.poll_seconds)
        return 0
    finally:
        dispose_engine()


if __name__ == "__main__":
    raise SystemExit(main())
