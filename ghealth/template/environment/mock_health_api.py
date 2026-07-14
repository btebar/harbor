"""
Mock Google Health API v4 server.

In this mock-only stage the agent queries this server directly over HTTP instead of
talking to Google, so every answer is computed from deterministic fixtures. This keeps
ground truth stable AND keeps real health data out of the project entirely (the open
G2 governance item) — the benchmark never needs a real device.

Stdlib only; no framework, so the container image stays thin.

The v4 routes/field names below are modelled on the documented shape (typed metrics as
JSON). When a real ghealth binary is wired in later, capture one real request set and
align these routes to it — nothing else in the task depends on the exact route strings.
"""

import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

FIXTURE = os.environ.get("HEALTH_FIXTURE", "/fixtures/health_data.json")


def _load():
    with open(FIXTURE) as f:
        return json.load(f)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        # Stub the OAuth token endpoint so a future CLI's auth flow succeeds offline.
        if urlparse(self.path).path.endswith("/token"):
            return self._send(200, {
                "access_token": "mock-token",
                "token_type": "Bearer",
                "expires_in": 3600,
            })
        return self._send(404, {"error": "not found"})

    def do_GET(self):
        path = urlparse(self.path).path
        data = _load()
        # Map documented-style metric routes to fixture slices.
        if path.endswith("/sleep"):
            return self._send(200, {"records": data["sleep"]})
        if path.endswith("/heartRate") or path.endswith("/heart_rate"):
            return self._send(200, {"records": data["heart_rate"]})
        if path.endswith("/activity"):
            return self._send(200, {"records": data["activity"]})
        if path.endswith("/health") or path.endswith("/status"):
            return self._send(200, {"status": "ok"})
        return self._send(404, {"error": f"unknown route {path}"})

    def log_message(self, *a):
        pass  # keep the container logs clean


def main():
    port = int(os.environ.get("PORT", "8080"))
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
