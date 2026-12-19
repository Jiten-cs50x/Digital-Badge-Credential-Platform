# Generated for participant substitution support.
import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("registrations", "0001_initial"),
        ("events", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name="registration",
            name="status",
            field=models.CharField(
                choices=[
                    ("PENDING", "Pending"),
                    ("APPROVED", "Approved"),
                    ("REJECTED", "Rejected"),
                    ("WAITLISTED", "Waitlisted"),
                    ("CANCELLED", "Cancelled"),
                    ("REPLACED", "Replaced"),
                ],
                default="PENDING",
                max_length=20,
            ),
        ),
        migrations.CreateModel(
            name="ParticipantSubstitution",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("reason", models.TextField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("changed_by", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="participant_substitutions_made",
                    to=settings.AUTH_USER_MODEL,
                )),
                ("event", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="participant_substitutions",
                    to="events.event",
                )),
                ("original_registration", models.OneToOneField(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="substitution_as_original",
                    to="registrations.registration",
                )),
                ("replacement_registration", models.OneToOneField(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="substitution_as_replacement",
                    to="registrations.registration",
                )),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddIndex(
            model_name="participantsubstitution",
            index=models.Index(fields=["event", "created_at"], name="reg_sub_event_created_idx"),
        ),
    ]
