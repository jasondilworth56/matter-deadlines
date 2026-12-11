import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """A person at the firm who signs in and can belong to matters."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
