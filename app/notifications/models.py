"""Push notifications in the control app (decision 0140): each staff
member's devices and what they want to hear about, the pushes waiting to go,
and what has already been announced. The calendar worker sends them; the
control app only stores subscriptions and queues."""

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
    """What one person is notified of, on every device they turned on."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_preference")
    bookings = models.BooleanField("New website bookings", default=True)
    needs_you = models.BooleanField('New "needs you" items', default=True)
    digest = models.BooleanField("Morning summary at 7 AM", default=True)
    job_alerts = models.BooleanField("Alerts for your own jobs", default=True)

    @classmethod
    def of(cls, user):
        return cls.objects.filter(user=user).first() or cls(user=user)


class Pending(models.Model):
    """One push waiting to go to one person. A booking or "needs you" item
    waits GROUP_WINDOW from the first one, so a burst goes as one
    notification; the summary and a test go at once. Each is deleted once
    sent. The text is already cut to what a lock screen may show."""

    class Category(models.TextChoices):
        BOOKING = "booking", "New booking"
        NEEDS_YOU = "needs_you", "Needs you"
        DIGEST = "digest", "Morning summary"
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

    class Meta:
        ordering = ["created_at", "pk"]


class Announced(models.Model):
    """An item that has been announced (or was already there when
    notifications began), while it lasts: a "needs you" item still listed,
    or a website booking from the last two days. An item that goes away is
    removed, so one that comes back is announced again."""

    key = models.CharField(max_length=80, primary_key=True)
    at = models.DateTimeField()


class State(models.Model):
    """The worker's notifier, one row: whether it has started (its first
    pass announces nothing, only records what is already there), the day
    of the last morning summary, and whether its VAPID keys work, for the
    Notifications screen, since the control app holds no private key."""

    started_at = models.DateTimeField(null=True, blank=True)
    digest_on = models.DateField(null=True, blank=True)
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
