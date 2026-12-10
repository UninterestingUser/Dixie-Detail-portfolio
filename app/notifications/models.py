"""Push notifications in the control app (decisions 0140 and 0148): each
staff member's devices and what they want to hear about, the pushes waiting
to go, what has already been announced, and a log of every push and every
one decided against. Every service queues through notify.send; the calendar
worker sends them."""

import datetime

from django.conf import settings
from django.db import models


class Subscription(models.Model):
    """One device's browser, as its push service knows it. Removed when the
    push service says it is gone, when the person turns it off, or when it
    is removed from the Notifications screen."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_subscriptions")
    # An https URL at a known push service (webpush.allowed_endpoint).
    endpoint = models.CharField(max_length=1000, unique=True)
    # The browser's public key and auth secret, base64url, for encrypting to it.
    p256dh = models.CharField(max_length=100)
    auth = models.CharField(max_length=50)
    # Such as "Chrome on Android", from the browser when it subscribed.
    device = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    # The push service's last refusal, short; empty after a send that worked.
    last_error = models.CharField(max_length=200, blank=True)
    last_error_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.device or 'A device'} ({self.user})"


class Preference(models.Model):
    """What one person is notified of, on every device they turned on
    (decision 0148). A person without a row has the defaults."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_preference")
    bookings = models.BooleanField("New appointments", default=True)
    changes = models.BooleanField("Appointment changes", default=True)
    action_items = models.BooleanField("New action items", default=True)
    digest = models.BooleanField("Morning digest", default=True)
    # Eastern, from 1:00 to 10:00 in the morning, in half hours.
    digest_time = models.TimeField(default=datetime.time(7, 0))
    job_alerts = models.BooleanField("Today's job alerts", default=True)
    texts = models.BooleanField("SMS text notifications", default=False)
    # The day this person's morning digest was last decided (sent or not).
    digest_on = models.DateField(null=True, blank=True, editable=False)

    @classmethod
    def of(cls, user):
        return cls.objects.filter(user=user).first() or cls(user=user)


class Pending(models.Model):
    """One push waiting to go to one person. A new appointment, a change, an
    action item or a text waits GROUP_WINDOW from the first one, so a burst
    goes as one notification; the rest go at once. Each is deleted once sent
    (its Log row says how it went). The text is already cut to what a lock
    screen may show."""

    class Category(models.TextChoices):
        BOOKING = "booking", "New appointment"
        CHANGE = "change", "Appointment change"
        ACTION_ITEM = "action", "New action item"
        DIGEST = "digest", "Morning digest"
        TEXT = "text", "Text message"
        TEST = "test", "Test"
        # To the staff assigned to a job (decision 0141).
        LEAVE = "leave", "Time to leave"
        ARRIVED = "arrived", "Arrived?"
        DEPARTED = "departed", "Departed?"
        # To whoever chose "Card by Tap to Pay" on a job (decision 0145).
        PAYMENT = "payment", "Card payment to match"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    category = models.CharField(max_length=10, choices=Category.choices)
    # The announced item's key (Announced), so one handled before it goes is dropped.
    key = models.CharField(max_length=80, blank=True)
    title = models.CharField(max_length=100)
    body = models.CharField(max_length=600, blank=True)
    url = models.CharField(max_length=300)
    # Buttons on the notification: [{"action", "title", "url"}] (notify.Action).
    actions = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField()
    log = models.ForeignKey("Log", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["created_at", "pk"]


class Log(models.Model):
    """Each push notify.send queued for a person, and each it decided not to
    send, with the reason, for the Notifications screen. A decision with
    nobody to tell has no user. Kept for KEEP_LOG days."""

    class Outcome(models.TextChoices):
        QUEUED = "queued", "Waiting to go"
        SENT = "sent", "Sent"
        FAILED = "failed", "Not delivered"
        NOT_SENT = "not_sent", "Not sent"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    category = models.CharField(max_length=10, choices=Pending.Category.choices)
    title = models.CharField(max_length=100)
    body = models.CharField(max_length=600, blank=True)
    url = models.CharField(max_length=300, blank=True)
    outcome = models.CharField(max_length=10, choices=Outcome.choices)
    # Why it wasn't sent or delivered; empty otherwise.
    reason = models.CharField(max_length=200, blank=True)
    # Why it went to managers in place of the job's own staff (decision
    # 0166); empty otherwise.
    to_managers = models.CharField(max_length=200, blank=True)
    devices = models.PositiveSmallIntegerField(default=0)
    at = models.DateTimeField()
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-at", "-pk"]
        indexes = [models.Index(fields=["user", "-at"], name="notification_log_user_at")]


class Announced(models.Model):
    """An item that has been announced (or was already there when
    notifications began), while it lasts: an action item still on Alerts,
    or a website booking from the last two days. An item that goes away is
    removed, so one that comes back is announced again."""

    key = models.CharField(max_length=80, primary_key=True)
    at = models.DateTimeField()


class State(models.Model):
    """The worker's notifier, one row: whether it has started (its first
    pass announces nothing, only records what is already there), and
    whether its VAPID keys work, for the Notifications screen, since the
    control app holds no private key."""

    started_at = models.DateTimeField(null=True, blank=True)
    keys_checked_at = models.DateTimeField(null=True, blank=True)
    # Empty when the keys work; otherwise why not, never a key.
    key_problem = models.CharField(max_length=200, blank=True)

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]


class JobAlert(models.Model):
    """A job's time-to-leave, Arrived or Departed push, once each (decision
    0141), recorded when it was queued, whoever it went to."""

    appointment = models.ForeignKey("appointments.Appointment", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=10, choices=[(c.value, c.label) for c in (Pending.Category.LEAVE, Pending.Category.ARRIVED, Pending.Category.DEPARTED)])
    at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["appointment", "kind"], name="one_job_alert_of_each_kind")]
