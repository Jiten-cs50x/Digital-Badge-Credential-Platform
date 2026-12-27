# Generated for organisation-owned role certificate templates.

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("badges", "0005_organisation_role_credentials"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="OrganisationCertificateTemplate",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=120)),
                ("description", models.TextField(blank=True)),
                ("background_image", models.ImageField(upload_to="organisation_certificate_templates/")),
                ("field_positions", models.JSONField(blank=True, default=dict)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_organisation_certificate_templates", to=settings.AUTH_USER_MODEL)),
                ("organisation", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="certificate_templates", to="badges.organisation")),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.AddConstraint(
            model_name="organisationcertificatetemplate",
            constraint=models.UniqueConstraint(fields=("organisation", "name"), name="unique_org_certificate_template_name"),
        ),
        migrations.AddField(
            model_name="organisationrolecredential",
            name="certificate_template",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="role_credentials", to="badges.organisationcertificatetemplate"),
        ),
    ]
