import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

CATEGORIES = [
    ("booking", "New appointment"), ("change", "Appointment change"), ("needs_you", "New action item"),
    ("digest", "Morning digest"), ("text", "Text message"), ("test", "Test"), ("leave", "Time to leave"),
    ("arrived", "Arrived?"), ("departed", "Departed?"), ("payment", "Card payment to match"),
]


class Migration(migrations.Migration):
    """Decision 0148: the new settings, a log of pushes and of pushes not
    sent, and the morning digest decided per person."""

    dependencies = [
        ("notifications", "0003_payments"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField("preference", "bookings", models.BooleanField(default=True, verbose_name="New appointments")),
        migrations.AlterField("preference", "needs_you", models.BooleanField(default=True, verbose_name="New action items")),
        migrations.AlterField("preference", "digest", models.BooleanField(default=True, verbose_name="Morning digest")),
        migrations.AlterField("preference", "job_alerts", models.BooleanField(default=True, verbose_name="Today's job alerts")),
        migrations.AddField("preference", "changes", models.BooleanField(default=True, verbose_name="Appointment changes")),
        migrations.AddField("preference", "texts", models.BooleanField(default=False, verbose_name="SMS text notifications")),
        migrations.AddField("preference", "digest_time", models.TimeField(default=datetime.time(7, 0))),
        migrations.AddField("preference", "digest_on", models.DateField(blank=True, editable=False, null=True)),
        migrations.RemoveField("state", "digest_on"),
        migrations.AlterField("pending", "category", models.CharField(choices=CATEGORIES, max_length=10)),
        migrations.CreateModel(
            name="Log",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("category", models.CharField(choices=CATEGORIES, max_length=10)),
                ("title", models.CharField(max_length=100)),
                ("body", models.CharField(blank=True, max_length=600)),
                ("url", models.CharField(blank=True, max_length=300)),
                ("outcome", models.CharField(choices=[("queued", "Waiting to go"), ("sent", "Sent"), ("failed", "Not delivered"), ("not_sent", "Not sent")], max_length=10)),
                ("reason", models.CharField(blank=True, max_length=200)),
                ("devices", models.PositiveSmallIntegerField(default=0)),
                ("at", models.DateTimeField()),
                ("sent_at", models.DateTimeField(blank=True, null=True)),
                ("user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-at", "-pk"], "indexes": [models.Index(fields=["user", "-at"], name="notification_log_user_at")]},
        ),
        migrations.AddField("pending", "log", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="notifications.log")),
    ]
