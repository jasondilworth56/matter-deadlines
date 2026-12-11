import json
import logging
import random
import threading
import time
import uuid
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast

from .config import ProviderConfig
from .webhooks import WebhookSender

logger = logging.getLogger(__name__)

MESSAGE_FIELDS = ("to", "subject", "body", "client_reference")


@dataclass(frozen=True)
class AcceptedMessage:
    """A message that the provider took, and the response that a replay returns."""

    id: str
    client_reference: str
    accepted_at: float

    def response(self) -> dict[str, str]:
        """Return the body of the accept response."""
        return {"id": self.id, "status": "accepted"}


class FakeProviderServer(ThreadingHTTPServer):
    """An HTTP server that keeps the accepted messages by idempotency key."""

    daemon_threads = True

    def __init__(self, address: tuple[str, int], config: ProviderConfig) -> None:
        super().__init__(address, ProviderHandler)
        self.config = config
        self.messages: dict[str, AcceptedMessage] = {}
        self.lock = threading.Lock()

    def accept(self, key: str, client_reference: str) -> tuple[AcceptedMessage, bool]:
        """Return the message for `key`, and True if this call created it."""
        with self.lock:
            self._forget_expired_keys()
            if key in self.messages:
                return self.messages[key], False
            message = AcceptedMessage(f"msg_{uuid.uuid4().hex}", client_reference, time.time())
            self.messages[key] = message
            return message, True

    def _forget_expired_keys(self) -> None:
        """Drop the keys that are older than the retention window."""
        oldest = time.time() - self.config.key_retention_seconds
        for key, message in list(self.messages.items()):
            if message.accepted_at <= oldest:
                del self.messages[key]

    def report_delivery(self, message: AcceptedMessage) -> None:
        """Send the `sent` and then the `delivered` callback, each after the webhook delay."""
        sender = WebhookSender(url=self.config.webhook_url, secret=self.config.webhook_secret)
        for event_type in ("message.sent", "message.delivered"):
            time.sleep(self.config.webhook_delay_seconds)
            sender.send_status(
                event_type=event_type,
                message_id=message.id,
                client_reference=message.client_reference,
            )


class ProviderHandler(BaseHTTPRequestHandler):
    """Answers the provider contract over HTTP."""

    @property
    def provider(self) -> FakeProviderServer:
        """The server that holds the config and the accepted messages."""
        return cast(FakeProviderServer, self.server)

    def do_GET(self) -> None:
        """Serve the health check."""
        if self.path == "/healthz":
            self._send_json(200, {"status": "ok"})
        else:
            self._send_json(404, {"detail": "Not found."})

    def do_POST(self) -> None:
        """Accept a message once per idempotency key, or fail or hang as the knobs say."""
        if self.path != "/v1/messages":
            self._send_json(404, {"detail": "Not found."})
            return
        key = self.headers.get("Idempotency-Key")
        if not key:
            self._send_json(400, {"detail": "The Idempotency-Key header is required."})
            return
        message_body = self._read_message()
        if message_body is None:
            self._send_json(
                422, {"detail": f"The body needs the fields {', '.join(MESSAGE_FIELDS)}."}
            )
            return

        config = self.provider.config
        if random.random() < config.failure_rate:
            self._send_json(503, {"detail": "Simulated provider outage."})
            return
        message, created = self.provider.accept(key, message_body["client_reference"])
        if not created:
            self._send_json(200, message.response())
            return

        logger.info("Accepted %s for %s", message.id, message_body["to"])
        threading.Thread(target=self.provider.report_delivery, args=(message,), daemon=True).start()
        if random.random() < config.timeout_rate:
            time.sleep(config.hang_seconds)
        self._send_json(202, message.response())

    def _read_message(self) -> dict[str, str] | None:
        """Return the message body, or None if it is not JSON with every field as a string."""
        length = int(self.headers.get("Content-Length", 0))
        try:
            payload: Any = json.loads(self.rfile.read(length))
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict) or not all(
            isinstance(payload.get(field), str) for field in MESSAGE_FIELDS
        ):
            return None
        return payload

    def _send_json(self, status: int, payload: dict[str, str]) -> None:
        """Write one JSON response. A client that already timed out is ignored."""
        body = json.dumps(payload).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            logger.info("The client left before the response.")
