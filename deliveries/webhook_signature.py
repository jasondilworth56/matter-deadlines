import base64
import datetime
import hashlib
import hmac

from django.conf import settings

from .errors import InvalidWebhookSignatureError


class WebhookSignature:
    """Checks the Standard Webhooks signature on a provider callback."""

    TOLERANCE = datetime.timedelta(minutes=5)

    @classmethod
    def verify(
        cls,
        *,
        event_id: str,
        timestamp: str,
        signatures: str,
        body: bytes,
        now: datetime.datetime,
    ) -> None:
        """Refuse the callback unless it is recent and one signature matches our key."""
        if not (event_id and timestamp and signatures):
            raise InvalidWebhookSignatureError(
                "The request must have the webhook-id, webhook-timestamp"
                " and webhook-signature headers."
            )
        if not cls._is_recent(timestamp, now):
            raise InvalidWebhookSignatureError(
                "The webhook timestamp is not within 5 minutes of the server time."
            )
        expected = cls._sign(f"{event_id}.{timestamp}.".encode() + body)
        if not any(
            hmac.compare_digest(expected, candidate.encode()) for candidate in signatures.split()
        ):
            raise InvalidWebhookSignatureError("No webhook signature matches the request.")

    @classmethod
    def _is_recent(cls, timestamp: str, now: datetime.datetime) -> bool:
        """Return True if the Unix timestamp is inside the tolerance, before or after now."""
        if not (timestamp.isascii() and timestamp.isdigit()):
            return False
        return abs(now.timestamp() - int(timestamp)) <= cls.TOLERANCE.total_seconds()

    @classmethod
    def _sign(cls, signed_content: bytes) -> bytes:
        """Return the `v1` signature of the content with the webhook secret."""
        key = base64.b64decode(settings.WEBHOOK_SECRET.removeprefix("whsec_"))
        digest = hmac.new(key, signed_content, hashlib.sha256).digest()
        return b"v1," + base64.b64encode(digest)
