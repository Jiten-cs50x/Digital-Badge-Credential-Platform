import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class BadgeTemplate(models.Model):
    """Reusable definition and artwork for a type of badge."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    image_url = models.URLField(max_length=500, blank=True)
    criteria = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_badge_templates",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                name="unique_badge_template_name",
            )
        ]

    def __str__(self):
        return self.name


class CertificateTemplate(models.Model):
    """Uploaded certificate artwork and coordinates for overlaid credential text."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    background_image = models.ImageField(upload_to="certificate_templates/")
    # Coordinates are percentages (0-100) of the image width/height.
    # Each field can configure x, y, font_size, color, and align.
    field_positions = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_certificate_templates",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class EventBadge(models.Model):
    """Makes a reusable badge template available for a specific event."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.CASCADE,
        related_name="event_badges",
    )
    badge_template = models.ForeignKey(
        BadgeTemplate,
        on_delete=models.PROTECT,
        related_name="event_badges",
    )
    eligibility_rules = models.JSONField(default=dict, blank=True)
    certificate_template = models.ForeignKey(
        CertificateTemplate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="event_badges",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["event", "badge_template__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "badge_template"],
                name="unique_badge_template_per_event",
            )
        ]

    def __str__(self):
        return f"{self.badge_template.name} - {self.event.title}"


class BadgeAward(models.Model):
    """A student's pending, approved, or rejected award for an event badge."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    class Source(models.TextChoices):
        MANUAL = "MANUAL", "Manual nomination"
        ATTENDANCE = "ATTENDANCE", "Attendance"
        IMPORT = "IMPORT", "Import"

    class Category(models.TextChoices):
        PARTICIPATION = "PARTICIPATION", "Participation"
        WINNER = "WINNER", "Winner"
        RUNNER_UP = "RUNNER_UP", "Runner-up"
        FINALIST = "FINALIST", "Finalist"
        VOLUNTEER = "VOLUNTEER", "Volunteer"
        SPEAKER = "SPEAKER", "Speaker"
        ORGANIZER = "ORGANIZER", "Organizer"
        OTHER = "OTHER", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event_badge = models.ForeignKey(
        EventBadge,
        on_delete=models.PROTECT,
        related_name="awards",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="badge_awards",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        default=Category.PARTICIPATION,
    )
    eligibility_reason = models.TextField(blank=True)
    source = models.CharField(
        max_length=20,
        choices=Source.choices,
        default=Source.MANUAL,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reviewed_badge_awards",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["event_badge", "student"],
                name="unique_student_award_per_event_badge",
            )
        ]
        indexes = [
            models.Index(fields=["event_badge", "status"], name="badges_bad_event__f6b3d8_idx"),
            models.Index(fields=["student", "status"], name="badges_bad_student_7f0c6b_idx"),
        ]

    def __str__(self):
        return f"{self.student} - {self.event_badge}"


class Credential(models.Model):
    """Issued, publicly verifiable credential for one approved award."""

    class IssuanceMethod(models.TextChoices):
        AWARD = "AWARD", "Approved award"
        MANUAL = "MANUAL", "Manual issuance"
        REISSUE = "REISSUE", "Replacement issuance"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    badge_award = models.ForeignKey(
        BadgeAward,
        on_delete=models.PROTECT,
        related_name="credentials",
    )
    replaces = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="replacement",
    )
    replacement_reason = models.TextField(blank=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    issued_at = models.DateTimeField(default=timezone.now, editable=False)
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="issued_credentials",
    )
    issuance_method = models.CharField(
        max_length=20,
        choices=IssuanceMethod.choices,
        default=IssuanceMethod.AWARD,
    )
    # Immutable presentation snapshot so later profile/template edits do not
    # rewrite the details represented by an already-issued credential.
    snapshot = models.JSONField(default=dict)
    is_revoked = models.BooleanField(default=False)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="revoked_credentials",
    )
    revocation_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-issued_at"]
        constraints = [
            models.UniqueConstraint(fields=["badge_award"], condition=Q(is_revoked=False), name="unique_active_credential_per_award")
        ]
        indexes = [models.Index(fields=["is_revoked", "issued_at"], name="badges_cre_is_revo_2d91f0_idx")]

    def __str__(self):
        return f"Credential {self.public_id}"


# Module-level aliases allow drf-spectacular to resolve nested TextChoices.
BadgeAwardStatusChoices = BadgeAward.Status


class Organisation(models.Model):
    """An institution, society, club, or other organisation represented on the platform."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True)
    institution = models.CharField(max_length=180, blank=True)
    description = models.TextField(blank=True)
    website = models.URLField(max_length=500, blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_organisations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class OrganisationCertificateTemplate(models.Model):
    """Certificate artwork owned by one organisation."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(Organisation, on_delete=models.CASCADE, related_name="certificate_templates")
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    background_image = models.ImageField(upload_to="organisation_certificate_templates/")
    field_positions = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_organisation_certificate_templates")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["organisation", "name"], name="unique_org_certificate_template_name")
        ]

    def __str__(self):
        return f"{self.organisation.name} - {self.name}"


class OrganisationCertificateTemplate(models.Model):
    """Certificate artwork owned by one organisation."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(Organisation, on_delete=models.CASCADE, related_name="certificate_templates")
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    background_image = models.ImageField(upload_to="organisation_certificate_templates/")
    field_positions = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_organisation_certificate_templates")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["organisation", "name"], name="unique_org_certificate_template_name")
        ]

    def __str__(self):
        return f"{self.organisation.name} - {self.name}"


class OrganisationRoleCredential(models.Model):
    """Standalone, publicly verifiable record of a person's role in an organisation.

    This credential is evidence of a position only. It deliberately has no
    relationship to platform account roles or permissions.
    """

    class DatePrecision(models.TextChoices):
        DAY = "DAY", "Exact date"
        MONTH = "MONTH", "Month only"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.PROTECT,
        related_name="role_credentials",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="organisation_role_credentials",
    )
    certificate_template = models.ForeignKey(
        OrganisationCertificateTemplate,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="role_credentials",
    )
    role_title = models.CharField(max_length=120)
    start_date = models.DateField()
    start_date_precision = models.CharField(
        max_length=10,
        choices=DatePrecision.choices,
        default=DatePrecision.DAY,
    )
    end_date = models.DateField(null=True, blank=True)
    end_date_precision = models.CharField(
        max_length=10,
        choices=DatePrecision.choices,
        default=DatePrecision.DAY,
    )
    issued_at = models.DateTimeField(default=timezone.now, editable=False)
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="issued_organisation_role_credentials",
    )
    snapshot = models.JSONField(default=dict)
    is_revoked = models.BooleanField(default=False)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="revoked_organisation_role_credentials",
    )
    revocation_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-issued_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=models.F("start_date")),
                name="org_role_credential_end_after_start",
            ),
        ]
        indexes = [
            models.Index(
                fields=["recipient", "issued_at"],
                name="org_role_recipient_issued_idx",
            ),
            models.Index(
                fields=["organisation", "role_title"],
                name="org_role_org_title_idx",
            ),
        ]

    def __str__(self):
        return f"{self.role_title} - {self.organisation.name} - {self.recipient}"

    @property
    def is_current(self):
        return not self.is_revoked and self.end_date is None

