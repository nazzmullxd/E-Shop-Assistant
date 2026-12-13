"""Move generated files and local reports to an archive outside the project."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE_DIRECTORIES = {
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".next",
    ".cache",
    ".turbo",
    "htmlcov",
    "coverage",
}
PRESERVED_DIRECTORIES = {".git", "node_modules", ".venv", ".vercel", "media-store"}


def generated_paths(root: Path) -> list[Path]:
    """Inspect project files without entering dependencies or private storage."""
    root = root.resolve()
    found = []
    for base, directories, files in os.walk(root, followlinks=False):
        parent = Path(base)
        for name in list(directories):
            path = parent / name
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                directories.remove(name)
            elif name in PRESERVED_DIRECTORIES:
                directories.remove(name)
            elif name in CACHE_DIRECTORIES or path == root / "reports":
                found.append(path)
                directories.remove(name)
        for name in files:
            path = parent / name
            if not path.is_symlink() and (
                name.endswith((".pyc", ".pyo", ".tsbuildinfo"))
                or name == ".coverage"
                or name.startswith(".coverage.")
            ):
                found.append(path)
    # Keep installed packages, but archive their disposable tool-cache directory.
    for relative in ("web/node_modules/.cache",):
        path = root / relative
        if path.exists() and path not in found:
            found.append(path)
    return sorted(found)


def archive_generated(root: Path, destination: Path) -> dict:
    root, destination = root.resolve(), destination.resolve()
    if destination.is_relative_to(root) or root.is_relative_to(destination):
        raise ValueError("Choose a new archive directory outside the project.")
    if destination.exists():
        raise FileExistsError("Archive destination already exists.")
    paths = generated_paths(root)
    records = []
    for path in paths:
        if not path.resolve().is_relative_to(root) or path.is_symlink():
            raise ValueError("Generated path escaped the project.")
        candidates = [path] if path.is_file() else path.rglob("*")
        for file in candidates:
            if file.is_file() and not file.is_symlink():
                if not file.resolve().is_relative_to(root):
                    raise ValueError("Archive member escaped the project.")
                records.append(
                    {
                        "path": file.relative_to(root).as_posix(),
                        "bytes": file.stat().st_size,
                        "sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
                    }
                )
    destination.mkdir(parents=True, exist_ok=False)
    manifest = {"project": root.name, "status": "planned", "files": records}
    manifest_path = destination / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    for path in paths:
        target = destination / path.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), str(target))
    # Retired packages may contain only stale bytecode. Remove their empty shells.
    directories = []
    for base, children, _ in os.walk(root, followlinks=False):
        children[:] = [
            name
            for name in children
            if name not in PRESERVED_DIRECTORIES
            and not (Path(base) / name).is_symlink()
            and (Path(base) / name).resolve().is_relative_to(root)
        ]
        directories.append(Path(base))
    for path in reversed(directories):
        if path != root and not any(path.iterdir()):
            path.rmdir()
    manifest["status"] = "complete"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {
        "archive": str(destination),
        "files": len(records),
        "bytes": sum(row["bytes"] for row in records),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List generated paths without moving them",
    )
    parser.add_argument("--archive-dir", type=Path, help="New destination outside this project")
    args = parser.parse_args()
    if args.dry_run:
        print("\n".join(path.relative_to(ROOT).as_posix() for path in generated_paths(ROOT)))
        return
    stamp = datetime.now(timezone(timedelta(hours=6))).strftime("%Y-%m-%d_%H-%M-%S")
    destination = args.archive_dir or ROOT.parent / f"{ROOT.name}-archives" / stamp
    print(json.dumps(archive_generated(ROOT, destination), indent=2))


if __name__ == "__main__":
    main()
