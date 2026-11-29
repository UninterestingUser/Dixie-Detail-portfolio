"""What the control app notifies, and when (decision 0140). The calendar
worker runs it: it holds VAPID_PRIVATE_KEY, which the control app doesn't.

- collect, every COLLECT_EVERY: a new website booking (confirmed or not, in
  the last BOOKINGS_FOR) and each new "needs you" item (control.needs_you)
  is queued for everyone who wants that kind and has a device turned on.
  What has been announced is recorded (Announced) while it lasts, so each
  item is announced once, and again only if it goes away and comes back.
  The first pass ever only records what is already there.
- digest, from DIGEST_TIME (7 AM Eastern) until DIGEST_UNTIL, once a day:
  today's jobs and the unconfirmed jobs in the next 48 hours.
- job_alerts, every COLLECT_EVERY (decision 0141): to the staff assigned to
  each of today's jobs, "Time to leave" at the leave time (the drive plus
  the time-to-leave buffer before arrival), with On my way and Directions;
  "Arrived?" at the arrival time; "Departed?" at the expected end. Once each
  (JobAlert), and only while it still makes sense: a leave alert before the
  arrival time, Arrived before the end, Departed within DEPARTED_FOR.
- deliver, every pass: a person's bookings and "needs you" items wait
  GROUP_WINDOW from the first one and then go as one notification, so ten
  items in a minute make one. The summary and a test go at once. An item
  handled before its push goes is dropped.

Lock screens show notifications, so a push carries only a customer's first
name, the service and the date (a job alert also its times): never a
phone number, an address, a last name or a message's text. Tapping one
opens its screen; a push may carry buttons (Action), each opening its own
screen, or, with post, doing its job at once through a signed link
(action_url) that the service worker posts to.
"""

import datetime
import logging
from dataclasses import asdict, dataclass, field
from functools import lru_cache

import yaml
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from . import webpush
from .models import Announced, Pending, Preference, State, Subscription

log = logging.getLogger(__name__)

COLLECT_EVERY = datetime.timedelta(seconds=30)
GROUP_WINDOW = datetime.timedelta(seconds=60)
CHECK_EVERY = datetime.timedelta(minutes=15)
BOOKINGS_FOR = datetime.timedelta(days=2)
DIGEST_TIME = datetime.time(7, 0)
# A summary the worker missed (it was down at 7) still goes until then.
DIGEST_UNTIL = datetime.time(12, 0)
UNCONFIRMED_WITHIN = datetime.timedelta(hours=48)
# A Departed alert the worker missed by more than this isn't sent.
DEPARTED_FOR = datetime.timedelta(hours=3)
# How long a button's signed link works.
ACTION_LIFETIME = datetime.timedelta(hours=24)
ACTION_SALT = "notifications.action"
JOB_ALERTS = (Pending.Category.LEAVE, Pending.Category.ARRIVED, Pending.Category.DEPARTED)
# Lines in one notification before "and 3 more".
LINES = 4
DIGEST_LINES = 6
# How long a push service keeps trying a device that is off, and how hard.
TTL = {Pending.Category.BOOKING: 24 * 3600, Pending.Category.NEEDS_YOU: 24 * 3600,
       Pending.Category.DIGEST: 6 * 3600, Pending.Category.TEST: 600,
       Pending.Category.LEAVE: 1800, Pending.Category.ARRIVED: 3600, Pending.Category.DEPARTED: 3 * 3600,
       Pending.Category.PAYMENT: 2 * 3600}
URGENCY = {Pending.Category.BOOKING: "high", Pending.Category.NEEDS_YOU: "high",
           Pending.Category.DIGEST: "normal", Pending.Category.TEST: "high",
           Pending.Category.LEAVE: "high", Pending.Category.ARRIVED: "high", Pending.Category.DEPARTED: "high",
           Pending.Category.PAYMENT: "high"}
GROUPED = (Pending.Category.BOOKING, Pending.Category.NEEDS_YOU)
PREFERENCE = {Pending.Category.BOOKING: "bookings", Pending.Category.NEEDS_YOU: "needs_you", Pending.Category.DIGEST: "digest",
              **{category: "job_alerts" for category in (*JOB_ALERTS, Pending.Category.PAYMENT)}}


@dataclass
class Action:
    """A button on a notification. It opens url, a control app screen
    where whatever it does is done; with post, the service worker posts to
    url instead (a signed link, action_url) and shows the answer, opening
    the screen the answer names, if any. Chrome shows at most two."""

    action: str
    title: str
    url: str
    post: bool = False


@dataclass
class Event:
    key: str
    category: str
    title: str
    line: str
    url: str
    actions: list = field(default_factory=list)


@dataclass
class Report:
    queued: int = 0
    sent: int = 0
    gone: int = 0
    failed: int = 0

    def line(self):
        return f"{self.queued} queued, {self.sent} sent, {self.gone} device(s) gone, {self.failed} failed"


@lru_cache
def subject():
    """VAPID's contact for the push services: the business's website."""
    return yaml.safe_load((settings.DATA_DIR / "business.yaml").read_text())["website"]


def day_text(moment):
    local = timezone.localtime(moment)
    return f"{local:%a %b} {local.day}"


def job_line(first_name, job):
    """What a lock screen may show of a job: first name, service and date."""
    from messaging.templates import service_name

    parts = [first_name, service_name(job) if job else "", day_text(job.scheduled_start) if job else ""]
    return ", ".join(part for part in parts if part)


def events(now):
    """{key: Event} for everything that would be announced now."""
    from appointments.models import Appointment
    from control import needs_you

    found = {}
    bookings = Appointment.objects.filter(
        source=Appointment.Source.WEBSITE, created_at__gte=now - BOOKINGS_FOR, is_test=False,
        status__in=[Appointment.Status.BOOKED, Appointment.Status.REQUESTED],
    ).select_related("customer").order_by("created_at")
    for job in bookings:
        key = f"booking:{job.pk}"
        found[key] = Event(key, Pending.Category.BOOKING, "New booking, unconfirmed" if job.is_unconfirmed else "New booking",
                           job_line(job.customer.first_name, job), reverse("appointment", args=[job.pk]))
    items = [item for item in needs_you.each_item() if not item.is_test and item.key]
    jobs = Appointment.objects.in_bulk({item.appointment_id for item in items if item.appointment_id})
    for item in sorted(items, key=lambda item: item.when):
        job = jobs.get(item.appointment_id)
        found[item.key] = Event(item.key, Pending.Category.NEEDS_YOU, item.title.split(":")[0],
                                job_line(item.first_name, job) if job else item.first_name, item.url)
    return found


def recipients(category):
    """The people who get this kind of push: signed-in staff with a device
    turned on and the kind left on."""
    users = get_user_model().objects.filter(is_active=True, push_subscriptions__isnull=False).distinct().order_by("pk")
    off = set(Preference.objects.filter(**{PREFERENCE[category]: False}).values_list("user_id", flat=True))
    return [user for user in users if user.pk not in off]


def queue(category, now, *, title, body="", url, key="", actions=(), users=None):
    users = recipients(category) if users is None else users
    Pending.objects.bulk_create([
        Pending(user=user, category=category, key=key, title=title, body=body, url=url,
                actions=[asdict(action) for action in actions], created_at=now)
        for user in users
    ])
    return len(users)


def collect(now, *, sending=True):
    """Queue a push for each new booking and "needs you" item. Without
    working keys (sending False) it only records what is there, so turning
    notifications on later announces nothing old."""
    with transaction.atomic():
        state = State.get()
        state = State.objects.select_for_update().get(pk=state.pk)
        current = events(now)
        seen = set(Announced.objects.values_list("key", flat=True))
        Announced.objects.exclude(key__in=list(current)).delete()
        new = [event for key, event in current.items() if key not in seen]
        Announced.objects.bulk_create([Announced(key=event.key, at=now) for event in new])
        if state.started_at is None:
            state.started_at = now
            state.save(update_fields=["started_at"])
            return 0
        if not sending:
            return 0
        queued = 0
        for category in GROUPED:
            users = recipients(category)
            for event in new:
                if event.category == category:
                    queued += queue(category, now, title=event.title, body=event.line, url=event.url, key=event.key,
                                    actions=event.actions, users=users)
        return queued


def digest(now):
    """Queue the morning summary, once a day."""
    from appointments.models import Appointment

    local = timezone.localtime(now)
    if not DIGEST_TIME <= local.time() < DIGEST_UNTIL:
        return 0
    with transaction.atomic():
        state = State.get()
        state = State.objects.select_for_update().get(pk=state.pk)
        if state.digest_on == local.date():
            return 0
        state.digest_on = local.date()
        state.save(update_fields=["digest_on"])
        start = timezone.make_aware(datetime.datetime.combine(local.date(), datetime.time.min))
        booked = Appointment.objects.filter(status=Appointment.Status.BOOKED, is_test=False).select_related("customer")
        today = list(booked.filter(scheduled_start__gte=start, scheduled_start__lt=start + datetime.timedelta(days=1)).order_by("scheduled_start"))
        unconfirmed = list(booked.filter(
            confirmation=Appointment.Confirmation.UNCONFIRMED, scheduled_start__gte=now, scheduled_start__lt=now + UNCONFIRMED_WITHIN,
        ).order_by("scheduled_start"))
        if not today and not unconfirmed:
            return 0
        from messaging.templates import service_name

        lines = [", ".join(part for part in (job.customer.first_name, service_name(job)) if part)
                 + (" (unconfirmed)" if job.is_unconfirmed else "") for job in today]
        lines += [f"Unconfirmed: {job_line(job.customer.first_name, job)}" for job in unconfirmed if job not in today]
        title = f"Today: {len(today) or 'no'} job{'' if len(today) == 1 else 's'}"
        if unconfirmed:
            title += f", {len(unconfirmed)} unconfirmed in 48 hours"
        return queue(Pending.Category.DIGEST, now, title=title, body=cut(lines, DIGEST_LINES), url=reverse("schedule"))


def action_url(appointment, act):
    """A link that does act (on_my_way, arrived or departed) for the job when
    posted to by someone signed in, for ACTION_LIFETIME."""
    token = signing.dumps({"job": appointment.pk, "act": act}, salt=ACTION_SALT, compress=True)
    return reverse("notification-act", args=[token])


def read_action(token):
    """(appointment id, act) from a link, or None when it is altered or old."""
    try:
        data = signing.loads(token, salt=ACTION_SALT, max_age=ACTION_LIFETIME)
    except signing.BadSignature:
        return None
    return data.get("job"), data.get("act")


def job_recipients(job, category):
    """The assigned staff who get a job alert."""
    user_ids = set(job.assignments.exclude(staff_member__user=None).values_list("staff_member__user_id", flat=True))
    return [user for user in recipients(category) if user.pk in user_ids]


def possessive(name):
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def job_alert(job, category, now):
    """(title, body, actions) for one job alert."""
    from appointments import day_of
    from messaging.templates import service_name

    whose = f"{possessive(job.customer.first_name)} " if job.customer.first_name else ""
    what = f"{whose}{service_name(job)}"
    arrival = timezone.localtime(job.scheduled_start)
    if category == Pending.Category.LEAVE:
        leave = timezone.localtime(day_of.leave_at(job))
        body = f"Leave by {leave:%-I:%M} for {what} at {arrival:%-I:%M} ({job.drive_minutes} min)"
        actions = [Action("on_my_way", "On my way", action_url(job, "on_my_way"), post=True),
                   Action("directions", "Directions", reverse("appointment-directions", args=[job.pk]))]
        return "Time to leave", body, actions
    if category == Pending.Category.ARRIVED:
        return "Arrived?", f"{what} at {arrival:%-I:%M %p}", [Action("arrived", "Arrived", action_url(job, "arrived"), post=True)]
    end = timezone.localtime(job.ends_at)
    return "Departed?", f"{what}, expected to end at {end:%-I:%M %p}", [Action("departed", "Departed", action_url(job, "departed"), post=True)]


def due_job_alerts(job, now, buffer_minutes):
    """The job alerts due now, each still worth sending."""
    from appointments import day_of

    due = []
    start, end = job.scheduled_start, job.ends_at
    leave = day_of.leave_at(job, buffer_minutes)
    if leave is not None and leave <= now < start:
        due.append(Pending.Category.LEAVE)
    if job.arrived_at is None and start <= now < (end or start + datetime.timedelta(hours=1)):
        due.append(Pending.Category.ARRIVED)
    if job.departed_at is None and end is not None and end <= now < end + DEPARTED_FOR:
        due.append(Pending.Category.DEPARTED)
    return due


def job_alerts(now):
    """Queue the time-to-leave, Arrived and Departed pushes that are due."""
    from appointments import day_of
    from scheduling.models import SchedulingSettings

    from .models import JobAlert

    buffer_minutes = SchedulingSettings.get().leave_buffer_minutes
    local = timezone.localtime(now)
    jobs = day_of.jobs_on(local.date())
    # A job that started yesterday evening and runs past midnight isn't
    # likely; today's jobs are enough.
    sent = set(JobAlert.objects.filter(appointment__in=jobs).values_list("appointment_id", "kind"))
    queued = 0
    for job in jobs:
        for category in due_job_alerts(job, now, buffer_minutes):
            if (job.pk, category) in sent:
                continue
            JobAlert.objects.create(appointment=job, kind=category, at=now)
            title, body, actions = job_alert(job, category, now)
            queued += queue(category, now, title=title, body=body, url=reverse("appointment", args=[job.pk]) + "#day-of",
                            actions=actions, users=job_recipients(job, category))
    return queued


def queue_test(user, now=None):
    """A test push to every device the person turned on."""
    return queue(Pending.Category.TEST, now or timezone.now(), title="Test notification",
                 body="Notifications work on this device.", url=reverse("notifications"), users=[user])


def cut(lines, most):
    shown = lines[:most]
    if len(lines) > most:
        shown.append(f"and {len(lines) - most} more")
    return "\n".join(shown)


def payload_of(row):
    tag = "digest" if row.category == Pending.Category.DIGEST else row.url if row.category in JOB_ALERTS else ""
    # A job's alerts share a tag, so Arrived? takes the place of Time to leave.
    return {"title": row.title, "body": row.body, "url": row.url, "actions": row.actions, **({"tag": tag} if tag else {})}


def grouped(rows):
    """One notification for a person's waiting bookings and items."""
    if len(rows) == 1:
        return payload_of(rows[0])
    bookings = sum(row.category == Pending.Category.BOOKING for row in rows)
    others = len(rows) - bookings
    parts = []
    if bookings:
        parts.append(f"{bookings} new booking{'' if bookings == 1 else 's'}")
    if others:
        parts.append(f"{others} need{'s' if others == 1 else ''} you")
    lines = [f"{row.title}: {row.body}" if row.body else row.title for row in rows]
    return {"title": ", ".join(parts), "body": cut(lines, LINES), "url": reverse("home"), "actions": []}


def send_to(user_id, payload, category, now, report):
    for subscription in Subscription.objects.filter(user_id=user_id):
        result = webpush.send(
            subscription, payload, private_text=settings.VAPID_PRIVATE_KEY, public_text=settings.VAPID_PUBLIC_KEY,
            subject=subject(), ttl=TTL[category], urgency=URGENCY[category],
        )
        if result.ok:
            report.sent += 1
            Subscription.objects.filter(pk=subscription.pk).update(last_sent_at=now, last_error="", last_error_at=None)
        elif result.gone:
            report.gone += 1
            subscription.delete()
        else:
            report.failed += 1
            reason = f"{result.status or 'No answer'}: {result.reason}" if result.reason else str(result.status or "No answer")
            Subscription.objects.filter(pk=subscription.pk).update(last_error=reason[:200], last_error_at=now)


def deliver(now, report=None):
    """Send what is due. A push isn't retried: "needs you" stays the list."""
    report = report or Report()
    for user_id in Pending.objects.values_list("user_id", flat=True).distinct().order_by():
        rows = list(Pending.objects.filter(user_id=user_id))
        for row in rows:
            if row.category not in GROUPED:
                row.delete()
                send_to(user_id, payload_of(row), row.category, now, report)
        group = [row for row in rows if row.category in GROUPED]
        live = set(Announced.objects.filter(key__in=[row.key for row in group]).values_list("key", flat=True))
        handled = [row.pk for row in group if row.key not in live]
        Pending.objects.filter(pk__in=handled).delete()
        group = [row for row in group if row.key in live]
        if group and group[0].created_at <= now - GROUP_WINDOW:
            Pending.objects.filter(pk__in=[row.pk for row in group]).delete()
            send_to(user_id, grouped(group), group[0].category, now, report)
    return report


def check_keys(now):
    """Record whether the worker's VAPID keys can send: "" when they can."""
    problem = webpush.key_problem(settings.VAPID_PRIVATE_KEY, settings.VAPID_PUBLIC_KEY)
    State.get()
    State.objects.filter(pk=1).update(keys_checked_at=now, key_problem=problem)
    return problem


def run(now, *, sending):
    """Queue what is new, and the morning summary when it is due. Without
    working keys (sending False) nothing is queued; deliver sends."""
    report = Report()
    report.queued = collect(now, sending=sending)
    if sending:
        report.queued += digest(now) + job_alerts(now)
    return report


def reading(now=None):
    """(ok, text) for the Notifications screen: the worker's key check."""
    now = now or timezone.now()
    state = State.objects.filter(pk=1).first()
    if state is None or state.keys_checked_at is None:
        return False, "Not checked yet: the calendar worker hasn't reported."
    local = timezone.localtime(state.keys_checked_at)
    when = f"{local:%-I:%M %p}" if local.date() == timezone.localtime(now).date() else f"{local:%a %b} {local.day}, {local:%-I:%M %p}"
    if state.key_problem:
        return False, f"Not sending: {state.key_problem} (checked {when})"
    if now - state.keys_checked_at > 2 * CHECK_EVERY:
        return False, f"The calendar worker last checked at {when}; it may be stopped."
    return True, f"Ready (checked {when})"
