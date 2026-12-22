from django.db import migrations, models


class Migration(migrations.Migration):
    """The total typed after tax on Reprice (decision 0177). Nullable, and
    ignored by the code before it."""

    dependencies = [
        ('appointments', '0018_customer_pricing'),
    ]

    operations = [
        migrations.AddField(
            model_name='appointment',
            name='typed_total',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True),
        ),
        migrations.AddField(
            model_name='historicalappointment',
            name='typed_total',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True),
        ),
    ]
