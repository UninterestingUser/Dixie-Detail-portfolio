"""The reminder and the review request get their Phase 4, Step 2 wording
(decision 0136): the reminder now gives the street and the preparation
notes, and the review request the owner's words. Saved wording is replaced
only where it is still the starting wording migration 0005 copied in; an
edited one is kept, and the control app shows it to change by hand. Each
change is in the template's history."""

import yaml
from django.conf import settings
from django.db import migrations
from django.utils import timezone

OLD = {
    "reminder": "Dixie Detail: Reminder, we arrive tomorrow at {arrival} for your {service}. Please have water and power available near the vehicle. Reply STOP to opt out.",
    "review_request": "Dixie Detail: Thanks for choosing us, {first_name}. If you were happy with your detail, a quick Google review helps a lot: {review_link}",
}


# The data file's placeholders were renamed after this migration (0010,
# decision 0138), and its opt-out line changed (0011, decision 0139); its
# wording is read back as it was in this one's time.
NAMES_THEN = {
    "date": "day_and_date", "time": "arrival", "price": "total", "phone": "business_phone", "prep": "preparation",
    "staff_name": "staff_first_name", "customer_name": "first_name", "review": "review_link",
}


def as_then(text):
    for new, old in NAMES_THEN.items():
        text = text.replace("{" + new + "}", "{" + old + "}")
    # And the opt-out line of its time (0011, decision 0139).
    return text.replace("Reply STOP to stop texts.", "Reply STOP to opt out.")


def new_wording():
    data = yaml.safe_load((settings.DATA_DIR / "message-templates.yaml").read_text())
    return {entry["key"]: as_then(entry["text"]) for entry in data["templates"] if entry["key"] in OLD}


def change(apps, frm, to):
    MessageTemplate = apps.get_model("messaging", "MessageTemplate")
    History = apps.get_model("messaging", "HistoricalMessageTemplate")
    for key in OLD:
        saved = MessageTemplate.objects.filter(key=key, text=frm[key]).first()
        if saved is None:
            continue
        saved.text, saved.updated_at = to[key], timezone.now()
        saved.save(update_fields=["text", "updated_at"])
        History.objects.create(
            id=saved.pk, key=saved.key, text=saved.text, updated_at=saved.updated_at, history_date=saved.updated_at,
            history_type="~", history_change_reason="Phase 4, Step 2 starting wording",
        )


def forwards(apps, schema_editor):
    change(apps, OLD, new_wording())


def backwards(apps, schema_editor):
    change(apps, new_wording(), OLD)


class Migration(migrations.Migration):

    dependencies = [
        ("messaging", "0008_scheduled_texts"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
