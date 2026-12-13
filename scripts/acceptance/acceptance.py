#!/usr/bin/env python3
"""Project acceptance runner. Safe defaults: no account, DB or deployment mutations.

`source` runs regression checks; `build` executes npm ci/lint/typecheck/build (needs a
reviewed lockfile and registry access); `stack` validates the Compose model and does
read-only HTTP smoke against an already-running disposable stack. A passing report
is NOT production authorization: browser, rollback, and ops gates need real evidence.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "web"
COMPOSE = ROOT / "deploy/local/compose.yaml"
ENV_FILE = ROOT / "deploy/local/.env"


def lockfile_check(
    package_path: Path = FRONTEND / "package.json", lock_path: Path = FRONTEND / "package-lock.json"
) -> tuple[bool, str]:
    """Refuse missing, invalid, incomplete or manifest-mismatched npm locks."""
    if not lock_path.is_file():
        return (
            False,
            (
                "Missing reviewed package-lock.json. Generate online and commit it; do "
                "not fabricate one."
            ),
        )
    try:
        package = json.loads(package_path.read_text(encoding="utf-8"))
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return False, "Unreadable or invalid package manifest/lockfile."
    if not isinstance(package, dict) or not isinstance(lock, dict):
        return False, "Package manifest and lockfile must be JSON objects."
    for field in ("dependencies", "devDependencies"):
        deps = package.get(field, {})
        if not isinstance(deps, dict) or any(
            not isinstance(name, str) or not isinstance(spec, str) or not spec
            for name, spec in deps.items()
        ):
            return False, f"Invalid manifest {field} map."
    if lock.get("lockfileVersion") not in (2, 3) or not isinstance(lock.get("packages"), dict):
        return False, "npm lockfileVersion 2 or 3 with a resolved packages map is required."
    root = lock["packages"].get("")
    if not isinstance(root, dict):
        return False, "Lockfile root package missing."
    for field in ("name", "version", "dependencies", "devDependencies"):
        if root.get(field, {} if field.endswith("Dependencies") else None) != package.get(
            field, {} if field.endswith("Dependencies") else None
        ):
            return False, f"Lockfile root {field} disagrees with package.json."
    for name, spec in {
        **package.get("dependencies", {}),
        **package.get("devDependencies", {}),
    }.items():
        item = lock["packages"].get(f"node_modules/{name}")
        if not isinstance(item, dict) or any(
            not isinstance(item.get(key), str) or not item[key].strip()
            for key in ("version", "resolved", "integrity")
        ):
            return False, f"Top-level dependency {name} lacks a fully resolved lockfile entry."
        # This project pins direct dependencies. A matching root declaration alone
        # does not establish that the actual resolved direct version matches it.
        if (
            re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?", spec)
            and item["version"] != spec
        ):
            return (
                False,
                f"Top-level dependency {name} resolved version disagrees with its exact pin.",
            )
    return True, "Reviewed-lockfile structural checks passed (npm ci still required)."


def record(
    name: str, status: str, detail: str = "", exit_code: int | None = None
) -> dict[str, Any]:
    value: dict[str, Any] = {"check": name, "status": status, "detail": detail}
    if exit_code is not None:
        value["exit_code"] = exit_code
    return value


def run(
    name: str,
    command: list[str],
    cwd: Path = ROOT,
    timeout: int = 180,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Execute fixed project commands; report no stdout/secret-bearing environment."""
    executable = shutil.which(command[0])
    if not executable:
        return record(name, "BLOCKED", f"Executable unavailable: {command[0]}")
    try:
        result = subprocess.run(
            [executable, *command[1:]],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            env=env,
        )
        if result.returncode == 0:
            return record(name, "PASS", "Command exited successfully.", 0)
        # Never persist arbitrary console logs (which can accidentally contain credentials).
        return record(
            name,
            "FAIL",
            "Command returned nonzero; inspect console locally (logs not stored).",
            result.returncode,
        )
    except subprocess.TimeoutExpired:
        return record(name, "FAIL", f"Command exceeded {timeout}s timeout.")
    except OSError as exc:
        return record(name, "BLOCKED", f"Command could not start ({type(exc).__name__}).")


def source_checks() -> list[dict[str, Any]]:
    return [
        run("Next.js native regression", ["npm", "test"], FRONTEND, timeout=60),
        run(
            "Current route and publication audit",
            [sys.executable, "scripts/release/source_audit.py"],
            ROOT,
            timeout=30,
        ),
        run(
            "Nginx gateway grammar",
            [sys.executable, "scripts/acceptance/check_nginx.py"],
            ROOT,
            timeout=40,
        ),
        run(
            "Acceptance runner unit tests",
            [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "scripts/acceptance",
                "-p",
                "test_*.py",
                "-q",
            ],
            ROOT,
            timeout=40,
        ),
    ]


def backend_checks() -> list[dict[str, Any]]:
    """Run the complete non-integration suite without inheriting a live DB target."""
    env = os.environ.copy()
    for key in ("TEST_DATABASE_URL", "DATABASE_URL", "CONFIRM_DISPOSABLE_TEST_DATABASE"):
        env.pop(key, None)
    return [
        run(
            "FastAPI unit/API regression",
            [sys.executable, "-m", "pytest", "-q", "-m", "not integration"],
            ROOT / "backend",
            timeout=900,
            env=env,
        ),
        run(
            "Static ORM/DDL contract",
            [sys.executable, "scripts/validate_orm_schema.py"],
            ROOT / "backend",
            timeout=60,
            env=env,
        ),
        run(
            "Python lint",
            [
                sys.executable,
                "-m",
                "ruff",
                "check",
                "backend",
                "scripts",
                "--config",
                "backend/pyproject.toml",
                "--no-cache",
            ],
            ROOT,
            timeout=60,
            env=env,
        ),
        run(
            "Python formatting",
            [
                sys.executable,
                "-m",
                "ruff",
                "format",
                "--check",
                "backend",
                "scripts",
                "--config",
                "backend/pyproject.toml",
                "--no-cache",
            ],
            ROOT,
            timeout=60,
            env=env,
        ),
    ]


def integration_target(env: dict[str, str]) -> bool:
    """Explicit opt-in plus conservative PostgreSQL test database name check."""
    from urllib.parse import unquote, urlsplit

    if env.get("CONFIRM_DISPOSABLE_TEST_DATABASE") != "YES":
        return False
    try:
        target = urlsplit(env.get("TEST_DATABASE_URL", ""))
        name = unquote(target.path.lstrip("/"))
        # Query options may override the actual connection target. Refuse them here.
        return (
            target.scheme in {"postgresql", "postgresql+psycopg", "postgresql+psycopg2"}
            and bool(target.hostname)
            and not target.query
            and not target.fragment
            and bool(name)
            and "/" not in name
            and "test" in name.lower()
        )
    except ValueError:
        return False


def integration_checks() -> list[dict[str, Any]]:
    env = os.environ.copy()
    if not integration_target(env):
        return [
            record(
                "PostgreSQL integration",
                "BLOCKED",
                (
                    "Requires explicit confirmation and a disposable PostgreSQL "
                    "test-named database URL without query options."
                ),
            )
        ]
    env["DATABASE_URL"] = env["TEST_DATABASE_URL"]
    # Pytest can exit zero when all selected tests were skipped. Require actual
    # execution evidence without publishing XML (which may contain private data).
    with tempfile.TemporaryDirectory(prefix="eshop-integration-") as directory:
        evidence = Path(directory) / "pytest.xml"
        result = run(
            "PostgreSQL integration",
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-m",
                "integration",
                "--junitxml",
                str(evidence),
            ],
            ROOT / "backend",
            timeout=900,
            env=env,
        )
        if result["status"] == "PASS":
            return [integration_execution_result(evidence)]
        return [result]


def integration_execution_result(evidence: Path) -> dict[str, Any]:
    name = "PostgreSQL integration"
    try:
        root = ET.parse(evidence).getroot()
        suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
        counts = {
            key: sum(int(suite.attrib[key]) for suite in suites)
            for key in ("tests", "skipped", "errors", "failures")
        }
        if any(value < 0 for value in counts.values()):
            raise ValueError("Negative count")
    except (OSError, ET.ParseError, KeyError, ValueError):
        return record(name, "FAIL", "Missing or invalid integration execution evidence.")
    if counts["errors"] or counts["failures"]:
        return record(name, "FAIL", "Integration report records errors or failures.")
    if not counts["tests"] or counts["skipped"]:
        return record(
            name,
            "BLOCKED",
            f"Incomplete integration execution: {counts['tests']} selected, "
            f"{counts['skipped']} skipped.",
        )
    return record(
        name, "PASS", f"All {counts['tests']} selected integration tests executed without skips.", 0
    )


def build_checks() -> list[dict[str, Any]]:
    ok, reason = lockfile_check()
    checks = [record("Resolved lockfile consistency", "PASS" if ok else "BLOCKED", reason)]
    if not ok:
        checks.extend(
            record(name, "BLOCKED", "Requires a reviewed lockfile and successful npm ci.")
            for name in (
                "npm ci",
                "Prettier",
                "ESLint",
                "TypeScript semantic typecheck",
                "Next.js production build",
            )
        )
        return checks
    install = run(
        "npm ci",
        ["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
        FRONTEND,
        timeout=360,
    )
    checks.append(install)
    if install["status"] != "PASS":
        checks.extend(
            record(name, "BLOCKED", "npm ci did not pass.")
            for name in (
                "Prettier",
                "ESLint",
                "TypeScript semantic typecheck",
                "Next.js production build",
            )
        )
        return checks
    # Collect independent checks before deciding whether the build can proceed.
    formatting = run("Prettier", ["npm", "run", "format:check"], FRONTEND, timeout=60)
    lint = run("ESLint", ["npm", "run", "lint"], FRONTEND, timeout=360)
    types = run("TypeScript semantic typecheck", ["npm", "run", "typecheck"], FRONTEND, timeout=360)
    checks.extend((formatting, lint, types))
    if formatting["status"] == lint["status"] == types["status"] == "PASS":
        checks.append(
            run("Next.js production build", ["npm", "run", "build"], FRONTEND, timeout=360)
        )
    else:
        checks.append(
            record(
                "Next.js production build",
                "BLOCKED",
                "Formatting, lint and semantic types must pass.",
            )
        )
    return checks


def dependency_checks() -> list[dict[str, Any]]:
    """Read-only preflight: never generate an unreviewed lock or change pins."""
    ok, reason = lockfile_check()
    return [
        run(
            "npm registry connectivity",
            ["npm", "ping", "--fetch-retries=0", "--fetch-timeout=5000"],
            FRONTEND,
            timeout=15,
        ),
        record("Resolved lockfile consistency", "PASS" if ok else "BLOCKED", reason),
    ]


def runtime_checks() -> list[dict[str, Any]]:
    """Actual loopback ASGI startup; no PostgreSQL requests or business writes."""
    return [
        run(
            "FastAPI loopback HTTP smoke",
            [sys.executable, "-m", "scripts.smoke_runtime"],
            ROOT / "backend",
            timeout=40,
        )
    ]


def stack_checks(base_url: str) -> list[dict[str, Any]]:
    if not ENV_FILE.is_file():
        return [
            record(
                "Docker Compose config",
                "BLOCKED",
                "Missing private deploy/local/.env; do not use .env.example for deployment.",
            ),
            record(
                "Read-only gateway smoke", "BLOCKED", "No configured disposable stack available."
            ),
        ]
    result = run(
        "Docker Compose config",
        ["docker", "compose", "--env-file", str(ENV_FILE), "-f", str(COMPOSE), "config", "-q"],
        timeout=60,
    )
    if result["status"] != "PASS":
        return [
            result,
            record(
                "Read-only gateway smoke", "BLOCKED", "Docker Compose configuration not verified."
            ),
        ]
    return [
        result,
        run(
            "Read-only gateway smoke",
            [sys.executable, "scripts/release/smoke_next.py", "--base-url", base_url],
            timeout=180,
        ),
    ]


def summarize(stage: str, results: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema": "eshop-n15-readiness-v1",
        "stage": stage,
        "checks": results,
        "passed": sum(r["status"] == "PASS" for r in results),
        "failed": sum(r["status"] == "FAIL" for r in results),
        "blocked": sum(r["status"] == "BLOCKED" for r in results),
        "automated_checks_passed": bool(results) and all(r["status"] == "PASS" for r in results),
        "production_decision": "NO_GO",
        "not_automated": [
            "Disposable PostgreSQL business-write E2E",
            "Cross-account and concurrency checks",
            "Browser accessibility and SmartStock visual parity",
            "Actual rollback rehearsal",
            "HTTPS, backups, secrets, SMTP and monitoring review",
            "Human release approval",
        ],
        "note": "Even passing source/build/stack checks alone NEVER certify production readiness.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stage",
        choices=("source", "backend", "integration", "build", "stack", "dependencies", "runtime"),
        required=True,
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--json-output", help="Write non-sensitive machine evidence to file")
    args = parser.parse_args()
    if args.stage == "stack":
        from urllib.parse import urlsplit

        parsed = urlsplit(args.base_url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            parser.error("base URL must contain only HTTP(S) scheme and host[:port]")
    checks = (
        source_checks()
        if args.stage == "source"
        else backend_checks()
        if args.stage == "backend"
        else integration_checks()
        if args.stage == "integration"
        else build_checks()
        if args.stage == "build"
        else dependency_checks()
        if args.stage == "dependencies"
        else runtime_checks()
        if args.stage == "runtime"
        else stack_checks(args.base_url)
    )
    report = summarize(args.stage, checks)
    text = json.dumps(report, indent=2) + "\n"
    print(text, end="")
    if args.json_output:
        destination = Path(args.json_output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8")
    return 0 if report["automated_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
