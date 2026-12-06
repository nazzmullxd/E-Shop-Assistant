#!/usr/bin/env python3
"""Non-destructive N14 prerequisite inspection; does not mark a release accepted."""
from __future__ import annotations
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def prerequisite_report() -> dict:
    checks = []
    def add(name: str, ok: bool, remediation: str) -> None:
        checks.append({'check': name, 'pass': bool(ok), 'if_failed': '' if ok else remediation})

    add('Node.js installed', shutil.which('node') is not None, 'Install Node 22 LTS.')
    add('npm installed', shutil.which('npm') is not None, 'Install npm with Node.')
    lock = ROOT / 'web/package-lock.json'
    add('Resolved npm lockfile', lock.is_file(), 'Run npm install online in web/, then review and commit package-lock.json.')
    add('Docker CLI installed', shutil.which('docker') is not None, 'Install Docker Engine / Docker Desktop.')
    compose = False
    if shutil.which('docker'):
        try:
            p = subprocess.run(['docker', 'compose', 'version'], capture_output=True, text=True, timeout=8)
            compose = p.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            compose = False
    add('Docker Compose v2 available', compose, 'Install Docker Compose v2 plugin.')
    env_file = ROOT / 'deploy/local/.env'
    env_ok = env_file.is_file() and 'CHANGE_ME' not in env_file.read_text(encoding='utf-8')
    add('Private deployment .env configured', env_ok, 'Copy deploy/local/.env.example to .env and configure private secrets; do not commit .env.')
    return {'kind': 'prerequisites_only_not_release_approval', 'passed': sum(c['pass'] for c in checks),
            'total': len(checks), 'all_prerequisites_met': all(c['pass'] for c in checks), 'checks': checks}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json-output')
    args = parser.parse_args()
    report = prerequisite_report()
    encoded = json.dumps(report, indent=2)
    print(encoded)
    if args.json_output:
        Path(args.json_output).write_text(encoded + '\n', encoding='utf-8')
    return 0 if report['all_prerequisites_met'] else 1


if __name__ == '__main__':
    sys.exit(main())
