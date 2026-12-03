"""The banner's hours also set when a job waiting for a text reply goes on
Alerts, under Confirm (decision 0156)."""

from django.db import migrations, models

BANNER_HOURS = models.PositiveSmallIntegerField(
    default=48, help_text="The schedule's banner, and Alerts under Confirm, list unconfirmed jobs that start within this many hours.",
)


class Migration(migrations.Migration):

    dependencies = [
        ("scheduling", "0006_drive_refresh"),
    ]

    operations = [
        migrations.AlterField(model_name="schedulingsettings", name="unconfirmed_banner_hours", field=BANNER_HOURS),
        migrations.AlterField(model_name="historicalschedulingsettings", name="unconfirmed_banner_hours", field=BANNER_HOURS),
    ]
