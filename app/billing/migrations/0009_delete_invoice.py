"""The Invoice model goes: nothing ever wrote to it, and a job's receipt
page, which is its invoice, reads the job (decision 0190). It stops, with
nothing changed, if the table has any rows."""

from django.db import migrations


def stop_if_any(apps, schema_editor):
    count = apps.get_model("billing", "Invoice").objects.count()
    if count:
        raise RuntimeError(f"The invoice table has {count} row(s), and nothing should have written any. Look at them before deleting the table.")


class Migration(migrations.Migration):

    dependencies = [
        ("billing", "0008_split_changes"),
    ]

    operations = [
        migrations.RunPython(stop_if_any, migrations.RunPython.noop),
        migrations.DeleteModel(name="Invoice"),
    ]
