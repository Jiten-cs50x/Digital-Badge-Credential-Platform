from rest_framework import serializers

from accounts.models import User
from config.upload_validation import validate_image_upload
from .models import (
    BadgeAward, BadgeTemplate, CertificateTemplate, Credential, EventBadge,
    Organisation, OrganisationCertificateTemplate, OrganisationRoleCredential,
)


REVIEW_DECISION_CHOICES = [
    (BadgeAward.Status.APPROVED, "Approved"),
    (BadgeAward.Status.REJECTED, "Rejected"),
]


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



class CertificateTemplateSerializer(serializers.ModelSerializer):
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True)

    class Meta:
        model = CertificateTemplate
        fields = [
            "id", "name", "description", "background_image", "field_positions",
            "is_active", "created_by", "created_by_email", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "created_by", "created_by_email", "created_at", "updated_at",
        ]

    def validate_background_image(self, value):
        return validate_image_upload(
            value,
            allowed_formats={"PNG", "JPEG"},
            max_size=10 * 1024 * 1024,
            label="Certificate background",
        )

    def validate_field_positions(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Field positions must be a JSON object.")
        allowed_fields = {
            "student_name", "event_title", "badge_name", "award_category", "issued_at", "credential_id", "qr_code",
        }
        for field_name, config in value.items():
            if field_name not in allowed_fields:
                raise serializers.ValidationError(f"Unsupported certificate field: {field_name}.")
            if not isinstance(config, dict):
                raise serializers.ValidationError(f"Position for {field_name} must be an object.")
            for coordinate in ("x", "y"):
                coordinate_value = config.get(coordinate)
                if not isinstance(coordinate_value, (int, float)) or not 0 <= coordinate_value <= 100:
                    raise serializers.ValidationError(
                        f"{field_name}.{coordinate} must be a number between 0 and 100."
                    )
            if field_name == "qr_code" and "size" in config and (
                not isinstance(config["size"], int) or not 64 <= config["size"] <= 600
            ):
                raise serializers.ValidationError(
                    "qr_code.size must be an integer between 64 and 600."
                )
            if "font_size" in config and (
                not isinstance(config["font_size"], int) or not 8 <= config["font_size"] <= 200
            ):
                raise serializers.ValidationError(
                    f"{field_name}.font_size must be an integer between 8 and 200."
                )
            align = config.get("align", "center")
            if not isinstance(align, str) or align not in {"left", "center", "right"}:
                raise serializers.ValidationError(
                    f"{field_name}.align must be left, center, or right."
                )
            color = config.get("color", "#000000")
            if not isinstance(color, str) or not (
                len(color) == 7 and color.startswith("#")
                and all(char in "0123456789abcdefABCDEF" for char in color[1:])
            ):
                raise serializers.ValidationError(
                    f"{field_name}.color must be a hex color such as #000000."
                )
        return value


class EventBadgeSerializer(serializers.ModelSerializer):
    badge_template_name = serializers.CharField(
        source="badge_template.name",
        read_only=True,
    )
    certificate_template_name = serializers.CharField(
        source="certificate_template.name", read_only=True, allow_null=True
    )
    certificate_template = serializers.PrimaryKeyRelatedField(
        queryset=CertificateTemplate.objects.filter(is_active=True),
        required=False, allow_null=True,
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
            "certificate_template",
            "certificate_template_name",
            "eligibility_rules",
            "is_active",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "event",
            "event_title",
            "badge_template_name",
            "certificate_template_name",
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
    category = serializers.ChoiceField(
        choices=BadgeAward.Category.choices,
        required=False,
        default=BadgeAward.Category.PARTICIPATION,
    )


class ManualCredentialIssueSerializer(serializers.Serializer):
    student_id = serializers.PrimaryKeyRelatedField(
        source="student",
        queryset=User.objects.filter(role=User.Role.STUDENT),
    )
    category = serializers.ChoiceField(
        choices=BadgeAward.Category.choices,
        required=False,
        default=BadgeAward.Category.PARTICIPATION,
    )
    reason = serializers.CharField(
        max_length=1000,
        required=False,
        allow_blank=True,
        default="",
        trim_whitespace=True,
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
            "category",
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
    status = serializers.ChoiceField(choices=REVIEW_DECISION_CHOICES)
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


class TeamCredentialIssueSerializer(serializers.Serializer):
    category = serializers.ChoiceField(
        choices=BadgeAward.Category.choices,
        required=False,
        default=BadgeAward.Category.PARTICIPATION,
    )
    reason = serializers.CharField(
        max_length=1000,
        required=False,
        allow_blank=True,
        default="",
        trim_whitespace=True,
    )


class BulkCredentialIssueSerializer(serializers.Serializer):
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
        model = Credential
        fields = [
            "id",
            "public_id",
            "issued_at",
            "issued_by",
            "issuance_method",
            "replaces",
            "replacement_reason",
            "snapshot",
            "is_revoked",
            "revoked_at",
        ]
        read_only_fields = fields


class CredentialReplacementSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=1000, allow_blank=False, trim_whitespace=True)


class CredentialRevocationSerializer(serializers.Serializer):
    """Validate the administrator's reason for revoking a credential."""

    reason = serializers.CharField(
        max_length=1000,
        allow_blank=False,
        trim_whitespace=True,
    )


class PublicCredentialVerificationSerializer(serializers.ModelSerializer):
    is_valid = serializers.SerializerMethodField()
    replacement_public_id = serializers.SerializerMethodField()
    replaces_public_id = serializers.SerializerMethodField()

    class Meta:
        model = Credential
        fields = [
            "public_id",
            "issued_at",
            "snapshot",
            "is_revoked",
            "revoked_at",
            "replacement_public_id",
            "replaces_public_id",
            "is_valid",
        ]
        read_only_fields = fields

    def get_is_valid(self, obj) -> bool:
        return not obj.is_revoked

    def get_replacement_public_id(self, obj) -> str | None:
        replacement = Credential.objects.filter(replaces=obj).only("public_id").first()
        return str(replacement.public_id) if replacement else None

    def get_replaces_public_id(self, obj) -> str | None:
        return str(obj.replaces.public_id) if obj.replaces_id else None



class OrganisationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organisation
        fields = ["id", "name", "slug", "institution", "description", "website", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class OrganisationRoleCredentialIssueSerializer(serializers.Serializer):
    recipient_id = serializers.PrimaryKeyRelatedField(source="recipient", queryset=User.objects.filter(is_active=True))
    certificate_template_id = serializers.PrimaryKeyRelatedField(
        source="certificate_template",
        queryset=OrganisationCertificateTemplate.objects.filter(is_active=True),
        required=False,
        allow_null=True,
    )
    role_title = serializers.CharField(max_length=120, trim_whitespace=True)
    start_date = serializers.DateField()
    start_date_precision = serializers.ChoiceField(choices=OrganisationRoleCredential.DatePrecision.choices, default=OrganisationRoleCredential.DatePrecision.DAY)
    end_date = serializers.DateField(required=False, allow_null=True, default=None)
    end_date_precision = serializers.ChoiceField(choices=OrganisationRoleCredential.DatePrecision.choices, required=False, default=OrganisationRoleCredential.DatePrecision.DAY)

    def validate(self, attrs):
        for field in ("start_date", "end_date"):
            precision = attrs.get(f"{field}_precision")
            value = attrs.get(field)
            if value and precision == OrganisationRoleCredential.DatePrecision.MONTH and value.day != 1:
                raise serializers.ValidationError({field: "For month-only precision, use the first day of the month as the stored date."})
        if attrs.get("end_date") and attrs["end_date"] < attrs["start_date"]:
            raise serializers.ValidationError({"end_date": "End date cannot precede start date."})
        if attrs.get("end_date") is None:
            attrs["end_date_precision"] = OrganisationRoleCredential.DatePrecision.DAY
        return attrs


class OrganisationRoleCredentialSerializer(serializers.ModelSerializer):
    organisation_name = serializers.CharField(source="organisation.name", read_only=True)
    recipient_name = serializers.SerializerMethodField()
    issued_by_email = serializers.EmailField(source="issued_by.email", read_only=True)

    class Meta:
        model = OrganisationRoleCredential
        fields = [
            "id", "public_id", "organisation", "organisation_name", "recipient",
            "recipient_name", "role_title", "start_date", "start_date_precision",
            "end_date", "end_date_precision", "issued_at", "issued_by",
            "issued_by_email", "snapshot", "is_revoked", "revoked_at",
            "revoked_by", "revocation_reason", "certificate_template",
        ]
        read_only_fields = fields

    def get_recipient_name(self, obj) -> str:
        return " ".join(part for part in [obj.recipient.first_name, obj.recipient.last_name] if part).strip() or "Credential holder"


class PublicOrganisationRoleCredentialSerializer(serializers.ModelSerializer):
    is_valid = serializers.SerializerMethodField()

    class Meta:
        model = OrganisationRoleCredential
        fields = ["public_id", "snapshot", "issued_at", "is_revoked", "revoked_at", "revocation_reason", "is_valid"]
        read_only_fields = fields

    def get_is_valid(self, obj) -> bool:
        return not obj.is_revoked


class OrganisationCertificateTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrganisationCertificateTemplate
        fields = ["id", "organisation", "name", "description", "background_image", "field_positions", "is_active", "created_by", "created_at", "updated_at"]
        read_only_fields = ["id", "organisation", "created_by", "created_at", "updated_at"]

    def validate(self, attrs):
        if self.instance and self.instance.role_credentials.exists():
            protected_fields = {"name", "description", "background_image", "field_positions"}
            changed = [field for field in protected_fields if field in attrs and attrs[field] != getattr(self.instance, field)]
            if changed:
                raise serializers.ValidationError({
                    "detail": "A certificate design already used by an issued credential cannot be modified. Create a new template version instead."
                })
        return attrs

    def validate_background_image(self, value):
        return validate_image_upload(value, allowed_formats={"PNG", "JPEG"}, max_size=10 * 1024 * 1024, label="Organisation certificate background")

    def validate_field_positions(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Field positions must be a JSON object.")
        allowed_fields = {"recipient_name", "role_title", "organisation_name", "institution", "tenure_start", "tenure_end", "issued_at", "credential_id", "qr_code"}
        for field_name, config in value.items():
            if field_name not in allowed_fields or not isinstance(config, dict):
                raise serializers.ValidationError(f"Invalid certificate field configuration: {field_name}.")
            for coordinate in ("x", "y"):
                coordinate_value = config.get(coordinate)
                if not isinstance(coordinate_value, (int, float)) or not 0 <= coordinate_value <= 100:
                    raise serializers.ValidationError(f"{field_name}.{coordinate} must be between 0 and 100.")
            if "font_size" in config and (not isinstance(config["font_size"], int) or not 8 <= config["font_size"] <= 200):
                raise serializers.ValidationError(f"{field_name}.font_size must be between 8 and 200.")
            align = config.get("align", "center")
            if not isinstance(align, str) or align not in {"left", "center", "right"}:
                raise serializers.ValidationError(f"{field_name}.align must be left, center, or right.")
            color = config.get("color", "#000000")
            if not isinstance(color, str) or len(color) != 7 or not color.startswith("#") or any(c not in "0123456789abcdefABCDEF" for c in color[1:]):
                raise serializers.ValidationError(f"{field_name}.color must be a hex color.")
            if field_name == "qr_code" and "size" in config and (not isinstance(config["size"], int) or not 64 <= config["size"] <= 600):
                raise serializers.ValidationError("qr_code.size must be between 64 and 600.")
        return value
