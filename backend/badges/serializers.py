from rest_framework import serializers

from accounts.models import User
from .models import BadgeAward, BadgeTemplate, EventBadge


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
        read_only_fields = [
            "id",
            "event",
            "event_title",
            "badge_template_name",
            "created_at",
        ]

    def validate_eligibility_rules(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Eligibility rules must be a JSON object."
            )
        return value

    def validate(self, attrs):
        template = attrs.get(
            "badge_template",
            getattr(self.instance, "badge_template", None),
        )
        if template is None:
            return attrs

        if self.instance is not None:
            event = self.instance.event
            assignments = EventBadge.objects.filter(
                event=event,
                badge_template=template,
            ).exclude(pk=self.instance.pk)
        else:
            view = self.context.get("view")
            if view is None or not hasattr(view, "get_event"):
                return attrs
            event = view.get_event()
            assignments = EventBadge.objects.filter(
                event=event,
                badge_template=template,
            )

        if assignments.exists():
            raise serializers.ValidationError({
                "badge_template": (
                    "This badge template is already assigned to this event."
                )
            })
        return attrs


class ManualBadgeAwardCreateSerializer(serializers.Serializer):
    student_id = serializers.PrimaryKeyRelatedField(
        source="student",
        queryset=User.objects.filter(role=User.Role.STUDENT),
    )
    eligibility_reason = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
    )


class BadgeAwardSerializer(serializers.ModelSerializer):
    student_email = serializers.EmailField(source="student.email", read_only=True)
    event_title = serializers.CharField(
        source="event_badge.event.title",
        read_only=True,
    )
    badge_template_name = serializers.CharField(
        source="event_badge.badge_template.name",
        read_only=True,
    )

    class Meta:
        model = BadgeAward
        fields = [
            "id",
            "event_badge",
            "event_title",
            "badge_template_name",
            "student",
            "student_email",
            "status",
            "eligibility_reason",
            "source",
            "reviewed_by",
            "reviewed_at",
            "review_notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields



class BadgeAwardReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            BadgeAward.Status.APPROVED,
            BadgeAward.Status.REJECTED,
        ]
    )
    review_notes = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
    )


class BulkBadgeAwardReviewSerializer(BadgeAwardReviewSerializer):
    award_ids = serializers.ListField(
        child=serializers.UUIDField(),
        allow_empty=False,
        max_length=500,
    )

    def validate_award_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError("Duplicate award IDs are not allowed.")
        return value


class CredentialSerializer(serializers.ModelSerializer):
    class Meta:
        from .models import Credential

        model = Credential
        fields = [
            "id",
            "public_id",
            "issued_at",
            "snapshot",
            "is_revoked",
            "revoked_at",
        ]
        read_only_fields = fields


class PublicCredentialVerificationSerializer(serializers.ModelSerializer):
    is_valid = serializers.SerializerMethodField()

    class Meta:
        from .models import Credential

        model = Credential
        fields = [
            "public_id",
            "issued_at",
            "snapshot",
            "is_revoked",
            "revoked_at",
            "is_valid",
        ]
        read_only_fields = fields

    def get_is_valid(self, obj):
        return not obj.is_revoked
