"""Deterministic HTTP peer for real Nginx transport tests; no database or model."""

import time
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class UpstreamHandler(BaseHTTPRequestHandler):
    protocol_version: str = "HTTP/1.1"

    def do_GET(self) -> None:
        if self.path == "/api/disconnect":
            self.close_connection = True
            return
        if self.path == "/api/timeout":
            time.sleep(1.4)
        if self.path == "/api/slow":
            time.sleep(0.2)
        if self.path == "/api/events":
            self.events()
            return
        if self.path == "/api/backend-error":
            self.reply(503, b'{"code":"specific_backend_error","message":"preserved"}')
            return
        if self.path == "/api/backend-too-large":
            self.reply(413, b'{"code":"document_too_large","message":"backend validation"}')
            return
        self.reply(200, b'{"ok":true}')

    def reply(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Upstream", "preserved")
        self.end_headers()
        # The timeout scenario deliberately outlives Nginx's test deadline.
        with suppress(BrokenPipeError):
            self.wfile.write(body)

    def events(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        number: int
        for number in range(3):
            if number:
                time.sleep(0.6)
            self.wfile.write(f"data: {number}\n\n".encode())
            self.wfile.flush()


if __name__ == "__main__":
    # Reachable only within the isolated Docker test network.
    with ThreadingHTTPServer(("0.0.0.0", 8000), UpstreamHandler) as server:  # nosec B104
        server.serve_forever()
