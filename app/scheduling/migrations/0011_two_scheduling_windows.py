# Two scheduling windows (decision 0172): the scheduling window becomes the
# website's, and the control app's starts at the same value, so nothing
# changes on deploy. History rows get the same copy, so the change history
# reads the same before and after.

from django.db import migrations, models
from django.db.models import F

WEBSITE_WINDOW_HELP = "How far ahead a customer can book on the website."
CONTROL_APP_WINDOW_HELP = "How far ahead a job can be booked in the control app. A manager can still book past it, with a reason."
UNITS = [("days", "Days"), ("months", "Months")]


def copy_window(apps, schema_editor):
    for name in ("SchedulingSettings", "HistoricalSchedulingSettings"):
        apps.get_model("scheduling", name).objects.update(
            control_app_window=F("website_window"), control_app_window_unit=F("website_window_unit")
        )


class Migration(migrations.Migration):

    dependencies = [
        ("scheduling", "0010_time_off_link"),
    ]

    operations = [
        migrations.RenameField(model_name="schedulingsettings", old_name="scheduling_window", new_name="website_window"),
        migrations.RenameField(model_name="historicalschedulingsettings", old_name="scheduling_window", new_name="website_window"),
        migrations.RenameField(model_name="schedulingsettings", old_name="scheduling_window_unit", new_name="website_window_unit"),
        migrations.RenameField(model_name="historicalschedulingsettings", old_name="scheduling_window_unit", new_name="website_window_unit"),
        migrations.AlterField(model_name="schedulingsettings", name="website_window", field=models.PositiveSmallIntegerField(help_text=WEBSITE_WINDOW_HELP)),
        migrations.AlterField(model_name="historicalschedulingsettings", name="website_window", field=models.PositiveSmallIntegerField(help_text=WEBSITE_WINDOW_HELP)),
        # Added with a stand-in default, filled from the website's, then the default dropped.
        migrations.AddField(model_name="schedulingsettings", name="control_app_window",
                            field=models.PositiveSmallIntegerField(default=90, help_text=CONTROL_APP_WINDOW_HELP), preserve_default=False),
        migrations.AddField(model_name="historicalschedulingsettings", name="control_app_window",
                            field=models.PositiveSmallIntegerField(default=90, help_text=CONTROL_APP_WINDOW_HELP), preserve_default=False),
        migrations.AddField(model_name="schedulingsettings", name="control_app_window_unit",
                            field=models.CharField(choices=UNITS, default="days", max_length=6)),
        migrations.AddField(model_name="historicalschedulingsettings", name="control_app_window_unit",
                            field=models.CharField(choices=UNITS, default="days", max_length=6)),
        migrations.RunPython(copy_window, migrations.RunPython.noop),
    ]
