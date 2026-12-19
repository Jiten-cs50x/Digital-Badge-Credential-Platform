import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("events", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="EventScheduleHistory",
            fields=[
                ("id", models.UUIDField(primary_key=True, serialize=False, editable=False)),
                ("previous_starts_at", models.DateTimeField()),
                ("previous_ends_at", models.DateTimeField()),
                ("new_starts_at", models.DateTimeField()),
                ("new_ends_at", models.DateTimeField()),
                ("previous_registration_opens_at", models.DateTimeField()),
                ("previous_registration_closes_at", models.DateTimeField()),
                ("new_registration_opens_at", models.DateTimeField()),
                ("new_registration_closes_at", models.DateTimeField()),
                ("reason", models.TextField()),
                ("changed_at", models.DateTimeField(auto_now_add=True)),
                ("changed_by", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="event_schedule_changes",
                    to=settings.AUTH_USER_MODEL,
                )),
                ("event", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="schedule_history",
                    to="events.event",
                )),
            ],
            options={"ordering": ["-changed_at"]},
        ),
    ]
