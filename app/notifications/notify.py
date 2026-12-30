"""What the control app notifies, and when (decisions 0140, 0141, 0148 and 0166).

Every notification goes through send(), whichever service or path triggers
it: the control app (a booking, a change, a cancellation, assigning staff,
a test), the public service (a website booking, a customer's text, a Stripe
payment) and the calendar worker (action items, the morning digest, the
job alerts). send() decides for each person whether a push goes, queues it
(Pending) and records the decision with its reason (Log), so the
Notifications screen shows what was sent and what wasn't, and why. Only the
calendar worker sends, with the VAPID private key only it holds (deliver).

Who is told, each kind under its own setting (Preference):

- New appointments (BOOKING): a job booked anywhere, and a person newly
  assigned to a job, to its assigned staff.
- Appointment changes (CHANGE): a job's date and time, its services or a
  cancellation, old value then new, to its assigned staff.
- New action items (ACTION_ITEM): each new item on Alerts, to everyone.
  The worker finds them every COLLECT_EVERY (collect), since they come
  from many places; each is announced once while it lasts (Announced).
- Morning digest (DIGEST): today's jobs and the unconfirmed jobs in the
  next 48 hours, at each person's own time, "No jobs today" on a day
  without any, and the number of open alerts when there are any. Sent
  until DIGEST_UNTIL if the worker was down.
- Today's job alerts (LEAVE, ARRIVED, DEPARTED, and PAYMENT): to the
  job's assigned staff (decision 0141); a Tap to Pay payment to match, to
  whoever is waiting for it (decision 0145).
- SMS text notifications (TEXT): an ordinary text from a customer, to
  everyone who turned it on. Off by default.

A job's people are its assigned staff with a login, or, with nobody
assigned, the default staff member. When none of them has a login, the job's
notifications go to every manager, as their settings say, with the assigned
person's name, and the log says why (decision 0166). Nobody is told of a job
they booked or changed themselves (actor). Test records notify like real ones, with
"(test)" after the title.

Lock screens show notifications, so a push carries only a customer's first
name, the service and the date (a job alert and a change also the times):
never a phone number, an address, a last name or a message's text. Tapping
one opens its screen; a push may carry buttons (Action), each opening its
own screen, or, with post, doing its job at once through a signed link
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
from .models import Announced, Log, Pending, Preference, State, Subscription

log = logging.getLogger(__name__)

COLLECT_EVERY = datetime.timedelta(seconds=30)
GROUP_WINDOW = datetime.timedelta(seconds=60)
CHECK_EVERY = datetime.timedelta(minutes=15)
# A digest the worker missed (it was down at the person's time) still goes until then.
DIGEST_UNTIL = datetime.time(12, 0)
# The times a person can pick for the morning digest: 1:00 to 10:00, in half hours.
DIGEST_TIMES = [datetime.time(hour, minute) for hour in range(1, 11) for minute in (0, 30) if (hour, minute) != (10, 30)]
UNCONFIRMED_WITHIN = datetime.timedelta(hours=48)
# A Departed alert the worker missed by more than this isn't sent.
DEPARTED_FOR = datetime.timedelta(hours=3)
# How long a button's signed link works.
ACTION_LIFETIME = datetime.timedelta(hours=24)
ACTION_SALT = "notifications.action"
KEEP_LOG = datetime.timedelta(days=30)
# The pushes and the decisions not to send listed on the Notifications screen.
SHOWN = 20
C = Pending.Category
JOB_ALERTS = (C.LEAVE, C.ARRIVED, C.DEPARTED)
# Lines in one notification before "and 3 more".
LINES = 4
DIGEST_LINES = 6
# How long a push service keeps trying a device that is off, and how hard.
# A push still waiting after this (the worker was down) isn't sent.
TTL = {C.BOOKING: 24 * 3600, C.CHANGE: 24 * 3600, C.ACTION_ITEM: 24 * 3600, C.TEXT: 24 * 3600,
       C.DIGEST: 6 * 3600, C.TEST: 600, C.LEAVE: 1800, C.ARRIVED: 3600, C.DEPARTED: 3 * 3600, C.PAYMENT: 2 * 3600}
URGENCY = {category: "normal" if category == C.DIGEST else "high" for category in C.values}
GROUPED = (C.BOOKING, C.CHANGE, C.ACTION_ITEM, C.TEXT)
# The setting (a Preference field) that turns each kind on or off. A test always goes.
PREFERENCE = {C.BOOKING: "bookings", C.CHANGE: "changes", C.ACTION_ITEM: "action_items", C.DIGEST: "digest", C.TEXT: "texts",
              **{category: "job_alerts" for category in (*JOB_ALERTS, C.PAYMENT)}}
YOURSELF = {C.BOOKING: "You booked it yourself", C.CHANGE: "You made the change yourself"}
# How a grouped notification counts each kind: (one, many).
COUNTED = {C.BOOKING: ("new appointment", "new appointments"), C.CHANGE: ("appointment change", "appointment changes"),
           C.ACTION_ITEM: ("action item", "action items"), C.TEXT: ("new text", "new texts")}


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
    title: str
    line: str
    url: str
    is_test: bool = False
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


def when_text(moment):
    """Such as "Tue Dec 8, 8:00 AM"."""
    local = timezone.localtime(moment)
    return f"{day_text(moment)}, {local:%-I:%M %p}"


def time_text(value):
    """A digest time as the screen shows it: "7:00", "10:00"."""
    return f"{value.hour}:{value.minute:02d}"


def job_line(first_name, job):
    """What a lock screen may show of a job: first name, service and date."""
    from messaging.templates import service_name

    parts = [first_name, service_name(job) if job else "", day_text(job.scheduled_start) if job else ""]
    return ", ".join(part for part in parts if part)


def cut(lines, most):
    shown = lines[:most]
    if len(lines) > most:
        shown.append(f"and {len(lines) - most} more")
    return "\n".join(shown)


# Who ------------------------------------------------------------------------


def everyone():
    """Every signed-in staff member: the people told of action items, the
    digest and texts, each as their settings say."""
    return list(get_user_model().objects.filter(is_active=True).order_by("pk"))


def managers():
    """Everyone signed in who may act as a manager, superusers included: an
    owner whose staff record lost its account is still told."""
    from staff.authorization import user_is_manager

    return [user for user in everyone() if user_is_manager(user)]


@dataclass
class People:
    """Who a job's notifications go to. With to_managers, why they go to the
    managers, and assigned, whose job it is, for the notification's text."""

    users: list
    to_managers: str = ""
    assigned: str = ""


def no_account(members):
    names = " and ".join(member.name for member in members)
    return f"{names} {'has' if len(members) == 1 else 'have'} no control app account"


def job_people(job):
    """A job's assigned staff with a login, or, with nobody assigned, the
    default staff member; the managers when none of them has a login."""
    from staff.authorization import default_staff

    members = [a.staff_member for a in job.assignments.select_related("staff_member__user").order_by("pk")]
    users = [member.user for member in members if member.user_id]
    if users:
        return People(users)
    if members:
        return People(managers(), no_account(members), f"Assigned to {' and '.join(member.name for member in members)}")
    member = default_staff()
    if member is None:
        return People(managers(), "Nobody is assigned to the job and there is no default staff member", "Nobody assigned")
    if member.user_id is None:
        return People(managers(), f"Nobody is assigned to the job, and {no_account([member])} (the default staff member)",
                      f"Nobody assigned, default {member.name}")
    return People([member.user])


def why_not(user, category, actor, preference, has_device):
    """Why this person gets no push of this kind, or "" when they do."""
    if actor is not None and actor.pk == user.pk:
        return YOURSELF.get(category, "You did it yourself")
    if not user.is_active:
        return "The account is turned off"
    name = PREFERENCE.get(category)
    if name and not getattr(preference, name):
        return f"{Preference._meta.get_field(name).verbose_name} is off"
    if not has_device:
        return "No device turned on"
    return ""


# The one way in ---------------------------------------------------------------


def send(category, *, title, url, users, body="", key="", actions=(), actor=None, is_test=False, nobody="", to_managers="",
         now=None):
    """Queue one notification for each of users who should get it, and log
    the decision for each, sent or not, with the reason. Every notification
    comes through here. users is who it is meant for before their settings
    are applied; nobody says why there is no one; to_managers, why it goes
    to the managers. Returns how many were queued."""
    now = now or timezone.now()
    title = (f"{title} (test)" if is_test else title)[:100]
    body = body[:600]
    url = url[:300]
    to_managers = to_managers[:200]
    users = list({user.pk: user for user in users}.values())
    if not users:
        Log.objects.create(category=category, title=title, body=body, url=url, outcome=Log.Outcome.NOT_SENT,
                           reason=(nobody or "Nobody to notify")[:200], to_managers=to_managers, at=now)
        return 0
    preferences = {preference.user_id: preference for preference in Preference.objects.filter(user__in=users)}
    with_device = set(Subscription.objects.filter(user__in=users).values_list("user_id", flat=True))
    queued = 0
    for user in users:
        reason = why_not(user, category, actor, preferences.get(user.pk) or Preference(user=user), user.pk in with_device)
        entry = Log.objects.create(user=user, category=category, title=title, body=body, url=url, at=now, reason=reason,
                                   to_managers=to_managers, outcome=Log.Outcome.NOT_SENT if reason else Log.Outcome.QUEUED)
        if not reason:
            Pending.objects.create(user=user, category=category, key=key[:80], title=title, body=body, url=url,
                                   actions=[asdict(action) for action in actions], created_at=now, log=entry)
            queued += 1
    return queued


def send_job(category, job, *, body, people=None, **options):
    """send() to a job's people (job_people). Managers told in their place
    see whose job it is first, so a grouped notification shows it too."""
    people = people or job_people(job)
    if people.to_managers:
        body = f"{people.assigned}: {body}"
    return send(category, body=body, users=people.users, to_managers=people.to_managers, is_test=job.is_test,
                nobody="There is no manager to tell" if people.to_managers else "", **options)


# New appointments and changes, from wherever they are made ---------------------


def appointment_booked(job, actor=None, now=None):
    """A job just booked, on the website, in the control app or from a
    request, after its staff were assigned."""
    return send_job(C.BOOKING, job, title="New appointment, unconfirmed" if job.is_unconfirmed else "New appointment",
                    body=job_line(job.customer.first_name, job), url=reverse("appointment", args=[job.pk]),
                    actor=actor, key=f"booking:{job.pk}", now=now)


def assigned(job, members, actor=None, now=None):
    """Staff members just added to a job's crew. One without a login is
    told of through the managers when nobody on the job has one, and logged
    as not sent when someone else on it does."""
    told = {"body": job_line(job.customer.first_name, job), "url": reverse("appointment", args=[job.pk]),
            "actor": actor, "key": f"assigned:{job.pk}", "now": now}
    users = [member.user for member in members if member.user_id]
    without = [member for member in members if not member.user_id]
    queued = 0
    if users:
        queued += send(C.BOOKING, title="Assigned to you", users=users, is_test=job.is_test, **told)
    if without:
        people = job_people(job)
        if people.to_managers:
            queued += send_job(C.BOOKING, job, title="Staff assigned", people=people, **told)
        else:
            send(C.BOOKING, title="Staff assigned", users=[], nobody=no_account(without), is_test=job.is_test, **told)
    return queued


def services_text(job):
    """The job's services as a change shows them: "Full Detail", or with
    its add-ons, "Full Detail + Headlight Restoration"."""
    from messaging.templates import service_name

    add_ons = [line.service.name if line.service_id else line.description
               for line in job.lines.filter(kind="add_on").select_related("service").order_by("position", "id")]
    return " + ".join(part for part in [service_name(job), *add_ons] if part)


def snapshot(job):
    """What a change notification compares: the time, the services and the status."""
    return {"when": when_text(job.scheduled_start), "services": services_text(job), "status": job.get_status_display()}


def appointment_changed(job, before, actor=None, now=None):
    """A job changed from before (snapshot) to what it is now: each of its
    time, services and status that changed, old value then new. Nothing
    when none did."""
    after = snapshot(job)
    changes = [f"{before[name]} → {after[name]}" for name in ("status", "when", "services") if before[name] != after[name]]
    if not changes:
        return 0
    from appointments.models import Appointment

    canceled = job.status == Appointment.Status.CANCELED
    return send_job(C.CHANGE, job, title="Appointment canceled" if canceled else "Appointment changed",
                    body="\n".join([job_line(job.customer.first_name, job), *changes]),
                    url=reverse("appointment", args=[job.pk]), actor=actor, key=f"change:{job.pk}", now=now)


def text_received(message, now=None):
    """An ordinary text from a customer (messaging.webhooks): the first
    name only, never the number or the words."""
    customer = message.customer
    return send(C.TEXT, title="New text message", body=customer.first_name if customer else "A number not on record",
                url=reverse("customer", args=[customer.pk]) if customer else reverse("home"), users=everyone(),
                is_test=customer.is_test if customer else False, key=f"reply:{message.pk}", now=now)


def payment_to_match(charge, job, user, now=None):
    """A Tap to Pay payment, to whoever is waiting for it on job (decision 0145)."""
    from billing import payments
    from messaging.templates import service_name

    return send(C.PAYMENT, title="Card payment to match",
                body=", ".join(part for part in (job.customer.first_name, service_name(job)) if part),
                url=payments.payment_screen(job), key=f"card:{charge.pk}:{job.pk}", users=[user], is_test=job.is_test, now=now)


def gift_card_payment_to_match(charge, sale, user, now=None):
    """A Tap to Pay payment, to whoever is waiting for it on a gift card sale (decision 0199)."""
    from billing import payments

    return send(C.PAYMENT, title="Card payment to match", body=", ".join(part for part in (sale.given_by, "gift card") if part), url=payments.payment_screen(sale),
                key=f"card:{charge.pk}:sale:{sale.pk}", users=[user], is_test=sale.buyer is not None and sale.buyer.is_test, now=now)


def queue_test(user, now=None):
    """A test push to every device the person turned on."""
    return send(C.TEST, title="Test notification", body="Notifications work on this device.", url=reverse("notifications"),
                users=[user], now=now)


# Action items, found by the worker --------------------------------------------


def events(now):
    """{key: Event} for each action item that would be announced now. A
    customer's ordinary text is told as a text (text_received), not here,
    and a device's own failure isn't pushed (action_items.NOT_PUSHED)."""
    from appointments.models import Appointment
    from control import action_items

    found = {}
    items = [item for item in action_items.each_item() if item.key and item.kind not in action_items.NOT_PUSHED]
    jobs = Appointment.objects.in_bulk({item.appointment_id for item in items if item.appointment_id})
    for item in sorted(items, key=lambda item: item.when):
        job = jobs.get(item.appointment_id)
        found[item.key] = Event(item.key, item.title, job_line(item.first_name, job) if job else item.first_name,
                                item.url, item.is_test)
    return found


def collect(now, *, sending=True):
    """Queue a push for each new action item. Without working keys
    (sending False) it only records what is there, so turning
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
        if not sending or not new:
            return 0
        users = everyone()
        return sum(send(C.ACTION_ITEM, title=event.title, body=event.line, url=event.url, key=event.key, users=users,
                        actions=event.actions, is_test=event.is_test, now=now) for event in new)


# The morning digest -------------------------------------------------------------


def digest_text(day, now):
    """(title, body) of the morning digest for day: its jobs, and the jobs
    still unconfirmed in the next UNCONFIRMED_WITHIN."""
    from appointments.models import Appointment
    from messaging.templates import service_name

    start = timezone.make_aware(datetime.datetime.combine(day, datetime.time.min))
    booked = Appointment.objects.filter(status=Appointment.Status.BOOKED).select_related("customer")
    today = list(booked.filter(scheduled_start__gte=start, scheduled_start__lt=start + datetime.timedelta(days=1)).order_by("scheduled_start"))
    unconfirmed = list(booked.filter(
        confirmation=Appointment.Confirmation.UNCONFIRMED, scheduled_start__gte=now, scheduled_start__lt=now + UNCONFIRMED_WITHIN,
    ).order_by("scheduled_start"))
    lines = [", ".join(part for part in (job.customer.first_name, service_name(job)) if part)
             + (" (unconfirmed)" if job.is_unconfirmed else "") + (" (test)" if job.is_test else "") for job in today]
    lines += [f"Unconfirmed: {job_line(job.customer.first_name, job)}" + (" (test)" if job.is_test else "")
              for job in unconfirmed if job not in today]
    title = f"Today: {len(today)} job{'' if len(today) == 1 else 's'}" if today else "No jobs today"
    if unconfirmed:
        title += f", {len(unconfirmed)} unconfirmed in 48 hours"
    return title, cut(lines, DIGEST_LINES)


def with_alerts(body, user):
    """The digest's body, with a last line for the person's open action
    items on Alerts, when there are any (decision 0156)."""
    from control import action_items

    count = action_items.count(user)
    if not count:
        return body
    line = f"Alerts: {count} open"
    return f"{body}\n{line}" if body else line


def digest(now):
    """Each person's morning digest, once a day, from their own time until
    DIGEST_UNTIL; it comes on a day without jobs too."""
    local = timezone.localtime(now)
    if local.time() >= DIGEST_UNTIL:
        return 0
    queued, text = 0, None
    for user in everyone():
        with transaction.atomic():
            preference, _ = Preference.objects.select_for_update().get_or_create(user=user)
            if preference.digest_on == local.date() or local.time() < preference.digest_time:
                continue
            Preference.objects.filter(pk=preference.pk).update(digest_on=local.date())
            text = text or digest_text(local.date(), now)
            queued += send(C.DIGEST, title=text[0], body=with_alerts(text[1], user), url=reverse("schedule"), users=[user], now=now)
    return queued


# Today's job alerts (decision 0141) -------------------------------------------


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


def possessive(name):
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def job_alert(job, category, now):
    """(title, body, actions) for one job alert."""
    from appointments import day_of
    from messaging.templates import service_name

    whose = f"{possessive(job.customer.first_name)} " if job.customer.first_name else ""
    what = f"{whose}{service_name(job)}"
    arrival = timezone.localtime(job.scheduled_start)
    if category == C.LEAVE:
        leave = timezone.localtime(day_of.leave_at(job))
        body = f"Leave by {leave:%-I:%M} for {what} at {arrival:%-I:%M} ({job.drive_minutes} min)"
        actions = [Action("on_my_way", "On my way", action_url(job, "on_my_way"), post=True),
                   Action("directions", "Directions", reverse("appointment-directions", args=[job.pk]))]
        return "Time to leave", body, actions
    if category == C.ARRIVED:
        return "Arrived?", f"{what} at {arrival:%-I:%M %p}", [Action("arrived", "Arrived", action_url(job, "arrived"), post=True)]
    end = timezone.localtime(job.ends_at)
    return "Completed?", f"{what}, expected to end at {end:%-I:%M %p}", [Action("departed", "Completed", action_url(job, "departed"), post=True)]


def due_job_alerts(job, now, buffer_minutes):
    """The job alerts due now, each still worth sending."""
    from appointments import day_of

    due = []
    start, end = job.scheduled_start, job.ends_at
    leave = day_of.leave_at(job, buffer_minutes)
    if leave is not None and leave <= now < start:
        due.append(C.LEAVE)
    if job.arrived_at is None and start <= now < (end or start + datetime.timedelta(hours=1)):
        due.append(C.ARRIVED)
    if job.departed_at is None and end is not None and end <= now < end + DEPARTED_FOR:
        due.append(C.DEPARTED)
    return due


def job_alerts(now):
    """Queue the time-to-leave, Arrived and Departed pushes that are due,
    test jobs included."""
    from appointments import day_of
    from scheduling.models import SchedulingSettings

    from .models import JobAlert

    buffer_minutes = SchedulingSettings.get().leave_buffer_minutes
    jobs = day_of.jobs_on(timezone.localtime(now).date(), tests=True)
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
            queued += send_job(category, job, title=title, body=body, url=reverse("appointment", args=[job.pk]) + "#day-of",
                               actions=actions, now=now)
    return queued


# Sending (the calendar worker) ------------------------------------------------


def payload_of(row):
    tag = "digest" if row.category == C.DIGEST else row.url if row.category in JOB_ALERTS else ""
    # A job's alerts share a tag, so Arrived? takes the place of Time to leave.
    return {"title": row.title, "body": row.body, "url": row.url, "actions": row.actions, **({"tag": tag} if tag else {})}


def grouped(rows):
    """One notification for a person's waiting appointments, changes, items and texts."""
    if len(rows) == 1:
        return payload_of(rows[0])
    parts = []
    for category, (one, many) in COUNTED.items():
        count = sum(row.category == category for row in rows)
        if count:
            parts.append(f"{count} {one if count == 1 else many}")
    lines = [f"{row.title}: {row.body.splitlines()[0]}" if row.body else row.title for row in rows]
    url = reverse("alerts") if all(row.category == C.ACTION_ITEM for row in rows) else reverse("home")
    return {"title": ", ".join(parts), "body": cut(lines, LINES), "url": url, "actions": []}


def send_to(user_id, payload, category, now, report):
    """Post to each of the person's devices: (devices it reached, why none did)."""
    reached, problem = 0, "No device turned on"
    for subscription in Subscription.objects.filter(user_id=user_id):
        result = webpush.send(
            subscription, payload, private_text=settings.VAPID_PRIVATE_KEY, public_text=settings.VAPID_PUBLIC_KEY,
            subject=subject(), ttl=TTL[category], urgency=URGENCY[category],
        )
        if result.ok:
            report.sent += 1
            reached += 1
            Subscription.objects.filter(pk=subscription.pk).update(last_sent_at=now, last_error="", last_error_at=None)
        elif result.gone:
            report.gone += 1
            problem = "The device's push service says it is gone; it was removed"
            subscription.delete()
        else:
            report.failed += 1
            problem = f"{result.status or 'No answer'}: {result.reason}" if result.reason else str(result.status or "No answer")
            Subscription.objects.filter(pk=subscription.pk).update(last_error=problem[:200], last_error_at=now)
    return reached, problem


def settle(rows, outcome, now, reason="", devices=0):
    Log.objects.filter(pk__in=[row.log_id for row in rows if row.log_id]).update(
        outcome=outcome, reason=reason[:200], devices=devices, sent_at=now if outcome == Log.Outcome.SENT else None)


def push(user_id, rows, payload, now, report):
    Pending.objects.filter(pk__in=[row.pk for row in rows]).delete()
    reached, problem = send_to(user_id, payload, rows[0].category, now, report)
    if reached:
        settle(rows, Log.Outcome.SENT, now, devices=reached)
    else:
        settle(rows, Log.Outcome.FAILED, now, reason=problem)


def deliver(now, report=None):
    """Send what is due. A push isn't retried: Alerts stays the list."""
    report = report or Report()
    for user_id in Pending.objects.values_list("user_id", flat=True).distinct().order_by():
        rows = []
        for row in Pending.objects.filter(user_id=user_id):
            if row.created_at + datetime.timedelta(seconds=TTL[row.category]) < now:
                row.delete()
                settle([row], Log.Outcome.NOT_SENT, now, "Too old by the time the calendar worker could send it")
            else:
                rows.append(row)
        for row in rows:
            if row.category not in GROUPED:
                push(user_id, [row], payload_of(row), now, report)
        group = [row for row in rows if row.category in GROUPED]
        items = [row for row in group if row.category == C.ACTION_ITEM]
        live = set(Announced.objects.filter(key__in=[row.key for row in items]).values_list("key", flat=True))
        handled = [row for row in items if row.key not in live]
        if handled:
            Pending.objects.filter(pk__in=[row.pk for row in handled]).delete()
            settle(handled, Log.Outcome.NOT_SENT, now, "Handled before it went")
        group = [row for row in group if row not in handled]
        if group and group[0].created_at <= now - GROUP_WINDOW:
            push(user_id, group, grouped(group), now, report)
    return report


def check_keys(now):
    """Record whether the worker's VAPID keys can send: "" when they can."""
    problem = webpush.key_problem(settings.VAPID_PRIVATE_KEY, settings.VAPID_PUBLIC_KEY)
    State.get()
    State.objects.filter(pk=1).update(keys_checked_at=now, key_problem=problem)
    return problem


def run(now, *, sending):
    """Queue the new action items, each person's digest when it is due and
    the job alerts. Without working keys (sending False) nothing is queued
    here; deliver sends. Old log rows go."""
    report = Report()
    report.queued = collect(now, sending=sending)
    if sending:
        report.queued += digest(now) + job_alerts(now)
    Log.objects.filter(at__lt=now - KEEP_LOG).delete()
    return report


def recent(user):
    """(the person's last SHOWN pushes, the last SHOWN decisions not to send
    one, theirs or with nobody to tell) for the Notifications screen."""
    from django.db.models import Q

    pushes = list(Log.objects.filter(user=user).exclude(outcome=Log.Outcome.NOT_SENT)[:SHOWN])
    skipped = list(Log.objects.filter(Q(user=user) | Q(user=None), outcome=Log.Outcome.NOT_SENT)[:SHOWN])
    return pushes, skipped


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
