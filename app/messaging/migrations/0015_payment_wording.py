"""The payment link and the receipt get their Phase 4, Step 5 wording
(decision 0144). The payment link's saved wording is replaced only where it
is still the starting wording migration 0005 copied in (with 0010's
placeholder names); an edited one is kept, and the control app shows it to
change by hand. The receipt had no wording, so it is copied in. Each
change is in the template's history."""

import yaml
from django.conf import settings
from django.db import migrations
from django.utils import timezone

OLD_PAYMENT_LINK = "Dixie Detail: Your detail is complete. Total due is {price}. Pay here: {payment_link} Thank you!"


def file_wording():
    data = yaml.safe_load((settings.DATA_DIR / "message-templates.yaml").read_text())
    return {entry["key"]: entry.get("text") for entry in data["templates"]}


def history(apps, saved, reason):
    apps.get_model("messaging", "HistoricalMessageTemplate").objects.create(
        id=saved.pk, key=saved.key, text=saved.text, updated_at=saved.updated_at, history_date=saved.updated_at,
        history_type="~", history_change_reason=reason,
    )


def forwards(apps, schema_editor):
    MessageTemplate = apps.get_model("messaging", "MessageTemplate")
    wording = file_wording()
    saved = MessageTemplate.objects.filter(key="payment_link", text=OLD_PAYMENT_LINK).first()
    if saved is not None and wording.get("payment_link"):
        saved.text, saved.updated_at = wording["payment_link"], timezone.now()
        saved.save(update_fields=["text", "updated_at"])
        history(apps, saved, "Phase 4, Step 5 wording")
    if wording.get("receipt"):
        receipt, made = MessageTemplate.objects.get_or_create(key="receipt", defaults={"text": wording["receipt"]})
        if made:
            history(apps, receipt, "Phase 4, Step 5 wording")


def backwards(apps, schema_editor):
    MessageTemplate = apps.get_model("messaging", "MessageTemplate")
    MessageTemplate.objects.filter(key="payment_link").exclude(text=OLD_PAYMENT_LINK).filter(
        text=file_wording().get("payment_link") or "").update(text=OLD_PAYMENT_LINK, updated_at=timezone.now())


class Migration(migrations.Migration):

    dependencies = [
        ("messaging", "0014_payments"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
