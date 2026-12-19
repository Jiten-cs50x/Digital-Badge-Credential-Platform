from rest_framework import serializers

from accounts.models import User
from .models import Attendance, Registration


class RegistrationCreateSerializer(serializers.Serializer):
    """Validate student registration data."""

    answers = serializers.JSONField(required=False, default=dict)

    def validate_answers(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Answers must be a JSON object.")
        return value


class AdminWaitlistCreateSerializer(serializers.Serializer):
    student_id = serializers.IntegerField(min_value=1)
    answers = serializers.JSONField(required=False, default=dict)
    review_notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_student_id(self, value):
        try:
            return User.objects.get(pk=value, role=User.Role.STUDENT)
        except User.DoesNotExist:
            raise serializers.ValidationError("A student with this ID does not exist.")

    def validate_answers(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Answers must be a JSON object.")
        return value

    def validate(self, attrs):
        attrs["student"] = attrs.pop("student_id")
        return attrs


class ParticipantSubstitutionCreateSerializer(serializers.Serializer):
    student_id = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=1000, allow_blank=False, trim_whitespace=True)

    def validate_student_id(self, value):
        try:
            return User.objects.get(pk=value, role=User.Role.STUDENT, is_active=True)
        except User.DoesNotExist:
            raise serializers.ValidationError(
                "An active student account with this ID does not exist."
            )


class AttendanceWriteSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Attendance.Status.choices)
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class AttendanceReadSerializer(serializers.ModelSerializer):
    marked_by_email = serializers.EmailField(source="marked_by.email", read_only=True)

    class Meta:
        model = Attendance
        fields = ["id", "status", "notes", "marked_by_email", "marked_at"]


class RegistrationSerializer(serializers.ModelSerializer):
    event_title = serializers.CharField(source="event.title", read_only=True)
    event_slug = serializers.SlugField(source="event.slug", read_only=True)
    student_email = serializers.EmailField(source="student.email", read_only=True)
    attendance = serializers.SerializerMethodField()

    class Meta:
        model = Registration
        fields = [
            "id", "event_title", "event_slug", "student_email", "answers",
            "status", "submitted_at", "reviewed_at", "review_notes", "attendance",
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
    review_notes = serializers.CharField(required=False, allow_blank=True, default="")


class RegistrationAdmitSerializer(serializers.Serializer):
    """Validate optional notes when an administrator admits a waitlisted student."""

    review_notes = serializers.CharField(required=False, allow_blank=True, default="")
