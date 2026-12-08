"""Container entry point with explicit port and trusted-proxy configuration."""

from __future__ import annotations

import ipaddress
import os
from collections.abc import Mapping


def server_options(env: Mapping[str, str]) -> dict:
    raw_port = env.get("PORT", "8000")
    if (
        len(raw_port) > 5
        or not raw_port.isascii()
        or not raw_port.isdecimal()
        or not 1 <= int(raw_port) <= 65535
    ):
        raise ValueError("PORT must be an integer between 1 and 65535")
    trusted = []
    for value in env.get("FORWARDED_ALLOW_IPS", "").split(","):
        value = value.strip()
        if not value:
            continue
        try:
            ipaddress.ip_network(value, strict=False)
        except ValueError:
            raise ValueError(
                "FORWARDED_ALLOW_IPS must list explicit proxy IP addresses or networks"
            ) from None
        if ipaddress.ip_network(value, strict=False).prefixlen == 0:
            raise ValueError("FORWARDED_ALLOW_IPS must not trust the whole Internet")
        trusted.append(value)
    level = env.get("LOG_LEVEL", "INFO").lower()
    if level not in {"critical", "error", "warning", "info", "debug"}:
        raise ValueError("LOG_LEVEL is invalid")
    return {
        "host": "0.0.0.0",
        "port": int(raw_port),
        "access_log": False,
        "proxy_headers": bool(trusted),
        "forwarded_allow_ips": ",".join(trusted),
        "log_level": level,
    }


def main() -> None:
    import uvicorn

    uvicorn.run("app.main:app", **server_options(os.environ))


if __name__ == "__main__":
    main()
