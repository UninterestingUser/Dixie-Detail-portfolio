"""The advance reminder (decision 0169): its settings, on by default,
existing installs included, and its starting wording, copied in with its
history, as 0016 did for the reply to START."""

import django.core.validators
import yaml
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


def forwards(apps, schema_editor):
    data = yaml.safe_load((settings.DATA_DIR / "message-templates.yaml").read_text())
    text = {entry["key"]: entry.get("text") for entry in data["templates"]}.get("advance_reminder")
    if not text:
        return
    MessageTemplate = apps.get_model("messaging", "MessageTemplate")
    saved, made = MessageTemplate.objects.get_or_create(key="advance_reminder", defaults={"text": text, "updated_at": timezone.now()})
    if made:
        apps.get_model("messaging", "HistoricalMessageTemplate").objects.create(
            id=saved.pk, key=saved.key, text=saved.text, updated_at=saved.updated_at, history_date=saved.updated_at,
            history_type="+", history_change_reason="The advance reminder (decision 0169)",
        )


def backwards(apps, schema_editor):
    apps.get_model("messaging", "MessageTemplate").objects.filter(key="advance_reminder").delete()


class Migration(migrations.Migration):

    dependencies = [
        ('messaging', '0017_consent_yes_reply'),
    ]

    operations = [
        migrations.AddField(
            model_name='historicaltextschedule',
            name='advance_days_before',
            field=models.PositiveSmallIntegerField(default=5, help_text='Sent at the reminder time, Eastern, this many days before the job.', validators=[django.core.validators.MinValueValidator(2, 'Pick 2 days or more: the day-before reminder covers the evening before.'), django.core.validators.MaxValueValidator(60)], verbose_name='Days before the job'),
        ),
        migrations.AddField(
            model_name='historicaltextschedule',
            name='advance_min_lead_days',
            field=models.PositiveSmallIntegerField(default=14, help_text="Days between booking the job, or moving it to its day, and the job's day.", validators=[django.core.validators.MaxValueValidator(365)], verbose_name='Only for jobs booked at least'),
        ),
        migrations.AddField(
            model_name='historicaltextschedule',
            name='advance_on',
            field=models.BooleanField(default=True, verbose_name='Send advance reminders'),
        ),
        migrations.AddField(
            model_name='textschedule',
            name='advance_days_before',
            field=models.PositiveSmallIntegerField(default=5, help_text='Sent at the reminder time, Eastern, this many days before the job.', validators=[django.core.validators.MinValueValidator(2, 'Pick 2 days or more: the day-before reminder covers the evening before.'), django.core.validators.MaxValueValidator(60)], verbose_name='Days before the job'),
        ),
        migrations.AddField(
            model_name='textschedule',
            name='advance_min_lead_days',
            field=models.PositiveSmallIntegerField(default=14, help_text="Days between booking the job, or moving it to its day, and the job's day.", validators=[django.core.validators.MaxValueValidator(365)], verbose_name='Only for jobs booked at least'),
        ),
        migrations.AddField(
            model_name='textschedule',
            name='advance_on',
            field=models.BooleanField(default=True, verbose_name='Send advance reminders'),
        ),
        migrations.AlterField(
            model_name='message',
            name='kind',
            field=models.CharField(blank=True, choices=[('confirmation_request', 'Confirmation request'), ('booking_confirmation', 'Booking confirmation'), ('change_notice', 'Change notice'), ('cancellation_notice', 'Cancellation notice'), ('help_reply', 'Reply to HELP'), ('opt_in_reply', 'Reply to START'), ('reminder', 'Reminder'), ('advance_reminder', 'Advance reminder'), ('review_request', 'Review request'), ('on_my_way', 'On my way'), ('payment_link', 'Payment link'), ('receipt', 'Receipt'), ('opt_out', 'STOP reply'), ('opt_in', 'START reply'), ('help', 'HELP reply'), ('confirm_reply', 'YES reply'), ('consent_yes', 'YES reply, no consent on file'), ('reply', 'Customer reply')], max_length=30),
        ),
        migrations.RunPython(forwards, backwards),
    ]
