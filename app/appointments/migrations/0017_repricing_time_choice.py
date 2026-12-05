"""The time choice beside the price choice in a pricebook publish (decision 0161)."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("appointments", "0016_payments"),
    ]

    operations = [
        migrations.AddField(
            model_name="repricingdecision",
            name="time_choice",
            field=models.CharField(blank=True, choices=[("new", "Take new time"), ("keep", "Keep booked time")], max_length=4),
        ),
        migrations.AddField(
            model_name="repricingdecision",
            name="old_time_on_site_minutes",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="repricingdecision",
            name="new_time_on_site_minutes",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
    ]
