"""A closed day's note for customers becomes only the reason: the website
writes the sentence (decision 0197). A note already saved loses a "Closed for"
at its start; anything else stays as the owner typed it. The change history
keeps the old words."""

import re

from django.db import migrations


def drop_closed_for(apps, schema_editor):
    DateException = apps.get_model("scheduling", "DateException")
    for entry in DateException.objects.exclude(customer_note=""):
        reason = re.sub(r"^\s*closed for(\s+|$)", "", entry.customer_note, flags=re.IGNORECASE)
        if reason != entry.customer_note:
            entry.customer_note = reason
            entry.save(update_fields=["customer_note"])


class Migration(migrations.Migration):

    dependencies = [
        ("scheduling", "0012_closed_ranges_and_notes"),
    ]

    operations = [
        migrations.RunPython(drop_closed_for, migrations.RunPython.noop),
    ]
