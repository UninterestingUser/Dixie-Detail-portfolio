"""Booked jobs a scheduling settings change leaves outside the rules.

A change applies to bookings made after it, and booked jobs never move. So
after each change the booked jobs from today on are checked against the
rules before and after it, and a job that now breaks a rule it did not
break before is listed for the owner to keep or reschedule, the way a
pricebook publish lists affected jobs. The lead time and the scheduling
window are not checked: a booked job has already passed them.
"""

import dataclasses
import datetime

from django.db import transaction
from django.utils import timezone

from appointments.models import Appointment

from .availability import RULE_NAMES, day_reasons, hours_on, job_from, load_rules, slot_reasons
from .models import AffectedJob, DateException, SettingsChange, closed_days


def booked_range():
    """(first, last) dates of the booked jobs from today on, or None."""
    upcoming = Appointment.objects.filter(status=Appointment.Status.BOOKED, scheduled_start__gte=timezone.now())
    last = upcoming.order_by("-scheduled_start").values_list("scheduled_start", flat=True).first()
    if last is None:
        return None
    return timezone.localdate(), timezone.localtime(last).date()


def snapshot():
    """The rules for every booked job from today on, to compare after a change."""
    found = booked_range()
    return load_rules(*found) if found else None


def broken(rules, appointment, minutes=None):
    """The rules a booked job breaks under rules, as text. minutes is a
    different time on site to check it with, as a pricebook publish does
    for a job whose time changes (decision 0161)."""
    day = timezone.localtime(appointment.scheduled_start).date()
    hours, reasons = day_reasons(rules, day, timezone.now(), window=False)
    others = rules.jobs_on(day, exclude=appointment.pk)
    job = job_from(appointment)
    if minutes is not None:
        job = dataclasses.replace(job, minutes=minutes)
    reasons += slot_reasons(rules, job, appointment.scheduled_start.astimezone(datetime.timezone.utc),
                            day, hours, others, check_start_time=hours is not None)
    return [str(reason) for reason in reasons]


@transaction.atomic
def record(before, summary, user):
    """Compare the booked jobs under the rules before a change (a snapshot()
    taken before saving it) with the rules now. Returns the SettingsChange
    listing the jobs that now break a rule, or None when there are none."""
    if before is None:
        return None
    after = load_rules(*booked_range()) if booked_range() else None
    if after is None:
        return None
    rows = []
    upcoming = Appointment.objects.filter(status=Appointment.Status.BOOKED, scheduled_start__gte=timezone.now())
    for appointment in upcoming.select_related("service_address", "quote__service").prefetch_related("lines__service"):
        old, new = set(broken(before, appointment)), broken(after, appointment)
        day = timezone.localtime(appointment.scheduled_start).date()
        if on_closed_day(before, day) and on_closed_day(after, day):
            # Still closed, by an entry reworded or replaced: nothing new for this job.
            old.add(str(hours_on(after, day)[1]))
        added = [reason for reason in new if reason not in old]
        if added:
            rows.append((appointment, added))
    if not rows:
        return None
    change = SettingsChange.objects.create(summary=summary, made_by=user)
    AffectedJob.objects.bulk_create(AffectedJob(change=change, appointment=appointment, rules_broken=reasons) for appointment, reasons in rows)
    return change


def waiting():
    """Affected jobs still waiting for the owner's choice, on booked jobs."""
    return AffectedJob.objects.filter(choice="", appointment__status=Appointment.Status.BOOKED)


def on_closed_day(rules, day):
    exception = rules.exceptions.get(day)
    return exception is not None and exception.kind == DateException.Kind.CLOSED


# How a broken rule starts when the Closed days list closes the date
# (availability.hours_on); a closed weekday's starts with the weekday.
CLOSED_DAY_RULE = f"{RULE_NAMES['day']}: Closed"


def waiting_on_closed_days():
    """[AffectedJob] still waiting, one for each booked job, whose date is
    closed on the Closed days list now: the Closed day alerts. The latest
    listing speaks for the job, so a job kept is settled even when an older
    listing of it still waits."""
    listed = AffectedJob.objects.filter(appointment__status=Appointment.Status.BOOKED, appointment__in=waiting().values("appointment"))
    latest = {}
    for affected in listed.select_related("appointment__customer", "change").order_by("pk"):
        if any(rule.startswith(CLOSED_DAY_RULE) for rule in affected.rules_broken):
            latest[affected.appointment_id] = affected
    found = [affected for affected in latest.values() if not affected.choice]
    if not found:
        return []
    days = {affected.pk: timezone.localtime(affected.appointment.scheduled_start).date() for affected in found}
    closed = closed_days(min(days.values()), max(days.values()))
    return [affected for affected in found if days[affected.pk] in closed]


def decide(affected, choice, user):
    affected.choice = choice
    affected.decided_at = timezone.now()
    affected.decided_by = user
    affected.save()


def job_moved(appointment, user, canceled=False):
    """Record the owner's choice on every listing still waiting for this job
    when it is moved or canceled."""
    choice = AffectedJob.Choice.CANCELED if canceled else AffectedJob.Choice.RESCHEDULED
    for affected in AffectedJob.objects.filter(appointment=appointment, choice=""):
        decide(affected, choice, user)
