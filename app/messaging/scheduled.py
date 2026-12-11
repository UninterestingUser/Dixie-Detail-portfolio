"""The scheduled texts (decision 0136): the evening-before reminder and the
review request, queued by the calendar worker every few minutes through the
outbox, whose checks (mode, STOP, consent, duplicates, quiet hours) still
run before each send.

Each queued text has a schedule key, unique with its job and kind
(Message.schedule_key), so running the scheduler twice, or two workers at
once, never queues a text twice.

- Reminder: from the reminder time (TextSchedule.reminder_time, 5 PM
  Eastern) on the evening before, for every booked job the next day that
  was booked, or moved to its time, before that day's reminder time; a job
  booked or moved later gets none (its booking confirmation or change
  notice just told the customer). Its key is the job's start, so a job
  moved to another day gets its own reminder that evening, and one queued
  for the old time isn't sent. Not queued in quiet hours: a reminder held
  until morning would say "tomorrow" on the day itself. An unconfirmed
  job's reminder asks for a YES before the STOP line.
- Advance reminder (decision 0169): at the reminder time, TextSchedule.
  advance_days_before days before the job (Eastern), for every booked job
  that day whose lead time, from when it got its current date to that
  date, is at least advance_min_lead_days. Booking the job or moving it to
  another day sets its date; a new time on the same day doesn't. Its key
  is "advance:" and the job's start, so a job moved to another day gets its
  own check. Not queued in quiet hours. At send time it goes only if the
  job is still booked, at the same start, and still qualifies. An
  unconfirmed job's asks for a YES before the STOP line. The day-before
  reminder is sent as well.
- Review request: once per job, queued when the job is marked completed,
  due TextSchedule.review_delay_minutes later; when that falls in quiet
  hours it waits until review_quiet_hours_time. Only for a job completed
  in the last CATCH_UP and started in it too, so marking an old job
  completed, or importing completed jobs, asks no one. At send time it
  goes only if the job is still completed, its "Request Google review" is
  on, the customer's "Request Google review" is on (decision 0163), review
  requests are on, and the customer had none sent in the last
  review_once_in_days. A customer with theirs off gets none queued either.

Consent isn't checked here: the outbox checks it before each send, and
records why a text wasn't sent on the job's page.
"""

import datetime
import logging
from dataclasses import dataclass

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import outbox, placeholders, templates
from .models import Message, TextSchedule

log = logging.getLogger(__name__)

# How often the calendar worker runs the scheduler.
RUN_EVERY = datetime.timedelta(minutes=5)
# A job completed, and started, longer ago than this gets no review request.
CATCH_UP = datetime.timedelta(days=2)


@dataclass
class Report:
    reminders: int = 0
    review_requests: int = 0
    advance_reminders: int = 0

    def line(self):
        return (f"{self.reminders} reminder(s), {self.advance_reminders} advance reminder(s), "
                f"{self.review_requests} review request(s) queued")


def run(now=None):
    """Queue the scheduled texts that are due. Safe to run any number of times."""
    now = now or timezone.now()
    schedule = TextSchedule.get()
    report = Report()
    if schedule.reminder_on:
        report.reminders = queue_reminders(now, schedule)
    if schedule.advance_on:
        report.advance_reminders = queue_advance_reminders(now, schedule)
    if schedule.review_on:
        report.review_requests = queue_review_requests(now, schedule)
    return report


def queue_once(**fields):
    """outbox.queue, or None when the schedule key is already taken."""
    try:
        with transaction.atomic():
            return outbox.queue(trigger=Message.Trigger.SCHEDULER, **fields)
    except IntegrityError:
        return None


def local_moment(day, time):
    return timezone.make_aware(datetime.datetime.combine(day, time))


# Reminders -----------------------------------------------------------------


def reminder_key(job):
    return "start:" + job.scheduled_start.astimezone(datetime.UTC).strftime("%Y-%m-%dT%H:%M")


def reminder_moment(job, schedule):
    """The reminder time on the evening before the job, Eastern."""
    day = timezone.localtime(job.scheduled_start).date() - datetime.timedelta(days=1)
    return local_moment(day, schedule.reminder_time)


def time_set_at(job):
    """When the job got its current start: booked, or last moved."""
    since = job.created_at
    for record in job.history.order_by("-history_date", "-history_id").only("scheduled_start", "history_date"):
        if record.scheduled_start != job.scheduled_start:
            break
        since = record.history_date
    return since


def reminder_details(job):
    return {**templates.booking_details(job), "prep": templates.notes_for(job)}


def queue_reminders(now, schedule):
    from appointments.models import Appointment

    local = timezone.localtime(now)
    moment = local_moment(local.date(), schedule.reminder_time)
    if now < moment or outbox.in_quiet_hours(now):
        return 0
    tomorrow = local.date() + datetime.timedelta(days=1)
    jobs = Appointment.objects.filter(
        status=Appointment.Status.BOOKED,
        scheduled_start__gte=local_moment(tomorrow, datetime.time.min),
        scheduled_start__lt=local_moment(tomorrow + datetime.timedelta(days=1), datetime.time.min),
    ).exclude(customer__mobile="").select_related("customer", "service_address", "quote__service")
    queued = 0
    for job in jobs:
        key = reminder_key(job)
        if job.messages.filter(kind=Message.Kind.REMINDER, schedule_key=key).exists():
            continue
        if time_set_at(job) >= moment:
            continue
        if queue_once(
            kind=Message.Kind.REMINDER, customer=job.customer, appointment=job, details=reminder_details(job),
            schedule_key=key, unconfirmed=job.is_unconfirmed,
        ):
            queued += 1
    return queued


def reminder_unwanted(message, job, now):
    """Why a queued reminder shouldn't go now, or None."""
    from appointments.models import Appointment

    if not TextSchedule.get().reminder_on:
        return "Reminders are switched off (Account, Texts)."
    if job.status != Appointment.Status.BOOKED:
        return f"The job is {job.get_status_display().lower()}."
    if job.scheduled_start <= now:
        return "The job's time has passed."
    if message.schedule_key and message.schedule_key != reminder_key(job):
        return "The job was moved after this reminder was queued."
    evening = timezone.localtime(job.scheduled_start).date() - datetime.timedelta(days=1)
    if timezone.localtime(now).date() != evening:
        return "The evening before the job has passed."
    return None


# Advance reminders (decision 0169) -----------------------------------------


def advance_key(job):
    return "advance:" + reminder_key(job).removeprefix("start:")


def date_set_at(job):
    """When the job got its current date: booked, or last moved to another
    day. Like time_set_at, but by the Eastern date, so a new time on the
    same day doesn't count."""
    day = timezone.localtime(job.scheduled_start).date()
    since = job.created_at
    for record in job.history.order_by("-history_date", "-history_id").only("scheduled_start", "history_date"):
        if record.scheduled_start is None or timezone.localtime(record.scheduled_start).date() != day:
            break
        since = record.history_date
    return since


def lead_days(job):
    """Days from when the job got its current date to that date, Eastern."""
    return (timezone.localtime(job.scheduled_start).date() - timezone.localtime(date_set_at(job)).date()).days


def too_short(job, schedule):
    """Why the job's lead time is too short for an advance reminder, or None."""
    lead = lead_days(job)
    if lead >= schedule.advance_min_lead_days:
        return None
    return (f"The job got its date {lead} day{'s' if lead != 1 else ''} ahead; the advance reminder is only for "
            f"jobs booked at least {schedule.advance_min_lead_days} days ahead.")


def queue_advance_reminders(now, schedule):
    from appointments.models import Appointment

    local = timezone.localtime(now)
    moment = local_moment(local.date(), schedule.reminder_time)
    if now < moment or outbox.in_quiet_hours(now):
        return 0
    day = local.date() + datetime.timedelta(days=schedule.advance_days_before)
    jobs = Appointment.objects.filter(
        status=Appointment.Status.BOOKED,
        scheduled_start__gte=local_moment(day, datetime.time.min),
        scheduled_start__lt=local_moment(day + datetime.timedelta(days=1), datetime.time.min),
    ).exclude(customer__mobile="").select_related("customer", "service_address", "quote__service")
    queued = 0
    for job in jobs:
        key = advance_key(job)
        if job.messages.filter(kind=Message.Kind.ADVANCE_REMINDER, schedule_key=key).exists():
            continue
        if too_short(job, schedule):
            continue
        if queue_once(
            kind=Message.Kind.ADVANCE_REMINDER, customer=job.customer, appointment=job, details=reminder_details(job),
            schedule_key=key, unconfirmed=job.is_unconfirmed,
        ):
            queued += 1
    return queued


def advance_unwanted(message, job, now):
    """Why a queued advance reminder shouldn't go now, or None."""
    from appointments.models import Appointment

    schedule = TextSchedule.get()
    if not schedule.advance_on:
        return "Advance reminders are switched off (Admin, Texts)."
    if job.status != Appointment.Status.BOOKED:
        return f"The job is {job.get_status_display().lower()}."
    if job.scheduled_start <= now:
        return "The job's time has passed."
    if message.schedule_key and message.schedule_key != advance_key(job):
        return "The job was moved after this advance reminder was queued."
    if timezone.localtime(job.scheduled_start).date() <= timezone.localtime(now).date() + datetime.timedelta(days=1):
        return "The job is tomorrow or sooner: the day-before reminder covers it."
    return too_short(job, schedule)


# Review requests -----------------------------------------------------------


REVIEW_KEY = "review"


def review_due(completed_at, schedule):
    """When the review request goes: the delay after completing, or, when
    that falls in quiet hours, the next review_quiet_hours_time."""
    due = completed_at + datetime.timedelta(minutes=schedule.review_delay_minutes)
    if not outbox.in_quiet_hours(due):
        return due
    local = timezone.localtime(due)
    day = local.date() if local.time() < schedule.review_quiet_hours_time else local.date() + datetime.timedelta(days=1)
    return local_moment(day, schedule.review_quiet_hours_time)


def queue_review_requests(now, schedule):
    from appointments.models import Appointment

    jobs = Appointment.objects.filter(
        status=Appointment.Status.COMPLETED, no_review_request=False, customer__request_google_review=True,
        completed_at__gte=now - CATCH_UP, scheduled_start__gte=now - CATCH_UP,
    ).exclude(customer__mobile="").exclude(messages__kind=Message.Kind.REVIEW_REQUEST).select_related("customer", "vehicle")
    queued = 0
    for job in jobs:
        due = max(review_due(job.completed_at, schedule), now)
        details = {"customer_name": placeholders.customer_name(job.customer.first_name), "review": settings.GOOGLE_REVIEW_URL,
                   "phone": templates.business_phone(),
                   **placeholders.vehicle_details(templates.job_vehicles(job))}
        if queue_once(kind=Message.Kind.REVIEW_REQUEST, customer=job.customer, appointment=job, details=details,
                      schedule_key=REVIEW_KEY, due=due):
            queued += 1
    return queued


def review_unwanted(message, job, now):
    """Why a queued review request shouldn't go now, or None."""
    from appointments.models import Appointment

    schedule = TextSchedule.get()
    if job.customer_id and not job.customer.mobile:
        return {"checked": False, "locked": True, "text": "No review request will be sent: the customer has no mobile number."}
    if not schedule.review_on:
        return "Review requests are switched off (Account, Texts)."
    if job.status != Appointment.Status.COMPLETED:
        return f"The job is {job.get_status_display().lower()}."
    if job.no_review_request:
        return '"Request Google review" is off for this job.'
    if job.customer_id and not job.customer.request_google_review:
        return CUSTOMER_OFF
    if message.customer_id:
        sent = last_review_sent(message.customer_id, now, schedule, exclude=message.pk)
        if sent:
            return within_days(sent, schedule)
    return None


CUSTOMER_OFF = "The customer's \"Request Google review\" is off."


def last_review_sent(customer_id, now, schedule, exclude=None, job=None):
    """The customer's latest review request sent within review_once_in_days,
    or None. Only one sent counts: the worker sends in the order texts were
    queued, so of two going the same day the second sees the first."""
    sent = Message.objects.filter(
        direction=Message.Direction.OUTBOUND, kind=Message.Kind.REVIEW_REQUEST, customer_id=customer_id,
        status__in=[Message.Status.SENT, Message.Status.DELIVERED],
        sent_at__gte=now - datetime.timedelta(days=schedule.review_once_in_days),
    )
    if exclude is not None:
        sent = sent.exclude(pk=exclude)
    if job is not None:
        sent = sent.exclude(appointment=job)
    return sent.order_by("-sent_at").first()


def within_days(sent, schedule):
    return f"Asked for a review on {timezone.localtime(sent.sent_at):%b %-d, %Y}: at most one in {schedule.review_once_in_days} days."


def delay_text(minutes):
    """120 is "2 hours", 60 "1 hour", 90 "90 minutes"."""
    if minutes and minutes % 60 == 0:
        hours = minutes // 60
        return f"{hours} hour{'s' if hours != 1 else ''}"
    return f"{minutes} minute{'s' if minutes != 1 else ''}"


def expected_review_send(job, now, schedule):
    """When this job's review request would go: from the job's end (its
    start plus its time on site) before it is completed, from its
    completion after, never before now. The 90 days are counted back from
    this, as the send-time check counts them from the real send."""
    from appointments.models import Appointment

    if job.status == Appointment.Status.COMPLETED and job.completed_at:
        return max(review_due(job.completed_at, schedule), now)
    return max(review_due(job.ends_at or job.scheduled_start, schedule), now)


def review_box(job, now=None):
    """The job screen's "Request Google review" box (decision 0163):
    {checked, locked, text}, saying what will happen, or once the job has
    a review request, what did: queued for a time, sent at a time, or not
    sent and why. Locked, and unchecked, when nothing the box does would
    change it: the customer's switch is off, review requests are off, the
    job was completed too long ago, or the customer was asked within
    review_once_in_days of when this job's request would go."""
    from appointments.models import Appointment
    from core import formats

    now = now or timezone.now()
    schedule = TextSchedule.get()
    own = Message.objects.filter(
        appointment=job, kind=Message.Kind.REVIEW_REQUEST, direction=Message.Direction.OUTBOUND,
    ).order_by("-created_at", "-pk").first()
    if own is not None:
        if own.status in (Message.Status.SENT, Message.Status.DELIVERED):
            return {"checked": True, "locked": True,
                    "text": f"A Google review request text was sent to the customer {formats.short_when(own.sent_at)}."}
        if own.status == Message.Status.QUEUED:
            due = own.send_after or own.due_at
            when = f" for {formats.short_when(due)}" if due and due > now else ""
            return {"checked": True, "locked": False,
                    "text": f"A Google review request text is queued{when}. Uncheck to stop it."}
        what = "failed" if own.status == Message.Status.FAILED else "wasn't sent"
        return {"checked": False, "locked": True,
                "text": f"The review request {what}" + (f": {own.reason}" if own.reason else ".")}
    if job.customer_id and not job.customer.request_google_review:
        return {"checked": False, "locked": True,
                "text": "No review request will be sent: the customer's \"Request Google review\" is off on their page."}
    if not schedule.review_on:
        return {"checked": False, "locked": True,
                "text": "No review request will be sent: review requests are switched off on Admin, Texts."}
    completed = job.status == Appointment.Status.COMPLETED
    if completed and (not job.completed_at or job.completed_at < now - CATCH_UP or job.scheduled_start < now - CATCH_UP):
        return {"checked": False, "locked": True,
                "text": "No review request was sent: the job was marked completed more than 2 days after its start."
                if job.completed_at and job.completed_at >= now - CATCH_UP
                else "No review request was sent: only a job completed in the last 2 days gets one."}
    expected = expected_review_send(job, now, schedule)
    sent = last_review_sent(job.customer_id, expected, schedule, job=job) if job.customer_id else None
    if sent:
        return {"checked": False, "locked": True, "text": f"No review request will be sent: {within_days(sent, schedule)}"}
    if job.no_review_request:
        return {"checked": False, "locked": False, "text": "No review request will be sent: it is unchecked for this job."}
    if completed:
        return {"checked": True, "locked": False,
                "text": f"A Google review request text will be sent to the customer {formats.short_when(expected)}."}
    return {"checked": True, "locked": False,
            "text": f"A Google review request text will be sent to the customer {delay_text(schedule.review_delay_minutes)} after the job is marked completed."}


def stop_review_request(job):
    """Unchecking "Request Google review" on a job stops one already queued."""
    return Message.objects.filter(
        appointment=job, kind=Message.Kind.REVIEW_REQUEST, direction=Message.Direction.OUTBOUND, status=Message.Status.QUEUED,
    ).update(status=Message.Status.BLOCKED, reason='"Request Google review" was turned off for this job.', claimed_until=None)


def stop_customer_review_requests(customer):
    """Turning off the customer's "Request Google review" stops every
    review request queued for them (decision 0163)."""
    return Message.objects.filter(
        customer=customer, kind=Message.Kind.REVIEW_REQUEST, direction=Message.Direction.OUTBOUND, status=Message.Status.QUEUED,
    ).update(status=Message.Status.BLOCKED, reason=CUSTOMER_OFF.replace("is off", "was turned off"), claimed_until=None)
