"""Start a real loopback ASGI server and exercise database-free HTTP endpoints."""

from __future__ import annotations

import json
import socket
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import uvicorn

from app.main import app


def smoke() -> dict[str, int]:
    settings = app.state.settings
    prefix = settings.api_v1_prefix
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(128)
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if not worker.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Loopback API startup failed or timed out.")
                time.sleep(0.05)

            def request(path: str, *, method: str = "GET", headers: dict | None = None):
                try:
                    response = urlopen(
                        Request(origin + path, method=method, headers=headers or {}), timeout=5
                    )
                except HTTPError as exc:
                    response = exc
                with response:
                    return response.status, response.headers, response.read()

            status, _, body = request("/")
            if status != 200 or json.loads(body).get("status") != "running":
                raise RuntimeError("Service root check failed.")
            live, headers, body = request(
                prefix + "/health/live", headers={"X-Request-ID": "s09-runtime-smoke"}
            )
            if (
                live != 200
                or json.loads(body).get("status") != "ok"
                or headers.get("X-Request-ID") != "s09-runtime-smoke"
            ):
                raise RuntimeError("Liveness or request ID check failed.")
            missing, _, body = request(prefix + "/__s09_missing_route__")
            if missing != 404 or not json.loads(body).get("error", {}).get("request_id"):
                raise RuntimeError("Structured not-found response check failed.")
            report = {"root": status, "liveness": live, "not_found": missing}
            if settings.docs_enabled:
                code, _, body = request("/openapi.json")
                if code != 200 or prefix + "/health/live" not in json.loads(body).get("paths", {}):
                    raise RuntimeError("OpenAPI response check failed.")
                report["openapi"] = code
            return report
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            if worker.is_alive():
                raise RuntimeError("Loopback API did not shut down cleanly.")


if __name__ == "__main__":
    print(json.dumps(smoke(), sort_keys=True))
