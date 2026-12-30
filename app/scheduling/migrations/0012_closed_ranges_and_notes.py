"""Closed days as ranges and yearly repeats, with a note for customers
(decision 0192). Every day already on the list stays one closed date, or one
date with different hours."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("scheduling", "0011_two_scheduling_windows"),
    ]

    operations = [
        operation
        for model in ("dateexception", "historicaldateexception")
        for operation in (
            migrations.AddField(model, "last_date", models.DateField(blank=True, null=True)),
            migrations.AddField(model, "repeats_yearly", models.BooleanField(default=False)),
            migrations.AddField(model, "customer_note", models.CharField(blank=True, default="", max_length=120), preserve_default=False),
        )
    ]
