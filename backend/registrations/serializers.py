
from rest_framework import serializers

from .models import Attendance, Registration


class RegistrationCreateSerializer(serializers.Serializer):
    """Validate student registration data."""

    answers = serializers.JSONField(required=False, default=dict)

    def validate_answers(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Answers must be a JSON object."
            )
        return value


class AttendanceWriteSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=Attendance.Status.choices
    )
    notes = serializers.CharField(
        required=False,
        allow_blank=True,
        default=""
    )


class AttendanceReadSerializer(serializers.ModelSerializer):
    marked_by_email = serializers.EmailField(
        source="marked_by.email",
        read_only=True
    )

    class Meta:
        model = Attendance
        fields = [
            "id",
            "status",
            "notes",
            "marked_by_email",
            "marked_at",
        ]


class RegistrationSerializer(serializers.ModelSerializer):
    event_title = serializers.CharField(
        source="event.title",
        read_only=True
    )
    event_slug = serializers.SlugField(
        source="event.slug",
        read_only=True
    )
    student_email = serializers.EmailField(
        source="student.email",
        read_only=True
    )
    attendance = serializers.SerializerMethodField()

    class Meta:
        model = Registration
        fields = [
            "id",
            "event_title",
            "event_slug",
            "student_email",
            "answers",
            "status",
            "submitted_at",
            "reviewed_at",
            "review_notes",
            "attendance",
        ]
        read_only_fields = fields

    def get_attendance(self, obj):
        try:
            attendance = obj.attendance
        except Attendance.DoesNotExist:
            return None

        return AttendanceReadSerializer(attendance).data


class RegistrationReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            (Registration.Status.APPROVED, "Approved"),
            (Registration.Status.REJECTED, "Rejected"),
        ]
    )

    review_notes = serializers.CharField(
        required=False,
        allow_blank=True,
        default=""
    )
