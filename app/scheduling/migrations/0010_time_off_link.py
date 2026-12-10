# The Time Off copy keeps each event's link to Google Calendar (decision
# 0167). Empty until the next copy, within 5 minutes, fills it.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("scheduling", "0009_business_hours"),
    ]

    operations = [
        migrations.AddField(
            model_name="timeoffevent",
            name="link",
            field=models.URLField(blank=True, max_length=1000),
        ),
    ]
