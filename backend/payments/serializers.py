import re
from datetime import date
from decimal import Decimal

from rest_framework import serializers

from .models import Payment, PaymentSubmission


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
        content_type = getattr(uploaded, "content_type", "")
        expected = self.ALLOWED_TYPES.get(content_type)
        if not expected:
            raise serializers.ValidationError("Only PDF, PNG, and JPEG receipts are accepted.")
        extension, signature = expected
        if not uploaded.name.lower().endswith(extension):
            raise serializers.ValidationError("Receipt extension does not match its file type.")
        header = uploaded.read(len(signature))
        uploaded.seek(0)
        if header != signature:
            raise serializers.ValidationError("Receipt file content does not match its declared type.")
        return uploaded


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
