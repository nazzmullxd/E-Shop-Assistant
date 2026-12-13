"""Operator-triggered orphan reconciliation for local product-image objects.

Default mode is read-only. --apply deletes managed files only when their keys
are absent from DB and file mtime is older than the grace period. Run after a
verified backup; never modify unknown/legacy keys.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from app.config import get_settings
from app.db.session import get_session_factory
from app.repositories.catalog import ProductImageRepository
from app.services.media_storage import LocalMediaStore


def reconcile(
    store: LocalMediaStore,
    referenced: set[str],
    *,
    apply: bool = False,
    min_age_seconds: int = 86400,
    now: float | None = None,
) -> list[str]:
    if min_age_seconds < 3600:
        raise ValueError("The orphan cleanup grace period must be at least one hour")
    now = time.time() if now is None else now
    orphans = []
    for key, path in store.list_managed_files():
        if key not in referenced and now - path.stat().st_mtime >= min_age_seconds:
            orphans.append(key)
            if apply:
                store.delete(key)
    return orphans


def main() -> None:
    parser = argparse.ArgumentParser(description="Find or delete aged, unreferenced product images")
    parser.add_argument("--apply", action="store_true", help="Delete qualifying orphan objects")
    parser.add_argument("--grace-hours", type=int, default=24, help="Minimum object age (>=1 hour)")
    args = parser.parse_args()
    if args.grace_hours < 1:
        parser.error("--grace-hours must be at least 1")
    with get_session_factory()() as session:
        referenced = ProductImageRepository(session).all_managed_keys()
    root = Path(get_settings().media_storage_root)
    matches = reconcile(
        LocalMediaStore(root), referenced, apply=args.apply, min_age_seconds=args.grace_hours * 3600
    )
    print(
        f"{'Deleted' if args.apply else 'Detected'} {len(matches)} orphan objects "
        f"(grace={args.grace_hours} h)"
    )
    for key in matches:
        print(key)


if __name__ == "__main__":
    main()
