"""Maintenance plans take a percentage of the Full Detail hours, and matrix
hours hold three places (decision 0161). Every existing version keeps the
hours it was published with: 100% of Full Detail's."""

from decimal import Decimal

import core.fields
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("pricebook", "0007_add_on_rules"),
    ]

    operations = [
        migrations.AddField(
            model_name="derivedpricerule",
            name="hours_percent",
            field=core.fields.PercentField(decimal_places=3, default=Decimal("100"), max_digits=6),
        ),
        migrations.AddField(
            model_name="historicalderivedpricerule",
            name="hours_percent",
            field=core.fields.PercentField(decimal_places=3, default=Decimal("100"), max_digits=6),
        ),
        migrations.AlterField(
            model_name="price",
            name="one_person_service_hours",
            field=core.fields.HoursField(decimal_places=3, max_digits=6),
        ),
        migrations.AlterField(
            model_name="historicalprice",
            name="one_person_service_hours",
            field=core.fields.HoursField(decimal_places=3, max_digits=6),
        ),
    ]
