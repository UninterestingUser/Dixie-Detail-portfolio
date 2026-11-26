"""The owner's names for the text placeholders (decision 0138): the saved
wording of each template is rewritten to the new names, and each change is
recorded in the template's history as a rename. Texts already queued keep
their words. Going back restores the old names."""

from django.db import migrations
from django.utils import timezone

RENAMED = {
    "day_and_date": "date", "arrival": "time", "total": "price", "business_phone": "phone", "preparation": "prep",
    "staff_first_name": "staff_name", "first_name": "customer_name", "review_link": "review",
}


def rename(text, names):
    for old, new in names.items():
        text = text.replace("{" + old + "}", "{" + new + "}")
    return text


def rewrite(apps, names, reason):
    MessageTemplate = apps.get_model("messaging", "MessageTemplate")
    History = apps.get_model("messaging", "HistoricalMessageTemplate")
    for saved in MessageTemplate.objects.all():
        text = rename(saved.text, names)
        if text == saved.text:
            continue
        saved.text, saved.updated_at = text, timezone.now()
        saved.save(update_fields=["text", "updated_at"])
        History.objects.create(
            id=saved.pk, key=saved.key, text=saved.text, updated_at=saved.updated_at, history_date=saved.updated_at,
            history_type="~", history_change_reason=reason,
        )


def forwards(apps, schema_editor):
    rewrite(apps, RENAMED, "Placeholders renamed")


def backwards(apps, schema_editor):
    rewrite(apps, {new: old for old, new in RENAMED.items()}, "Placeholders renamed back")


class Migration(migrations.Migration):

    dependencies = [
        ("messaging", "0009_step_2_wording"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
