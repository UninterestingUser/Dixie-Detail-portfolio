"""One name for the list: "needs you" became Alerts, each one an action item
(decision 0156). The setting and the push category are renamed, and the
pushes waiting or logged under the old category move to the new one."""

from django.db import migrations, models

CATEGORIES = [
    ("booking", "New appointment"), ("change", "Appointment change"), ("action", "New action item"),
    ("digest", "Morning digest"), ("text", "Text message"), ("test", "Test"), ("leave", "Time to leave"),
    ("arrived", "Arrived?"), ("departed", "Departed?"), ("payment", "Card payment to match"),
]


def rename_category(apps, old, new):
    for name in ("Pending", "Log"):
        apps.get_model("notifications", name).objects.filter(category=old).update(category=new)


def forward(apps, schema_editor):
    rename_category(apps, "needs_you", "action")


def backward(apps, schema_editor):
    rename_category(apps, "action", "needs_you")


class Migration(migrations.Migration):

    dependencies = [
        ("notifications", "0004_settings_and_log"),
    ]

    operations = [
        migrations.RenameField(model_name="preference", old_name="needs_you", new_name="action_items"),
        migrations.AlterField(model_name="pending", name="category", field=models.CharField(choices=CATEGORIES, max_length=10)),
        migrations.AlterField(model_name="log", name="category", field=models.CharField(choices=CATEGORIES, max_length=10)),
        migrations.RunPython(forward, backward),
    ]
