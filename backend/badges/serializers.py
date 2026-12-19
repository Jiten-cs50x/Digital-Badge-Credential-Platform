from rest_framework import serializers

from events.models import Event

from .models import BadgeTemplate, EventBadge


class BadgeTemplateSerializer(serializers.ModelSerializer):
    created_by_email = serializers.EmailField(
        source="created_by.email",
        read_only=True,
    )

    class Meta:
        model = BadgeTemplate
        fields = [
            "id",
            "name",
            "description",
            "image_url",
            "criteria",
            "is_active",
            "created_by",
            "created_by_email",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "created_by_email",
            "created_at",
            "updated_at",
        ]

    def validate_criteria(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Criteria must be a JSON object.")
        return value


class EventBadgeSerializer(serializers.ModelSerializer):
    badge_template_name = serializers.CharField(
        source="badge_template.name",
        read_only=True,
    )
    event_title = serializers.CharField(source="event.title", read_only=True)
    badge_template = serializers.PrimaryKeyRelatedField(
        queryset=BadgeTemplate.objects.filter(is_active=True)
    )

    class Meta:
        model = EventBadge
        fields = [
            "id",
            "event",
            "event_title",
            "badge_template",
            "badge_template_name",
            "eligibility_rules",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["id", "event", "event_title", "badge_template_name", "created_at"]

    def validate_eligibility_rules(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Eligibility rules must be a JSON object."
            )
        return value

    def validate(self, attrs):
        template = attrs.get(
            "badge_template",
            self.instance.badge_template if self.instance else None,
        )
        if template and not template.is_active:
            raise serializers.ValidationError({
                "badge_template": "An inactive badge template cannot be assigned."
            })
        return attrs
