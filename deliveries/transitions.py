from .models import Delivery, DeliveryStatus

FINAL_STATUSES = frozenset(
    {
        DeliveryStatus.ACCEPTED,
        DeliveryStatus.DELIVERED,
        DeliveryStatus.BOUNCED,
        DeliveryStatus.FAILED,
    }
)


class DeliveryTransitions:
    """The one table of the status changes that a delivery may make."""

    ALLOWED: dict[str, frozenset[str]] = {
        DeliveryStatus.PENDING: frozenset({DeliveryStatus.SENDING}),
        DeliveryStatus.SENDING: frozenset(
            {
                DeliveryStatus.SENDING,
                DeliveryStatus.RETRYING,
                DeliveryStatus.ACCEPTED,
                DeliveryStatus.FAILED,
            }
        ),
        DeliveryStatus.RETRYING: frozenset({DeliveryStatus.SENDING}),
    }

    @classmethod
    def move(cls, delivery: Delivery, new_status: str) -> bool:
        """Set the new status if the table allows it. Return False if it does not."""
        if new_status not in cls.ALLOWED.get(delivery.status, frozenset()):
            return False
        delivery.status = new_status
        return True
