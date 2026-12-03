"""Alerts (decision 0156): when a customer came back from paying, so Stripe
gone quiet is noticed, and the unpaid-days setting's wording."""

from django.db import migrations, models

UNPAID_DAYS = models.PositiveSmallIntegerField(
    default=3, help_text="A completed job with a balance this many days after it was completed goes on Alerts.",
    verbose_name="Days before an unpaid job is an alert",
)


class Migration(migrations.Migration):

    dependencies = [
        ("billing", "0006_gift_cards"),
    ]

    operations = [
        migrations.AddField(model_name="paylink", name="returned_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AlterField(model_name="paymentsettings", name="unpaid_days", field=UNPAID_DAYS),
        migrations.AlterField(model_name="historicalpaymentsettings", name="unpaid_days", field=UNPAID_DAYS),
    ]
