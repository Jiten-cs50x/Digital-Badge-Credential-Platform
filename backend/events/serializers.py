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
            "team_registration_enabled",
            "min_team_size",
            "max_team_size",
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
        """Validate event dates and team-size settings, including partial updates."""
        instance = self.instance

        starts_at = attrs.get("starts_at", instance.starts_at if instance else None)
        ends_at = attrs.get("ends_at", instance.ends_at if instance else None)
        registration_opens_at = attrs.get(
            "registration_opens_at",
            instance.registration_opens_at if instance else None,
        )
        registration_closes_at = attrs.get(
            "registration_closes_at",
            instance.registration_closes_at if instance else None,
        )
        min_team_size = attrs.get(
            "min_team_size", instance.min_team_size if instance else 2
        )
        max_team_size = attrs.get(
            "max_team_size", instance.max_team_size if instance else 5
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
                "registration_closes_at": "Registration closing must be after opening."
            })

        if (
            registration_closes_at
            and starts_at
            and registration_closes_at > starts_at
        ):
            raise serializers.ValidationError({
                "registration_closes_at": "Registration must close before the event starts."
            })

        if min_team_size < 1:
            raise serializers.ValidationError({
                "min_team_size": "Minimum team size must be at least 1."
            })
        if max_team_size < 1:
            raise serializers.ValidationError({
                "max_team_size": "Maximum team size must be at least 1."
            })
        if min_team_size > max_team_size:
            raise serializers.ValidationError({
                "min_team_size": "Minimum team size cannot exceed maximum team size."
            })

        return attrs
