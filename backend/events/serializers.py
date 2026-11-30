
from rest_framework import serializers

from .models import Event


class EventSerializer(serializers.ModelSerializer):

    created_by_email = serializers.EmailField(
        source="created_by.email",
        read_only=True,
    )

    class Meta:
        model = Event

        fields = [
            "id",
            "title",
            "slug",
            "description",
            "venue",
            "starts_at",
            "ends_at",
            "registration_opens_at",
            "registration_closes_at",
            "capacity",
            "status",
            "created_by",
            "created_by_email",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "slug",
            "created_by",
            "created_by_email",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        """
        Validate event and registration date relationships.
        Also handles partial updates using existing instance values.
        """

        instance = self.instance

        starts_at = attrs.get(
            "starts_at",
            instance.starts_at if instance else None,
        )

        ends_at = attrs.get(
            "ends_at",
            instance.ends_at if instance else None,
        )

        registration_opens_at = attrs.get(
            "registration_opens_at",
            instance.registration_opens_at if instance else None,
        )

        registration_closes_at = attrs.get(
            "registration_closes_at",
            instance.registration_closes_at if instance else None,
        )

        if starts_at and ends_at and ends_at <= starts_at:
            raise serializers.ValidationError({
                "ends_at": "Event end must be after its start."
            })

        if (
            registration_opens_at
            and registration_closes_at
            and registration_closes_at <= registration_opens_at
        ):
            raise serializers.ValidationError({
                "registration_closes_at":
                    "Registration closing must be after opening."
            })

        if (
            registration_closes_at
            and starts_at
            and registration_closes_at > starts_at
        ):
            raise serializers.ValidationError({
                "registration_closes_at":
                    "Registration must close before the event starts."
            })

        return attrs
