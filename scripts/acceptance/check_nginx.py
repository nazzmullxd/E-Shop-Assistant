#!/usr/bin/env python3
"""Offline Nginx grammar check with Docker-only DNS targets replaced in temp copies.

This is NOT a running-container test; rewrite only upstream names, not original files.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIGS = ("nginx.next.conf",)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json-output")
    args = parser.parse_args()
    nginx = shutil.which("nginx")
    results = []
    for filename in CONFIGS:
        if not nginx:
            results.append(
                {"config": filename, "status": "BLOCKED", "reason": "nginx executable missing"}
            )
            continue
        source = (ROOT / "deploy/local" / filename).read_text(encoding="utf-8")
        # Only replace Docker DNS, because the host cannot resolve compose-service names.
        source = source.replace("http://api:8000", "http://127.0.0.1:8000")
        source = source.replace("http://frontend:3000", "http://127.0.0.1:3000")
        source = source.replace("http://frontend:8080", "http://127.0.0.1:8081")
        with tempfile.TemporaryDirectory(prefix="eshop-n15-nginx-") as temp:
            prefix = Path(temp).resolve()
            # Windows Nginx rejects short (8.3) paths and expects its runtime
            # directories even during a grammar-only check.
            (prefix / "logs").mkdir()
            (prefix / "temp").mkdir()
            conf = prefix / "nginx.conf"
            # Distribution defaults use privileged /run and /var/lib paths on Linux.
            # A grammar check needs only this disposable, user-writable prefix.
            conf.write_text(
                "pid logs/nginx.pid;\nerror_log logs/error.log;\nevents {}\nhttp {\n"
                "access_log off;\n"
                "client_body_temp_path temp/client;\nproxy_temp_path temp/proxy;\n"
                "fastcgi_temp_path temp/fastcgi;\nuwsgi_temp_path temp/uwsgi;\n"
                "scgi_temp_path temp/scgi;\n" + source + "\n}\n",
                encoding="utf-8",
            )
            try:
                result = subprocess.run(
                    [nginx, "-t", "-c", conf.name, "-p", prefix.as_posix() + "/"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                results.append(
                    {
                        "config": filename,
                        "status": "PASS" if result.returncode == 0 else "FAIL",
                        "exit_code": result.returncode,
                    }
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                results.append({"config": filename, "status": "FAIL", "reason": type(exc).__name__})
    report = {
        "scope": "offline_grammar_only",
        "configs": results,
        "all_pass": all(row["status"] == "PASS" for row in results),
    }
    output = json.dumps(report, indent=2) + "\n"
    print(output, end="")
    if args.json_output:
        Path(args.json_output).write_text(output, encoding="utf-8")
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
