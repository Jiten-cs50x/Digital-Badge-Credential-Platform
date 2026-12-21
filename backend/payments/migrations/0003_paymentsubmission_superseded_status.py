from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("payments", "0002_alter_paymentsubmission_receipt"),
    ]

    operations = [
        migrations.AlterField(
            model_name="paymentsubmission",
            name="status",
            field=models.CharField(
                choices=[
                    ("PENDING", "Pending verification"),
                    ("VERIFIED", "Verified"),
                    ("REJECTED", "Rejected"),
                    ("SUPERSEDED", "Superseded by payment adjustment"),
                ],
                default="PENDING",
                max_length=20,
            ),
        ),
    ]
