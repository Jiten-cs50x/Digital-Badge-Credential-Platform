import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.text import slugify


class Event(models.Model):

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PUBLISHED = "PUBLISHED", "Published"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    title = models.CharField(max_length=200)

    slug = models.SlugField(
        max_length=250,
        unique=True,
        blank=True,
    )

    description = models.TextField()
    venue = models.CharField(max_length=255)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    registration_opens_at = models.DateTimeField()
    registration_closes_at = models.DateTimeField()

    capacity = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Leave empty for unlimited registrations.",
    )

    team_registration_enabled = models.BooleanField(
        default=False,
        help_text="Allow students to create teams for this event.",
    )
    min_team_size = models.PositiveIntegerField(
        default=2,
        help_text="Minimum number of accepted team members, including the leader.",
    )
    max_team_size = models.PositiveIntegerField(
        default=5,
        help_text="Maximum number of accepted and invited team members, including the leader.",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_events",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-starts_at"]
        indexes = [
            models.Index(fields=["status", "starts_at"]),
        ]

    def clean(self):
        super().clean()

        if self.ends_at and self.starts_at and self.ends_at <= self.starts_at:
            raise ValidationError({
                "ends_at": "Event end must be after its start."
            })

        if (
            self.registration_opens_at
            and self.registration_closes_at
            and self.registration_closes_at <= self.registration_opens_at
        ):
            raise ValidationError({
                "registration_closes_at": "Registration closing must be after opening."
            })

        if (
            self.registration_closes_at
            and self.starts_at
            and self.registration_closes_at > self.starts_at
        ):
            raise ValidationError({
                "registration_closes_at": "Registration must close before the event starts."
            })

        if self.min_team_size < 1:
            raise ValidationError({
                "min_team_size": "Minimum team size must be at least 1."
            })

        if self.max_team_size < 1:
            raise ValidationError({
                "max_team_size": "Maximum team size must be at least 1."
            })

        if self.min_team_size > self.max_team_size:
            raise ValidationError({
                "min_team_size": "Minimum team size cannot exceed maximum team size."
            })

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.title) or "event"
            self.slug = f"{base_slug}-{uuid.uuid4().hex[:8]}"
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class EventScheduleHistory(models.Model):
    """Immutable audit snapshot for every event schedule change."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="schedule_history",
    )
    previous_starts_at = models.DateTimeField()
    previous_ends_at = models.DateTimeField()
    new_starts_at = models.DateTimeField()
    new_ends_at = models.DateTimeField()
    previous_registration_opens_at = models.DateTimeField()
    previous_registration_closes_at = models.DateTimeField()
    new_registration_opens_at = models.DateTimeField()
    new_registration_closes_at = models.DateTimeField()
    reason = models.TextField()
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="event_schedule_changes",
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at"]

    def __str__(self):
        return f"Schedule change for {self.event.title} at {self.changed_at}"


# Module-level aliases allow drf-spectacular to resolve nested TextChoices.
EventStatusChoices = Event.Status
