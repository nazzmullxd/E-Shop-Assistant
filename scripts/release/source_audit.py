#!/usr/bin/env python3
"""Check current route coverage and files eligible for publication, without network or DB calls."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
ROUTES = ROOT / "web/tests/fixtures/routes.json"
GENERATED = {
    ".git",
    ".vercel",
    "node_modules",
    ".next",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".venv",
    ".cache",
    ".turbo",
    "coverage",
    "htmlcov",
}
ARCHIVES = (".zip", ".7z", ".tar", ".tar.gz", ".tgz", ".rar")


def publication_violations(paths: list[str]) -> list[str]:
    problems = []
    for name in paths:
        path = PurePosixPath(name)
        parts = path.parts
        if (
            path.is_absolute()
            or ".." in parts
            or chr(92) in name
            or any(part in GENERATED or part in {"archives", "legacy"} for part in parts)
            or name.startswith(("docs/history/", "backend/media-store/", "reports/"))
            or path.name == ".coverage"
            or path.name.startswith(".coverage.")
            or name.lower().endswith(ARCHIVES + (".tsbuildinfo", ".pyc", ".pyo", ".log"))
            or (path.name.startswith(".env") and path.name != ".env.example")
            or path.suffix.lower() in {".key", ".pem", ".p12", ".pfx"}
        ):
            problems.append(name)
    return sorted(problems)


def eligible_files() -> list[str]:
    if (ROOT / ".git").exists():
        result = subprocess.run(
            ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
        )
        return result.stdout.decode("utf-8").rstrip("\0").split("\0") if result.stdout else []
    return [
        p.relative_to(ROOT).as_posix()
        for p in ROOT.rglob("*")
        if p.is_file() and not any(part in GENERATED for part in p.relative_to(ROOT).parts)
    ]


def audit() -> dict:
    routes = json.loads(ROUTES.read_text(encoding="utf-8"))
    paths = [row["source"] for row in routes]
    urls = [row["next"] for row in routes]
    actual = {
        p.relative_to(ROOT / "web").as_posix() for p in (ROOT / "web/src/app").rglob("page.tsx")
    }
    missing = sorted(path for path in paths if not (ROOT / "web" / path).is_file())
    unlisted = sorted(actual - set(paths))
    duplicates = len(paths) != len(set(paths)) or len(urls) != len(set(urls))
    violations = publication_violations(eligible_files())
    return {
        "current_routes": len(routes),
        "missing_page_files": missing,
        "unlisted_page_files": unlisted,
        "duplicate_routes": duplicates,
        "publication_violations": violations,
        "passed": not missing and not unlisted and not duplicates and not violations,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json-output")
    args = parser.parse_args()
    report = audit()
    encoded = json.dumps(report, indent=2) + "\n"
    print(encoded, end="")
    if args.json_output:
        Path(args.json_output).write_text(encoded, encoding="utf-8")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
