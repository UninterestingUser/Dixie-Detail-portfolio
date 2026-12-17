"""The probe of 2026-12-17 (customer-contacts-in-quo.md): Quo takes an
address property, so the address type it took needn't be remembered; a
contact Quo keeps answering 5xx is given up on after a few tries; what a
send left out is kept; and the Quo contacts the system deleted are
remembered, so none is ever taken for a match."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("contacts", "0002_change_triggers"),
    ]

    operations = [
        migrations.RemoveField(model_name="syncstate", name="address_type"),
        migrations.AddField(model_name="quocontact", name="server_errors", field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name="quocontact", name="gave_up_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="quocontact", name="left_out", field=models.CharField(blank=True, max_length=200)),
        migrations.CreateModel(
            name="RemovedQuoContact",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("quo_id", models.CharField(max_length=80, unique=True)),
                ("removed_at", models.DateTimeField(auto_now_add=True)),
            ],
        ),
    ]
