"""Record what caused each outgoing text (decision 0142), in place of the
triggered flag. Texts already queued or sent get the trigger they had:
the scheduler's by their schedule key, the HELP reply and the confirmation
request from the customer, a booking confirmation from the customer when
its job was confirmed as a known customer's website booking or by a YES
reply, and the rest (On my way, Resend, control-app bookings, changes and
cancellations) from staff."""

from django.db import migrations, models

CUSTOMER_CONFIRMED = ("known_customer", "text_reply")


def fill_trigger(apps, schema_editor):
    Message = apps.get_model("messaging", "Message")
    for message in Message.objects.filter(direction="outbound").select_related("appointment").iterator():
        if message.schedule_key:
            trigger = "scheduler"
        elif message.resent_from_id or message.kind == "on_my_way":
            trigger = "staff"
        elif message.kind in ("help_reply", "confirmation_request"):
            trigger = "customer"
        elif message.kind == "booking_confirmation" and message.appointment and message.appointment.confirmed_how in CUSTOMER_CONFIRMED:
            trigger = "customer"
        else:
            trigger = "staff"
        Message.objects.filter(pk=message.pk).update(trigger=trigger)


class Migration(migrations.Migration):

    dependencies = [
        ("messaging", "0012_on_my_way"),
        ("appointments", "0015_day_of_the_job"),
    ]

    operations = [
        migrations.AddField(
            model_name="message",
            name="trigger",
            field=models.CharField(
                blank=True,
                choices=[("customer", "The customer, right then"), ("staff", "Someone in the control app"), ("scheduler", "The scheduler")],
                max_length=10,
            ),
        ),
        migrations.RunPython(fill_trigger, migrations.RunPython.noop),
        migrations.RemoveField(model_name="message", name="triggered"),
    ]
