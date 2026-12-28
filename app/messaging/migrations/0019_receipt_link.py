"""The receipt text gives the link to the job's receipt page (decision
0190). Its saved wording is replaced where it is still the starting wording
0015 copied in. An edited one is kept, with the link added at its end. The
change is in the template's history."""

import yaml
from django.conf import settings
from django.db import migrations
from django.utils import timezone

OLD_RECEIPT = "Dixie Detail: Thank you! We received {price} by {method} on {date} for your {service}, {tip}."
LINK = "{receipt}"


def file_wording():
    data = yaml.safe_load((settings.DATA_DIR / "message-templates.yaml").read_text())
    return {entry["key"]: entry.get("text") for entry in data["templates"]}["receipt"]


def save(apps, saved, text, reason):
    saved.text, saved.updated_at = text, timezone.now()
    saved.save(update_fields=["text", "updated_at"])
    apps.get_model("messaging", "HistoricalMessageTemplate").objects.create(
        id=saved.pk, key=saved.key, text=saved.text, updated_at=saved.updated_at, history_date=saved.updated_at,
        history_type="~", history_change_reason=reason,
    )


def forwards(apps, schema_editor):
    saved = apps.get_model("messaging", "MessageTemplate").objects.filter(key="receipt").first()
    if saved is None or LINK in saved.text:
        return
    text = file_wording() if saved.text == OLD_RECEIPT else f"{saved.text.rstrip()} {LINK}"
    save(apps, saved, text, "The receipt page's link (decision 0190)")


def backwards(apps, schema_editor):
    """The code before this can't fill in {receipt}, so it comes out."""
    saved = apps.get_model("messaging", "MessageTemplate").objects.filter(key="receipt").first()
    if saved is None or LINK not in saved.text:
        return
    text = OLD_RECEIPT if saved.text == file_wording() else " ".join(saved.text.replace(LINK, "").split())
    save(apps, saved, text, "Undone: the receipt page's link")


class Migration(migrations.Migration):

    dependencies = [
        ("messaging", "0018_advance_reminder"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
