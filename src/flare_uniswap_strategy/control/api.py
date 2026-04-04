from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from flare_uniswap_strategy.models import RuntimeState


def _json_response(handler: BaseHTTPRequestHandler, status_code: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status_code)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


class ControlApiServer:
    def __init__(self, state: RuntimeState, host: str = "127.0.0.1", port: int = 8787) -> None:
        self.state = state
        self.host = host
        self.port = port
        self._server = ThreadingHTTPServer((host, port), self._handler_factory())
        self._thread: threading.Thread | None = None

    def handle_get(self, path: str) -> tuple[int, dict[str, Any]]:
        if path == "/health":
            return 200, {"ok": True}
        if path == "/status":
            return 200, self.state.to_dict()
        return 404, {"error": "not_found"}

    def handle_post(self, path: str) -> tuple[int, dict[str, Any]]:
        if path == "/pause":
            self.state.paused = True
            return 200, {"paused": True}
        if path == "/resume":
            self.state.paused = False
            return 200, {"paused": False}
        return 404, {"error": "not_found"}

    def _handler_factory(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                status, payload = server.handle_get(self.path)
                _json_response(self, status, payload)

            def do_POST(self) -> None:  # noqa: N802
                status, payload = server.handle_post(self.path)
                _json_response(self, status, payload)

            def log_message(self, *_args: Any) -> None:
                return

        return Handler

    def start(self) -> None:
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)
