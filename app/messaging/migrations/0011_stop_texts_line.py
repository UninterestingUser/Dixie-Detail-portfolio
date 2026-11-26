"""The required opt-out line becomes "Reply STOP to stop texts." (decision
0139): the saved wording of each text that must end with it is rewritten,
and each change is recorded in the template's history. Texts already
queued keep their words. Going back restores the old line."""

from django.db import migrations
from django.utils import timezone

OLD, NEW = "Reply STOP to opt out.", "Reply STOP to stop texts."
# The templates with stop_line in data/message-templates.yaml.
KEYS = ["confirmation_request", "booking_confirmation", "reminder"]


def rewrite(apps, frm, to, reason):
    MessageTemplate = apps.get_model("messaging", "MessageTemplate")
    History = apps.get_model("messaging", "HistoricalMessageTemplate")
    for saved in MessageTemplate.objects.filter(key__in=KEYS):
        if frm not in saved.text:
            continue
        saved.text, saved.updated_at = saved.text.replace(frm, to), timezone.now()
        saved.save(update_fields=["text", "updated_at"])
        History.objects.create(
            id=saved.pk, key=saved.key, text=saved.text, updated_at=saved.updated_at, history_date=saved.updated_at,
            history_type="~", history_change_reason=reason,
        )


def forwards(apps, schema_editor):
    rewrite(apps, OLD, NEW, "Opt-out line changed to \"Reply STOP to stop texts.\"")


def backwards(apps, schema_editor):
    rewrite(apps, NEW, OLD, "Opt-out line changed back")


class Migration(migrations.Migration):

    dependencies = [
        ("messaging", "0010_rename_placeholders"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
