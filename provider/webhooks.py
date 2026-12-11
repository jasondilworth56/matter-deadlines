import base64
import hashlib
import hmac
import json
import logging
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime

logger = logging.getLogger(__name__)

CALLBACK_TIMEOUT_SECONDS = 5


class WebhookSender:
    """Posts delivery-status callbacks, signed as the Standard Webhooks spec describes."""

    def __init__(self, *, url: str, secret: str) -> None:
        self.url = url
        self.key = base64.b64decode(secret.removeprefix("whsec_"))

    def send_status(self, *, event_type: str, message_id: str, client_reference: str) -> None:
        """Post one status event. A failed callback is logged and not sent again."""
        event_id = f"evt_{uuid.uuid4().hex}"
        timestamp = str(int(time.time()))
        body = json.dumps(
            {
                "type": event_type,
                "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                "data": {"message_id": message_id, "client_reference": client_reference},
            }
        ).encode()
        request = urllib.request.Request(
            self.url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "webhook-id": event_id,
                "webhook-timestamp": timestamp,
                "webhook-signature": self.signature(event_id, timestamp, body),
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=CALLBACK_TIMEOUT_SECONDS):
                pass
        except (urllib.error.URLError, TimeoutError) as error:
            logger.warning("Callback %s for %s failed: %s", event_type, message_id, error)

    def signature(self, event_id: str, timestamp: str, body: bytes) -> str:
        """Return the `webhook-signature` header for one event."""
        signed = f"{event_id}.{timestamp}.".encode() + body
        digest = hmac.new(self.key, signed, hashlib.sha256).digest()
        return "v1," + base64.b64encode(digest).decode()
