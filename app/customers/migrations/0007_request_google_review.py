"""The customer's "Request Google review", on for everyone to start (decision 0163)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('customers', '0006_consent_source_keyword'),
    ]

    operations = [
        migrations.AddField(
            model_name='customer',
            name='request_google_review',
            field=models.BooleanField(db_default=True, default=True, verbose_name='Request Google review'),
        ),
        migrations.AddField(
            model_name='historicalcustomer',
            name='request_google_review',
            field=models.BooleanField(db_default=True, default=True, verbose_name='Request Google review'),
        ),
    ]
