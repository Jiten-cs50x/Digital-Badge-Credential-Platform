import django.db.models.deletion
import django.utils.timezone
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("events", "0002_event_schedule_history"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="BadgeTemplate",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=120)),
                ("description", models.TextField(blank=True)),
                ("image_url", models.URLField(blank=True, max_length=500)),
                ("criteria", models.JSONField(blank=True, default=dict)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_badge_templates", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="EventBadge",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("eligibility_rules", models.JSONField(blank=True, default=dict)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("badge_template", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="event_badges", to="badges.badgetemplate")),
                ("event", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="event_badges", to="events.event")),
            ],
            options={"ordering": ["event", "badge_template__name"]},
        ),
        migrations.CreateModel(
            name="BadgeAward",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("status", models.CharField(choices=[("PENDING", "Pending"), ("APPROVED", "Approved"), ("REJECTED", "Rejected")], default="PENDING", max_length=20)),
                ("eligibility_reason", models.TextField(blank=True)),
                ("source", models.CharField(choices=[("MANUAL", "Manual nomination"), ("ATTENDANCE", "Attendance"), ("IMPORT", "Import")], default="MANUAL", max_length=20)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("review_notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("event_badge", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="awards", to="badges.eventbadge")),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="reviewed_badge_awards", to=settings.AUTH_USER_MODEL)),
                ("student", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="badge_awards", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="Credential",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("public_id", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("issued_at", models.DateTimeField(default=django.utils.timezone.now, editable=False)),
                ("snapshot", models.JSONField(default=dict)),
                ("is_revoked", models.BooleanField(default=False)),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("revocation_reason", models.TextField(blank=True)),
                ("badge_award", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="credential", to="badges.badgeaward")),
                ("revoked_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="revoked_credentials", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-issued_at"]},
        ),
        migrations.AddConstraint(
            model_name="badgetemplate",
            constraint=models.UniqueConstraint(fields=("name",), name="unique_badge_template_name"),
        ),
        migrations.AddConstraint(
            model_name="eventbadge",
            constraint=models.UniqueConstraint(fields=("event", "badge_template"), name="unique_badge_template_per_event"),
        ),
        migrations.AddConstraint(
            model_name="badgeaward",
            constraint=models.UniqueConstraint(fields=("event_badge", "student"), name="unique_student_award_per_event_badge"),
        ),
        migrations.AddIndex(
            model_name="badgeaward",
            index=models.Index(fields=["event_badge", "status"], name="badges_bad_event__f6b3d8_idx"),
        ),
        migrations.AddIndex(
            model_name="badgeaward",
            index=models.Index(fields=["student", "status"], name="badges_bad_student_7f0c6b_idx"),
        ),
        migrations.AddIndex(
            model_name="credential",
            index=models.Index(fields=["is_revoked", "issued_at"], name="badges_cre_is_revo_2d91f0_idx"),
        ),
    ]
