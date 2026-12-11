"""Fake messaging provider. It runs as its own compose service: `python -m provider`."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8080


class ProviderHandler(BaseHTTPRequestHandler):
    """Answers the provider contract over HTTP."""

    def do_GET(self) -> None:
        """Serve the health check."""
        if self.path == "/healthz":
            self._send_json(200, {"status": "ok"})
        else:
            self._send_json(404, {"detail": "Not found."})

    def _send_json(self, status: int, payload: dict[str, str]) -> None:
        """Write one JSON response."""
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), ProviderHandler).serve_forever()
