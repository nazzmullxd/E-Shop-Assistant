"""Prepare private configuration for a new loopback-only Compose demo.

Does not install packages, start containers, create accounts or migrate data.
"""

from __future__ import annotations

import argparse
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def prepare_compose_env(directory: Path) -> bool:
    target = directory / ".env"
    if target.exists() or target.is_symlink():
        return False
    template = (directory / ".env.example").read_text(encoding="utf-8")
    replacements = {
        "CHANGE_ME_DB_PASSWORD": secrets.token_hex(24),
        "CHANGE_ME_RANDOM_64_CHAR_SECRET": secrets.token_hex(32),
    }
    for placeholder, value in replacements.items():
        if placeholder not in template:
            raise ValueError("Expected local configuration placeholder missing.")
        template = template.replace(placeholder, value)
    template = (
        "\n".join(line for line in template.splitlines() if not line.startswith("# DEMO ONLY:"))
        + "\n"
    )
    if "CHANGE_ME" in template:
        raise ValueError("Unresolved configuration placeholders; review the example.")
    # Exclusive creation also protects against concurrent setup and symlink races.
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(template)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    if prepare_compose_env(ROOT / "deploy" / "local"):
        print("Created private deploy/local/.env for local demo. Review before starting.")
    else:
        print("Existing deploy/local/.env preserved. Review it; no credentials changed.")
    print("Next: review the npm lockfile, then follow docs/DEVELOPMENT.md.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
