"""The carrier's keywords (decision 0162): the switches for the system's
own replies to HELP and START, both off, existing installs included, since
the carrier already answers both; and the reply to START, whose starting
wording is copied in, with its history, as 0015 did for the receipt."""

import yaml
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


def forwards(apps, schema_editor):
    data = yaml.safe_load((settings.DATA_DIR / "message-templates.yaml").read_text())
    text = {entry["key"]: entry.get("text") for entry in data["templates"]}.get("opt_in_reply")
    if not text:
        return
    MessageTemplate = apps.get_model("messaging", "MessageTemplate")
    saved, made = MessageTemplate.objects.get_or_create(key="opt_in_reply", defaults={"text": text, "updated_at": timezone.now()})
    if made:
        apps.get_model("messaging", "HistoricalMessageTemplate").objects.create(
            id=saved.pk, key=saved.key, text=saved.text, updated_at=saved.updated_at, history_date=saved.updated_at,
            history_type="+", history_change_reason="The reply to START (decision 0162)",
        )


def backwards(apps, schema_editor):
    apps.get_model("messaging", "MessageTemplate").objects.filter(key="opt_in_reply").delete()


class Migration(migrations.Migration):

    dependencies = [
        ('messaging', '0015_payment_wording'),
    ]

    operations = [
        migrations.AddField(
            model_name='historicaltextschedule',
            name='help_reply_on',
            field=models.BooleanField(default=False, help_text='The carrier already sends its own standard reply to HELP. On, the customer gets this one too.', verbose_name="Send the system's reply to HELP"),
        ),
        migrations.AddField(
            model_name='historicaltextschedule',
            name='opt_in_reply_on',
            field=models.BooleanField(default=False, help_text='The carrier already sends its own standard reply to START and UNSTOP. On, the customer gets this one too.', verbose_name="Send the system's reply to START"),
        ),
        migrations.AddField(
            model_name='textschedule',
            name='help_reply_on',
            field=models.BooleanField(default=False, help_text='The carrier already sends its own standard reply to HELP. On, the customer gets this one too.', verbose_name="Send the system's reply to HELP"),
        ),
        migrations.AddField(
            model_name='textschedule',
            name='opt_in_reply_on',
            field=models.BooleanField(default=False, help_text='The carrier already sends its own standard reply to START and UNSTOP. On, the customer gets this one too.', verbose_name="Send the system's reply to START"),
        ),
        migrations.AlterField(
            model_name='message',
            name='kind',
            field=models.CharField(blank=True, choices=[('confirmation_request', 'Confirmation request'), ('booking_confirmation', 'Booking confirmation'), ('change_notice', 'Change notice'), ('cancellation_notice', 'Cancellation notice'), ('help_reply', 'Reply to HELP'), ('opt_in_reply', 'Reply to START'), ('reminder', 'Reminder'), ('review_request', 'Review request'), ('on_my_way', 'On my way'), ('payment_link', 'Payment link'), ('receipt', 'Receipt'), ('opt_out', 'STOP reply'), ('opt_in', 'START reply'), ('help', 'HELP reply'), ('confirm_reply', 'YES reply'), ('reply', 'Customer reply')], max_length=30),
        ),
        migrations.RunPython(forwards, backwards),
    ]
