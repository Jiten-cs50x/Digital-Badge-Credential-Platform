import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from .storage import private_payment_storage


class EventPaymentConfig(models.Model):
    """Payment configuration belonging to an event."""

    class TeamPricingMode(models.TextChoices):
        PER_PARTICIPANT = "PER_PARTICIPANT", "Per participant"
        PER_TEAM = "PER_TEAM", "Per team"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.OneToOneField(
        "events.Event",
        on_delete=models.CASCADE,
        related_name="payment_config",
    )
    is_paid = models.BooleanField(default=False)
    fee_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="INR")
    upi_qr = models.ImageField(upload_to="payment_qr/", null=True, blank=True)
    upi_id = models.CharField(max_length=255, blank=True)
    instructions = models.TextField(blank=True)
    team_pricing_mode = models.CharField(
        max_length=20,
        choices=TeamPricingMode.choices,
        default=TeamPricingMode.PER_PARTICIPANT,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(is_paid=False, fee_amount=0) | Q(is_paid=True, fee_amount__gt=0),
                name="valid_event_payment_fee",
            ),
            models.CheckConstraint(
                condition=Q(fee_amount__gte=0),
                name="event_payment_fee_nonnegative",
            ),
        ]

    def clean(self):
        super().clean()
        if self.is_paid and self.fee_amount <= 0:
            raise ValidationError({"fee_amount": "Paid events must have a fee greater than zero."})
        if not self.is_paid and self.fee_amount != 0:
            raise ValidationError({"fee_amount": "Free events must have a zero fee."})

    def __str__(self):
        return f"Payment configuration - {self.event.title}"


class Payment(models.Model):
    """Payment obligation for an individual registration or an entire team."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        VERIFIED = "VERIFIED", "Verified"
        REJECTED = "REJECTED", "Rejected"
        REFUND_PENDING = "REFUND_PENDING", "Refund pending"
        REFUNDED = "REFUNDED", "Refunded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    registration = models.OneToOneField(
        "registrations.Registration",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payment",
    )
    team = models.OneToOneField(
        "registrations.Team",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payment",
    )
    amount_due = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="INR")

    # Immutable-at-creation snapshots; the QR is copied by the payment service.
    upi_qr_snapshot = models.ImageField(
        upload_to="payment_qr_snapshots/",
        null=True,
        blank=True,
    )
    upi_id_snapshot = models.CharField(max_length=255, blank=True)
    instructions_snapshot = models.TextField(blank=True)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(registration__isnull=False, team__isnull=True)
                    | Q(registration__isnull=True, team__isnull=False)
                ),
                name="payment_has_exactly_one_owner",
            ),
            models.CheckConstraint(
                condition=Q(amount_due__gt=0),
                name="payment_amount_must_be_positive",
            ),
        ]
        indexes = [models.Index(fields=["status", "created_at"])]

    def clean(self):
        super().clean()
        if bool(self.registration_id) == bool(self.team_id):
            raise ValidationError("A payment must belong to exactly one registration or team.")
        if self.amount_due is not None and self.amount_due <= 0:
            raise ValidationError({"amount_due": "Payment amount must be greater than zero."})

    def __str__(self):
        return f"Payment {self.pk} - {self.status}"


class PaymentSubmission(models.Model):
    """Payment evidence submission. Rejected attempts remain available for audit."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending verification"
        VERIFIED = "VERIFIED", "Verified"
        REJECTED = "REJECTED", "Rejected"
        SUPERSEDED = "SUPERSEDED", "Superseded by payment adjustment"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="submissions")
    utr = models.CharField(max_length=64)
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2)
    transaction_date = models.DateField()
    payer_name = models.CharField(max_length=255)
    receipt = models.FileField(upload_to="payment_receipts/", storage=private_payment_storage)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payment_submissions",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reviewed_payment_submissions",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-submitted_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_paid__gt=0),
                name="payment_submission_amount_positive",
            ),
            models.UniqueConstraint(
                Lower("utr"),
                name="unique_payment_utr_case_insensitive",
            ),
            models.UniqueConstraint(
                fields=["payment"],
                condition=Q(status="PENDING"),
                name="one_pending_submission_per_payment",
            ),
            models.UniqueConstraint(
                fields=["payment"],
                condition=Q(status="VERIFIED"),
                name="one_verified_submission_per_payment",
            ),
        ]
        indexes = [
            models.Index(fields=["payment", "status"]),
            models.Index(fields=["status", "submitted_at"]),
        ]

    def clean(self):
        super().clean()
        if self.amount_paid is not None and self.amount_paid <= 0:
            raise ValidationError({"amount_paid": "Submitted amount must be greater than zero."})

    def save(self, *args, **kwargs):
        if self.utr:
            self.utr = self.utr.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.utr} - {self.status}"


class PaymentAuditLog(models.Model):
    """Audit history for payment and verification actions."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="audit_logs")
    submission = models.ForeignKey(
        PaymentSubmission,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payment_audit_actions",
    )
    action = models.CharField(max_length=50)
    notes = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["payment", "created_at"])]

    def __str__(self):
        return f"{self.action} - {self.payment_id}"


# Module-level aliases allow drf-spectacular to resolve nested TextChoices.
PaymentStatusChoices = Payment.Status
PaymentSubmissionStatusChoices = PaymentSubmission.Status
