import uuid
from collections.abc import Iterable

from django.db import IntegrityError, transaction

from accounts.models import User

from .errors import MatterFieldLockedError, ReferenceInUseError, UnknownUsersError
from .models import Matter, MatterMembership, MembershipRole


class MatterService:
    """Creates and changes matters and their memberships."""

    @classmethod
    @transaction.atomic
    def create_matter(
        cls,
        *,
        owner: User,
        reference: str,
        title: str,
        jurisdiction: str,
        member_ids: Iterable[uuid.UUID],
    ) -> Matter:
        """Create a matter, with `owner` as its owner and each listed user as a member."""
        members = cls._users_by_id({member_id for member_id in member_ids if member_id != owner.id})
        matter = Matter(reference=reference, title=title, jurisdiction=jurisdiction)
        cls._save_with_unique_reference(matter)
        MatterMembership.objects.bulk_create(
            [MatterMembership(matter=matter, user=owner, role=MembershipRole.OWNER)]
            + [
                MatterMembership(matter=matter, user=member, role=MembershipRole.MEMBER)
                for member in members
            ]
        )
        return matter

    @classmethod
    @transaction.atomic
    def update_matter(
        cls,
        *,
        matter: Matter,
        title: str | None = None,
        status: str | None = None,
        reference: str | None = None,
        jurisdiction: str | None = None,
    ) -> Matter:
        """Change the given fields of a matter. A field that is None stays as it is."""
        cls._check_unlocked(matter, reference=reference, jurisdiction=jurisdiction)
        changes = {
            "title": title,
            "status": status,
            "reference": reference,
            "jurisdiction": jurisdiction,
        }
        for field, value in changes.items():
            if value is not None:
                setattr(matter, field, value)
        cls._save_with_unique_reference(matter)
        return matter

    @classmethod
    def _check_unlocked(
        cls, matter: Matter, *, reference: str | None, jurisdiction: str | None
    ) -> None:
        """Refuse a new reference or jurisdiction once the matter has deadlines."""
        changed = [
            field
            for field, value in (("reference", reference), ("jurisdiction", jurisdiction))
            if value is not None and value != getattr(matter, field)
        ]
        if changed and matter.deadlines.exists():
            raise MatterFieldLockedError(
                f"The matter has deadlines, so its {' and '.join(changed)} cannot change."
            )

    @classmethod
    def _users_by_id(cls, user_ids: set[uuid.UUID]) -> list[User]:
        """Return the users with these IDs, or refuse if any ID matches no user."""
        users = User.objects.in_bulk(user_ids)
        missing = sorted(str(user_id) for user_id in user_ids - users.keys())
        if missing:
            raise UnknownUsersError(f"No user has the ID {', '.join(missing)}.")
        return list(users.values())

    @classmethod
    def _save_with_unique_reference(cls, matter: Matter) -> None:
        """Save the matter, and turn a clash on its unique reference into a domain error."""
        try:
            with transaction.atomic():
                matter.save()
        except IntegrityError as error:
            raise ReferenceInUseError(
                f"Another matter already has the reference {matter.reference}."
            ) from error
