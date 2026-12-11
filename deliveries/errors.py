from matter_deadlines.errors import DomainError


class RetryLater(Exception):
    """A send failed in a way that a later attempt can fix."""

    def __init__(self, countdown: float) -> None:
        super().__init__(f"Retry in {countdown:.1f} s.")
        self.countdown = countdown


class InvalidWebhookSignatureError(DomainError):
    """A callback has no valid signature, so it did not come from the provider."""

    problem_type = "invalid-webhook-signature"
    title = "Invalid webhook signature"
    status = 401


class UnknownDeliveryError(DomainError):
    """A callback names a delivery that does not exist."""

    problem_type = "unknown-delivery"
    title = "Unknown delivery"
    status = 422
