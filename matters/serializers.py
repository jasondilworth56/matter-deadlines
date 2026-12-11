from rest_framework import serializers

from calendars.models import Division

from .models import MatterStatus


class MatterListQuerySerializer(serializers.Serializer):
    """The optional filters of the matter list."""

    status = serializers.ChoiceField(choices=MatterStatus.choices, required=False)
    jurisdiction = serializers.ChoiceField(choices=Division.choices, required=False)


class MatterCreateSerializer(serializers.Serializer):
    """The body of a new matter. `members` are user UUIDs."""

    reference = serializers.CharField(max_length=50)
    title = serializers.CharField(max_length=200)
    jurisdiction = serializers.ChoiceField(choices=Division.choices)
    members = serializers.ListField(child=serializers.UUIDField(), default=list)


class MatterUpdateSerializer(serializers.Serializer):
    """The fields of a matter that a PATCH can change."""

    title = serializers.CharField(max_length=200, required=False)
    status = serializers.ChoiceField(choices=MatterStatus.choices, required=False)
    reference = serializers.CharField(max_length=50, required=False)
    jurisdiction = serializers.ChoiceField(choices=Division.choices, required=False)


class MembershipSerializer(serializers.Serializer):
    """A member of a matter, by user UUID only."""

    user = serializers.UUIDField(source="user_id")
    role = serializers.CharField()


class MatterSerializer(serializers.Serializer):
    """A matter with its members embedded."""

    id = serializers.UUIDField()
    reference = serializers.CharField()
    title = serializers.CharField()
    jurisdiction = serializers.CharField()
    status = serializers.CharField()
    members = MembershipSerializer(source="memberships.all", many=True)
    created_at = serializers.DateTimeField()
