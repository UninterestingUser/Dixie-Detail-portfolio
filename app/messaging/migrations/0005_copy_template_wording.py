"""Copies each text's starting wording from data/message-templates.yaml
into MessageTemplate, for the owner to edit from (decision 0133). In a
migration of its own, so going back deletes the rows in one transaction
and 0004 alters the table in the next: PostgreSQL refuses both in one."""

import yaml
from django.conf import settings
from django.db import migrations


def copy_wording_in(apps, schema_editor):
    """Each written template's wording from data/message-templates.yaml,
    for the owner to edit from (decision 0133). Saved wording is kept."""
    MessageTemplate = apps.get_model("messaging", "MessageTemplate")
    data = yaml.safe_load((settings.DATA_DIR / "message-templates.yaml").read_text())
    for entry in data["templates"]:
        if entry.get("text"):
            MessageTemplate.objects.get_or_create(key=entry["key"], defaults={"text": entry["text"]})


def clear_wording(apps, schema_editor):
    """Going back: the table had no wording before, and its old required
    consent column can't be added back over rows without one."""
    apps.get_model("messaging", "MessageTemplate").objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("messaging", "0004_editable_templates"),
    ]

    operations = [
        migrations.RunPython(copy_wording_in, clear_wording),
    ]
