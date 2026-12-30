"""Texts: the outbox and the log of every text sent and received, the
numbers that replied STOP, and Quo's webhook deliveries already handled
(docs/reference/text-messages.md, decision 0133).

A text's body is customer data. It is kept here, in the database, and shown
in the control app; it is never written to a log.
"""

import datetime
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from simple_history.models import HistoricalRecords

from core.fields import PhoneField, phone_check


class MessageTemplate(models.Model):
    """The wording of one automated text, as the owner edits it in the
    control app (decision 0133). The rules it must follow (its consent,
    quiet hours, placeholders and STOP line) are in
    data/message-templates.yaml, by key (messaging.templates). A text keeps
    the words it was queued with, so an edit changes only texts queued
    after it."""

    key = models.SlugField(max_length=40, unique=True)
    text = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)

    history = HistoricalRecords()

    def __str__(self):
        return self.key


class Message(models.Model):
    """One text. An outgoing one is queued first and sent by the calendar
    worker (messaging.outbox); an incoming one comes from Quo's webhook
    (messaging.webhooks)."""

    class Direction(models.TextChoices):
        OUTBOUND = "outbound", "Sent"
        INBOUND = "inbound", "Received"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        DELIVERED = "delivered", "Delivered"
        FAILED = "failed", "Failed"
        BLOCKED = "blocked", "Not sent"
        RECEIVED = "received", "Received"

    class Trigger(models.TextChoices):
        # What caused an outgoing text, which decides quiet hours with its
        # template's rule (data/message-templates.yaml, decision 0142).
        CUSTOMER = "customer", "The customer, right then"
        STAFF = "staff", "Someone in the control app"
        SCHEDULER = "scheduler", "The scheduler"

    class Kind(models.TextChoices):
        # Outgoing, each with its template in data/message-templates.yaml.
        CONFIRMATION_REQUEST = "confirmation_request", "Confirmation request"
        BOOKING_CONFIRMATION = "booking_confirmation", "Booking confirmation"
        CHANGE_NOTICE = "change_notice", "Change notice"
        CANCELLATION_NOTICE = "cancellation_notice", "Cancellation notice"
        # Each only while its switch on the Texts screen is on (decision 0162).
        HELP_REPLY = "help_reply", "Reply to HELP"
        OPT_IN_REPLY = "opt_in_reply", "Reply to START"
        # Queued by the scheduler (messaging.scheduled, decision 0136).
        REMINDER = "reminder", "Reminder"
        # Days ahead, for a job booked well ahead (decision 0169).
        ADVANCE_REMINDER = "advance_reminder", "Advance reminder"
        REVIEW_REQUEST = "review_request", "Review request"
        # Tapped by staff on the day (decision 0141).
        ON_MY_WAY = "on_my_way", "On my way"
        # The payment screen and a job paid in full (decision 0144).
        PAYMENT_LINK = "payment_link", "Payment link"
        RECEIPT = "receipt", "Receipt"
        # Incoming, by what the reply was: the carrier's keywords
        # (decision 0162), then YES and anything else.
        OPT_OUT = "opt_out", "STOP reply"
        OPT_IN = "opt_in", "START reply"
        HELP = "help", "HELP reply"
        CONFIRM_REPLY = "confirm_reply", "YES reply"
        # A YES from a number with no appointment-text consent: most likely
        # a yes to the consent question texted by hand (decision 0165).
        CONSENT_YES = "consent_yes", "YES reply, no consent on file"
        REPLY = "reply", "Customer reply"

    customer = models.ForeignKey(
        "customers.Customer", on_delete=models.CASCADE, null=True, blank=True, related_name="messages"
    )
    kind = models.CharField(max_length=30, choices=Kind.choices, blank=True)
    appointment = models.ForeignKey(
        "appointments.Appointment", on_delete=models.SET_NULL, null=True, blank=True, related_name="messages"
    )
    # The gift card sale a payment link is for, instead of a job (decision 0199).
    gift_card_sale = models.ForeignKey(
        "billing.GiftCardSale", on_delete=models.SET_NULL, null=True, blank=True, related_name="messages"
    )
    template = models.ForeignKey(MessageTemplate, on_delete=models.SET_NULL, null=True, blank=True)
    direction = models.CharField(max_length=10, choices=Direction.choices)
    phone = PhoneField()
    body = models.TextField()
    # An outgoing text's parts and encoding as it is sent (messaging.sms,
    # decision 0134): "GSM-7", or "UCS-2" when a character is outside the
    # standard text alphabet. Each part is charged. Empty on texts received
    # and on texts queued before they were recorded.
    parts = models.PositiveSmallIntegerField(null=True, blank=True)
    encoding = models.CharField(max_length=5, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices)
    # Why a text was not sent, or why it failed, in plain words.
    reason = models.CharField(max_length=300, blank=True)
    # Quo's message ID (AC…), once Quo has taken the text.
    provider_message_id = models.CharField(max_length=100, blank=True, db_index=True)
    # This text's own key. Quo has no idempotency key, so the worker sends a
    # text only from the queued state it holds, and after an answer it could
    # not read it asks Quo whether the text went before sending it again.
    idempotency_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    # A hash of the details the text gives, for the duplicate check.
    fingerprint = models.CharField(max_length=64, blank=True)
    # A text the scheduler queued: what it is for, such as the job's start
    # for a reminder. Unique with the job and kind, so running the scheduler
    # twice never queues a text twice (decision 0136). Empty otherwise.
    schedule_key = models.CharField(max_length=60, blank=True)
    # When it was first free to go: when queued, or when quiet hours ended.
    # A text still queued 30 minutes after this goes on Alerts.
    due_at = models.DateTimeField(null=True, blank=True)
    # The earliest time it may go: the end of quiet hours, or a retry's wait.
    send_after = models.DateTimeField(null=True, blank=True)
    # What caused it: the customer's own action right then (a website
    # booking, a YES or HELP reply), someone in the control app, or the
    # scheduler. Empty for an incoming text.
    trigger = models.CharField(max_length=10, choices=Trigger.choices, blank=True)
    # Held by a worker until this time.
    claimed_until = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    # Set when a send was tried and Quo's answer was lost (a timeout or a
    # server error): the next try asks Quo first.
    unsure = models.BooleanField(default=False)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    failed_at = models.DateTimeField(null=True, blank=True)
    # The text this one was sent again from, with Resend.
    resent_from = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="resends")
    # Incoming: Quo's link to the conversation in the Quo app, and when
    # someone marked a reply handled on Alerts.
    quo_link = models.CharField(max_length=500, blank=True)
    handled_at = models.DateTimeField(null=True, blank=True)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            phone_check("phone", "message_phone_10_digits"),
            models.UniqueConstraint(
                fields=["appointment", "kind", "schedule_key"], condition=~models.Q(schedule_key=""),
                name="message_scheduled_once",
            ),
        ]
        indexes = [models.Index(fields=["status", "send_after"])]

    @property
    def kind_words(self):
        """The kind as the screens say it: Early reminder, where the stored
        choice says Advance reminder (decision 0183)."""
        return "Early reminder" if self.kind == self.Kind.ADVANCE_REMINDER else self.get_kind_display()

    def __str__(self):
        return f"{self.get_direction_display()} {self.get_kind_display() or 'text'} {self.created_at:%Y-%m-%d %H:%M}"

    @property
    def can_resend(self):
        return self.direction == self.Direction.OUTBOUND and self.status in (self.Status.FAILED, self.Status.BLOCKED)


class OptOut(models.Model):
    """A number that texted STOP (or another opt-out keyword). Nothing is
    sent to it while active; START or UNSTOP clears it. One row per number, its
    customers' consent history keeps every change."""

    phone = PhoneField(unique=True)
    active = models.BooleanField(default=True)
    # The word that last changed it, such as "STOP" or "START".
    keyword = models.CharField(max_length=20)
    changed_at = models.DateTimeField()

    class Meta:
        constraints = [phone_check("phone", "optout_phone_10_digits")]

    def __str__(self):
        return f"{self.phone} {'opted out' if self.active else 'opted back in'}"


class WebhookDelivery(models.Model):
    """A Quo webhook delivery already handled, by its webhook-id header, so a
    delivery Quo sends again is answered without doing it twice. Kept 7
    days (clean_public_api); Quo stops retrying after about 28 hours."""

    webhook_id = models.CharField(max_length=100, unique=True)
    event_type = models.CharField(max_length=60)
    received_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.webhook_id


class QuoStatus(models.Model):
    """What the services that hold the Quo secrets last saw, for the control
    app, which holds neither (decision 0135). One row. The calendar worker
    writes the sending fields, the public service the webhook fields, each
    with an update of its own fields only. Never a secret, part of one, a
    number or a text's words: only times, yes or no, and Quo's short reason."""

    # The calendar worker, which holds QUO_API_KEY: at its start and every
    # 15 minutes it looks up the from number in Quo, a read that sends nothing.
    has_key = models.BooleanField(default=False)
    sending_checked_at = models.DateTimeField(null=True, blank=True)
    sending_ok = models.BooleanField(default=False)
    sending_error = models.CharField(max_length=200, blank=True)
    sending_ok_at = models.DateTimeField(null=True, blank=True)
    # The public service, which holds QUO_WEBHOOK_SECRET: each webhook it
    # receives, whether its signature verified. Never the body.
    webhook_verified_at = models.DateTimeField(null=True, blank=True)
    webhook_failed_at = models.DateTimeField(null=True, blank=True)
    webhook_failure = models.CharField(max_length=60, blank=True)

    class Meta:
        verbose_name_plural = "Quo status"

    def __str__(self):
        return "Quo status"


class TextSchedule(models.Model):
    """The scheduled texts' switches and timing (decision 0136), and the
    switches for the replies to the carrier's keywords (decision 0162): one row,
    changed by managers on the control app's Texts screen, with its change
    history. Eastern times."""

    reminder_on = models.BooleanField("Send reminders", default=True)
    reminder_time = models.TimeField(
        default=datetime.time(17, 0), help_text="The evening before the job, Eastern. Outside quiet hours."
    )
    # The advance reminder (decision 0169): days before a job booked well
    # ahead, at reminder_time.
    advance_on = models.BooleanField("Send advance reminders", default=True)
    advance_days_before = models.PositiveSmallIntegerField(
        "Days before the job", default=5,
        validators=[MinValueValidator(2, "Pick 2 days or more: the day-before reminder covers the evening before."),
                    MaxValueValidator(60)],
        help_text="Sent at the reminder time, Eastern, this many days before the job.",
    )
    advance_min_lead_days = models.PositiveSmallIntegerField(
        "Only for jobs booked at least", default=14, validators=[MaxValueValidator(365)],
        help_text="Days between booking the job, or moving it to its day, and the job's day.",
    )
    review_on = models.BooleanField("Send review requests", default=True)
    review_delay_minutes = models.PositiveSmallIntegerField(
        default=120, validators=[MaxValueValidator(24 * 60)],
        help_text="Minutes after the job is marked completed.",
    )
    review_quiet_hours_time = models.TimeField(
        default=datetime.time(10, 0),
        help_text="When that falls in quiet hours, it waits until this time, Eastern. Outside quiet hours.",
    )
    review_once_in_days = models.PositiveSmallIntegerField(
        default=90, validators=[MaxValueValidator(730)],
        help_text="A customer gets at most one review request in this many days.",
    )
    # On my way (decision 0141): the tapper's first name, or "We're on the way".
    on_my_way_names_staff = models.BooleanField(
        "On my way gives the first name", default=True,
        help_text="Off: \"Dixie Detail: We're on the way and should arrive around 8:05.\"",
    )
    # The system's own replies to the carrier's keywords (decision 0162).
    # The carrier already answers each in its standard wording, so these
    # are off by default. There is no switch for an opt-out keyword: nothing
    # may follow the carrier's opt-out confirmation.
    help_reply_on = models.BooleanField(
        "Send the system's reply to HELP", default=False,
        help_text="The carrier already sends its own standard reply to HELP. On, the customer gets this one too.",
    )
    opt_in_reply_on = models.BooleanField(
        "Send the system's reply to START", default=False,
        help_text="The carrier already sends its own standard reply to START and UNSTOP. On, the customer gets this one too.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name_plural = "text schedule"

    def __str__(self):
        return "Text schedule"

    def clean(self):
        super().clean()
        days, lead = self.advance_days_before, self.advance_min_lead_days
        if days is not None and lead is not None and lead <= days:
            raise ValidationError({"advance_min_lead_days": f"Make this more than the days before the job ({days})."})

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]


class PreparationNote(models.Model):
    """The preparation note the reminder gives for a group of services, as
    a manager edits it in the control app (decision 0136). Which services
    each note covers, and the starting notes, are in
    data/message-templates.yaml; a note with no saved row uses the file's."""

    key = models.SlugField(max_length=40, unique=True)
    text = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    history = HistoricalRecords()

    def __str__(self):
        return self.key
