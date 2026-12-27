# Generated for standalone organisational role credentials.

import uuid

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):

    dependencies = [
        ("badges", "0004_credential_replacement_history"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Organisation",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=160)),
                ("slug", models.SlugField(max_length=180, unique=True)),
                ("institution", models.CharField(blank=True, max_length=180)),
                ("description", models.TextField(blank=True)),
                ("website", models.URLField(blank=True, max_length=500)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="created_organisations",
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="OrganisationRoleCredential",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("public_id", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("role_title", models.CharField(max_length=120)),
                ("start_date", models.DateField()),
                ("start_date_precision", models.CharField(
                    choices=[("DAY", "Exact date"), ("MONTH", "Month only")],
                    default="DAY",
                    max_length=10,
                )),
                ("end_date", models.DateField(blank=True, null=True)),
                ("end_date_precision", models.CharField(
                    choices=[("DAY", "Exact date"), ("MONTH", "Month only")],
                    default="DAY",
                    max_length=10,
                )),
                ("issued_at", models.DateTimeField(default=django.utils.timezone.now, editable=False)),
                ("snapshot", models.JSONField(default=dict)),
                ("is_revoked", models.BooleanField(default=False)),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("revocation_reason", models.TextField(blank=True)),
                ("issued_by", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="issued_organisation_role_credentials",
                    to=settings.AUTH_USER_MODEL,
                )),
                ("organisation", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="role_credentials",
                    to="badges.organisation",
                )),
                ("recipient", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="organisation_role_credentials",
                    to=settings.AUTH_USER_MODEL,
                )),
                ("revoked_by", models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="revoked_organisation_role_credentials",
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={"ordering": ["-issued_at"]},
        ),
        migrations.AddConstraint(
            model_name="organisationrolecredential",
            constraint=models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=models.F("start_date")),
                name="org_role_credential_end_after_start",
            ),
        ),
        migrations.AddIndex(
            model_name="organisationrolecredential",
            index=models.Index(
                fields=["recipient", "issued_at"],
                name="org_role_recipient_issued_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="organisationrolecredential",
            index=models.Index(
                fields=["organisation", "role_title"],
                name="org_role_org_title_idx",
            ),
        ),
    ]
