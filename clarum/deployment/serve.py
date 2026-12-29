"""The local API for deployed workflows (standard library only, listens on this computer only).

    python -m clarum.deployment.serve [--port 8600]

    GET  /health                      {"ok": true}
    GET  /workflows                   the live workflows, each with its version and input contract
    GET  /workflows/<id>              one of them
    POST /workflows/<id>/run          body: one record {"amount": "250", ...}, or {"records": [{...}, {...}]}
                                      answer: outcome, status, reason, computed values, and the message to
                                      send if the expert saved a template for that outcome;
                                      looked_up: the facts fetched for it, and where from

Each request reads which version is live, so deploying a new version or going back needs no restart.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import registry
from .api import DEFAULT_PORT

MAX_BODY = 5_000_000  # bytes
_RUN = re.compile(r"^/workflows/([A-Za-z0-9_-]+)/run/?$")
_ONE = re.compile(r"^/workflows/([A-Za-z0-9_-]+)/?$")


class Handler(BaseHTTPRequestHandler):
    server_version = "clarum"
    timeout = 30  # seconds without a byte: a caller that stops halfway does not keep a thread

    def _send(self, code: int, body) -> None:
        data = json.dumps(body, default=str, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args) -> None:  # requests are logged per workflow in runs.jsonl
        pass

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path in ("/health", "/health/"):
            return self._send(200, {"ok": True})
        live = registry.live_workflows()
        if path in ("/workflows", "/workflows/"):
            return self._send(200, {"workflows": live})
        m = _ONE.match(path)
        if m:
            hit = next((w for w in live if w["id"] == m.group(1)), None)
            return self._send(200, hit) if hit else self._send(404, {"error": f"no live workflow {m.group(1)}"})
        self._send(404, {"error": "unknown path", "see": ["/health", "/workflows", "/workflows/<id>/run"]})

    def do_POST(self) -> None:
        m = _RUN.match(self.path.split("?", 1)[0])
        if not m:
            return self._send(404, {"error": "POST /workflows/<id>/run"})
        length = (self.headers.get("Content-Length") or "0").strip()
        if not (length.isascii() and length.isdigit()):
            return self._send(400, {"error": "invalid Content-Length"})
        size = int(length)
        if size > MAX_BODY:
            return self._send(413, {"error": "body too large"})
        try:
            body = json.loads(self.rfile.read(size) or b"{}")
        except ValueError as e:  # not json, or not utf-8
            return self._send(400, {"error": f"invalid json: {e}"})
        if not isinstance(body, dict):
            return self._send(400, {"error": "send one record as an object, or {\"records\": [...]}"})
        many = "records" in body
        if many and not isinstance(body["records"], list):
            return self._send(400, {"error": "records must be a list"})
        records = body["records"] if many else [body]
        if not all(isinstance(r, dict) for r in records):
            return self._send(400, {"error": "each record must be an object"})
        try:
            results = [registry.run(m.group(1), r) for r in records]
        except registry.DeployError as e:
            return self._send(404, {"error": str(e)})
        except Exception as e:  # a bad record must not take the server down
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})
        self._send(200, {"results": results} if many else results[0])


class Server(ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"  # on Windows it would let two servers share one port


def make_server(port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    return Server(("127.0.0.1", port), Handler)


def main() -> None:
    ap = argparse.ArgumentParser(description="Serve the deployed CLARUM workflows on this computer.")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    port = ap.parse_args().port
    srv = make_server(port)
    print(f"clarum api on http://localhost:{port}  (GET /workflows, POST /workflows/<id>/run)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
