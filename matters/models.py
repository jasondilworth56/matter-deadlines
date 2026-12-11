import uuid
from typing import TYPE_CHECKING, ClassVar

from django.conf import settings
from django.db import models

from calendars.models import Division

from .managers import MatterQuerySet

if TYPE_CHECKING:
    from django.db.models.manager import RelatedManager

    from deadlines.models import Deadline


class MatterStatus(models.TextChoices):
    """Whether a matter is still active."""

    OPEN = "open", "Open"
    CLOSED = "closed", "Closed"


class MembershipRole(models.TextChoices):
    """A member's role on a matter."""

    OWNER = "owner", "Owner"
    MEMBER = "member", "Member"


class Matter(models.Model):
    """A legal case. Its members can see it and get its reminders."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=50, unique=True)
    title = models.CharField(max_length=200)
    jurisdiction = models.CharField(max_length=20, choices=Division.choices)
    status = models.CharField(
        max_length=10, choices=MatterStatus.choices, default=MatterStatus.OPEN
    )
    created_at = models.DateTimeField(auto_now_add=True)

    if TYPE_CHECKING:
        objects: ClassVar[MatterQuerySet]
        memberships: RelatedManager["MatterMembership"]
        deadlines: RelatedManager[Deadline]
    else:
        objects = MatterQuerySet.as_manager()

    def __str__(self) -> str:
        return f"{self.reference}: {self.title}"


class MatterMembership(models.Model):
    """One user's role on one matter."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    matter = models.ForeignKey(Matter, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="matter_memberships"
    )
    role = models.CharField(max_length=10, choices=MembershipRole.choices)

    objects = models.Manager["MatterMembership"]()

    if TYPE_CHECKING:
        matter_id: uuid.UUID
        user_id: uuid.UUID

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["matter", "user"], name="matter_membership_matter_user"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user_id} is {self.role} on {self.matter_id}"
