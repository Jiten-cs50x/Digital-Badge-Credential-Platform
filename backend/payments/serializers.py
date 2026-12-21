import re
from datetime import date
from decimal import Decimal

from rest_framework import serializers
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field

from config.upload_validation import validate_image_upload, validate_pdf_upload

from .models import Payment, PaymentSubmission


PAYMENT_REVIEW_STATUS_CHOICES = [
    (PaymentSubmission.Status.VERIFIED, "Verified"),
    (PaymentSubmission.Status.REJECTED, "Rejected"),
]


class PaymentSubmissionCreateSerializer(serializers.Serializer):
    utr = serializers.CharField(max_length=64, trim_whitespace=True)
    amount_paid = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    transaction_date = serializers.DateField()
    payer_name = serializers.CharField(max_length=255, trim_whitespace=True)
    receipt = serializers.FileField()

    MAX_RECEIPT_SIZE = 5 * 1024 * 1024
    ALLOWED_TYPES = {
        "application/pdf": (".pdf", b"%PDF-"),
        "image/png": (".png", b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": (".jpg", b"\xff\xd8\xff"),
    }

    def validate_utr(self, value):
        value = value.strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{6,64}", value):
            raise serializers.ValidationError("UTR must contain 6–64 letters or numbers.")
        return value

    def validate_transaction_date(self, value):
        if value > date.today():
            raise serializers.ValidationError("Transaction date cannot be in the future.")
        return value

    def validate_payer_name(self, value):
        if not value.strip():
            raise serializers.ValidationError("Payer name cannot be blank.")
        return value.strip()

    def validate_receipt(self, uploaded):
        if uploaded.size > self.MAX_RECEIPT_SIZE:
            raise serializers.ValidationError("Receipt must be 5 MB or smaller.")
        extension = uploaded.name.lower().rsplit(".", 1)[-1] if "." in uploaded.name else ""
        if extension == "pdf":
            return validate_pdf_upload(
                uploaded, max_size=self.MAX_RECEIPT_SIZE, label="Receipt"
            )
        if extension in {"png", "jpg", "jpeg"}:
            return validate_image_upload(
                uploaded,
                allowed_formats={"PNG", "JPEG"},
                max_size=self.MAX_RECEIPT_SIZE,
                label="Receipt",
            )
        raise serializers.ValidationError("Only PDF, PNG, and JPEG receipts are accepted.")


class PaymentSubmissionReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentSubmission
        fields = [
            "id", "utr", "amount_paid", "transaction_date", "payer_name",
            "status", "submitted_at", "reviewed_at", "review_notes",
        ]
        read_only_fields = fields


class MyPaymentSerializer(serializers.ModelSerializer):
    event_title = serializers.CharField(source="registration.event.title", read_only=True)
    team_name = serializers.CharField(source="team.name", read_only=True)
    submissions = PaymentSubmissionReadSerializer(many=True, read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id", "registration", "team", "event_title", "team_name",
            "amount_due", "currency", "upi_id_snapshot", "instructions_snapshot",
            "status", "created_at", "submissions",
        ]
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.team_id:
            data["event_title"] = instance.team.event.title
        return data



class PaymentReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=PAYMENT_REVIEW_STATUS_CHOICES)
    review_notes = serializers.CharField(required=False, allow_blank=True, default="", max_length=2000)

    def validate(self, attrs):
        if (
            attrs["status"] == PaymentSubmission.Status.REJECTED
            and not attrs.get("review_notes", "").strip()
        ):
            raise serializers.ValidationError({
                "review_notes": "A rejection reason is required."
            })
        attrs["review_notes"] = attrs.get("review_notes", "").strip()
        return attrs


class AccountsPaymentQueueSerializer(serializers.ModelSerializer):
    payment_id = serializers.UUIDField(read_only=True)
    event_title = serializers.SerializerMethodField()
    owner_type = serializers.SerializerMethodField()
    owner_label = serializers.SerializerMethodField()
    submitted_by_email = serializers.EmailField(source="submitted_by.email", read_only=True)
    amount_due = serializers.DecimalField(
        source="payment.amount_due", max_digits=10, decimal_places=2, read_only=True
    )
    currency = serializers.CharField(source="payment.currency", read_only=True)

    class Meta:
        model = PaymentSubmission
        fields = [
            "id", "payment_id", "event_title", "owner_type", "owner_label",
            "submitted_by_email", "utr", "amount_paid", "amount_due", "currency",
            "transaction_date", "payer_name", "status", "submitted_at",
        ]
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.STR)
    def get_event_title(self, obj) -> str:
        if obj.payment.registration_id:
            return obj.payment.registration.event.title
        return obj.payment.team.event.title

    @extend_schema_field(OpenApiTypes.STR)
    def get_owner_type(self, obj) -> str:
        return "REGISTRATION" if obj.payment.registration_id else "TEAM"

    @extend_schema_field(OpenApiTypes.STR)
    def get_owner_label(self, obj) -> str:
        if obj.payment.registration_id:
            return obj.payment.registration.student.email
        return obj.payment.team.name
