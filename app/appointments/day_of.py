"""The day of a job (decisions 0023, 0062 and 0141): the morning drive
refresh, the leave time, On my way, and Arrived and Departed.

- Morning refresh: from SchedulingSettings.drive_refresh_time (6 AM), once a
  day, each of today's booked jobs not started yet gets its drive measured
  again with today's traffic, from the assigned person's start point (their
  own, or the home base) or, for a later job that day, the previous job's
  address. Google's daily cap holds: when Google can't be asked, a drive
  measured by Google is kept rather than replaced by an estimate. A drive
  that moves by more than drive_change_note_minutes notes itself on the job.
  Saving the job moves its Drive to job block on the Jobs calendar.
- Leave time: the arrival time less the drive and the time-to-leave buffer.
- On my way: a text to the customer, sent at once (quiet hours don't apply:
  someone tapped it), with the mode and consent checks. Once per job;
  again only when asked twice.
- Arrived and Departed: the time and how it was recorded; from the job
  screen with location allowed, the distance from the job's address, never
  the coordinates. Departed completes the job, which starts the review
  request's timing. Neither texts the customer.
"""

import datetime
import re

from django.db import transaction
from django.utils import timezone

from geo.drive import drive_time, estimate, straight_line_miles
from geo.models import LocationSettings
from scheduling.models import SchedulingSettings

from .models import Appointment, DayOfState, Recorded, VisitTimeEdit

METERS_PER_MILE = 1609.344


# What each tap is called where it shows (decision 0178): the field, the address, the
# stored choice and the history entry keep the old word, departed.
WORDS = {"arrived": "Arrived", "departed": "Completed"}


def change_words(text):
    """A history entry, "Departed recorded …" or "Departed edited", as it shows."""
    return re.sub(r"^Departed (?=recorded |edited)", "Completed ", text or "")


def push_words(text):
    """A push's title or kind, "Departed?", as it shows: those logged before
    the word changed, and the stored choice."""
    return re.sub(r"^Departed\?", "Completed?", text or "")


class DayOfError(ValueError):
    """Something a tap can't do, said plainly."""


# Who drives, and from where ----------------------------------------------


def crew_lead(job):
    """The first person assigned to the job, or None."""
    assignment = job.assignments.select_related("staff_member").order_by("pk").first()
    return assignment.staff_member if assignment else None


def start_point(staff):
    """((latitude, longitude), label) where the person's day starts: their
    own start point, or the home base. The point is None when neither is set."""
    if staff is not None and staff.start_latitude is not None and staff.start_longitude is not None:
        return (staff.start_latitude, staff.start_longitude), "start point"
    return LocationSettings.get().home, "home base"


def local_day_bounds(day):
    start = timezone.make_aware(datetime.datetime.combine(day, datetime.time.min))
    return start, start + datetime.timedelta(days=1)


def jobs_on(day, tests=False):
    """The day's booked jobs, test jobs only with tests (the job alerts,
    notifications.notify, notify about them like real ones)."""
    start, end = local_day_bounds(day)
    jobs = Appointment.objects.filter(status=Appointment.Status.BOOKED, scheduled_start__gte=start, scheduled_start__lt=end)
    if not tests:
        jobs = jobs.filter(is_test=False)
    return list(jobs.select_related("customer", "service_address").prefetch_related("assignments").order_by("scheduled_start"))


def origin_for(job, earlier):
    """(point, label) the job's drive starts from: the previous job that day
    with the same person (any earlier job when nobody is assigned), or the
    person's start point."""
    staff = crew_lead(job)
    for previous in reversed(earlier):
        same_person = staff is None or any(a.staff_member_id == staff.pk for a in previous.assignments.all())
        if same_person and previous.service_address and previous.service_address.point:
            return previous.service_address.point, "previous job"
    return start_point(staff)


def leave_at(job, buffer_minutes=None):
    """When to leave for the job, or None when its drive isn't known."""
    if job.drive_minutes is None:
        return None
    buffer_minutes = SchedulingSettings.get().leave_buffer_minutes if buffer_minutes is None else buffer_minutes
    return job.scheduled_start - datetime.timedelta(minutes=job.drive_minutes + buffer_minutes)


# The morning refresh -------------------------------------------------------


def refresh_drive(job, origin, label, now, note_over):
    """Measure one job's drive again. Returns True when it changed."""
    destination = job.service_address.point if job.service_address else None
    if origin is None or destination is None:
        return False
    departure = job.scheduled_start - datetime.timedelta(minutes=estimate(origin, destination).minutes)
    drive = drive_time(origin, destination, max(departure, now), fresh=True)
    before, before_estimated = job.drive_minutes, job.drive_estimated
    job.drive_checked_at = now
    if drive.estimated and before is not None and not before_estimated:
        # Google can't be asked (the cap, or no answer): keep Google's drive.
        job.save(update_fields=["drive_checked_at"])
        return False
    job.drive_minutes, job.drive_estimated, job.drive_from = drive.minutes, drive.estimated, label
    fields = ["drive_minutes", "drive_estimated", "drive_from", "drive_checked_at"]
    if before is not None and abs(drive.minutes - before) > note_over:
        local = timezone.localtime(now)
        job.drive_note = (f"Drive {drive.minutes} min from the {label} on {local:%b} {local.day} at {local:%-I:%M %p}, "
                          f"was {before} min" + (" (estimated)" if drive.estimated else "") + ".")
        fields.append("drive_note")
    job._change_reason = "Morning drive refresh"
    job.save(update_fields=fields)
    return drive.minutes != before


def refresh_drives(now):
    """The morning refresh, once a day from the refresh time. Returns how
    many jobs were measured, or None when it isn't due."""
    settings = SchedulingSettings.get()
    local = timezone.localtime(now)
    if local.time() < settings.drive_refresh_time:
        return None
    with transaction.atomic():
        state = DayOfState.get()
        state = DayOfState.objects.select_for_update().get(pk=state.pk)
        if state.drives_refreshed_on == local.date():
            return None
        state.drives_refreshed_on = local.date()
        state.save(update_fields=["drives_refreshed_on"])
    jobs = jobs_on(local.date())
    measured = 0
    for index, job in enumerate(jobs):
        if job.scheduled_start <= now:
            continue
        origin, label = origin_for(job, jobs[:index])
        refresh_drive(job, origin, label, now, settings.drive_change_note_minutes)
        measured += 1
    return measured


# On my way -----------------------------------------------------------------


def eta(now, drive_minutes):
    """Now plus the drive, rounded up to the next 5 minutes, the {eta}
    formatter's rounding (messaging.placeholders)."""
    from messaging import placeholders

    return placeholders.round_up(timezone.localtime(now) + datetime.timedelta(minutes=drive_minutes or 0))


def first_name_of(user):
    """{staff_name}: the first word of the person's name, through its
    formatter (recased only when all lowercase or all capitals)."""
    from messaging import placeholders

    staff = getattr(user, "staff_member", None) if user is not None else None
    name = (staff.name if staff else "") or (user.first_name if user is not None else "")
    return placeholders.staff_name(name)


def on_my_way_sent(job):
    from messaging.models import Message

    return Message.objects.filter(appointment=job, kind=Message.Kind.ON_MY_WAY, direction=Message.Direction.OUTBOUND).order_by("-created_at").first()


def on_my_way(job, user, now=None, again=False):
    """Queue the On my way text. Returns (the Message, or None when the
    customer has no number, and the arrival time given), or None when it was
    already sent and again isn't given: the caller asks first."""
    from messaging import outbox, placeholders, templates
    from messaging.models import Message, TextSchedule

    now = now or timezone.now()
    if job.status != Appointment.Status.BOOKED:
        raise DayOfError(f"The job is {job.get_status_display().lower()}.")
    earlier = on_my_way_sent(job)
    if earlier and not again:
        return None
    arrival = eta(now, job.drive_minutes)
    name = first_name_of(user) if TextSchedule.get().on_my_way_names_staff else ""
    details = {
        **placeholders.vehicle_details(templates.job_vehicles(job)),
        "staff_name": name, "eta": placeholders.eta(arrival), "phone": templates.business_phone(),
        "customer_name": placeholders.customer_name(job.customer.first_name),
        # Not in the text: makes a second one, asked for, no duplicate.
        "sent_before": Message.objects.filter(appointment=job, kind=Message.Kind.ON_MY_WAY).count(),
    }
    message = outbox.queue(Message.Kind.ON_MY_WAY, customer=job.customer, appointment=job, details=details,
                           template_key="on_my_way" if name else "on_my_way_no_name", trigger=Message.Trigger.STAFF)
    return message, arrival


# Arrived and Departed -------------------------------------------------------


def distance_meters(job, latitude, longitude):
    """How far a reading is from the job's address, in whole meters, or None.
    The reading itself is not kept."""
    point = job.service_address.point if job.service_address else None
    if point is None or latitude is None or longitude is None:
        return None
    return round(straight_line_miles(point, (latitude, longitude)) * METERS_PER_MILE)


def record(job, which, how, now=None, latitude=None, longitude=None):
    """Record Arrived or Departed. Returns False when it was already
    recorded (a second tap changes nothing; an edit does). Departed
    completes a booked job, at the departure time, even one still holding
    the time of an earlier visit: it is the only way to finish a job."""
    from . import booking

    if which not in ("arrived", "departed"):
        raise DayOfError("Arrived or Completed only.")
    if job.status == Appointment.Status.CANCELED:
        raise DayOfError("The job is canceled.")
    finishes = which == "departed" and job.status == Appointment.Status.BOOKED
    if getattr(job, f"{which}_at") is not None and not finishes:
        return False
    now = now or timezone.now()
    setattr(job, f"{which}_at", now)
    setattr(job, f"{which}_how", how)
    setattr(job, f"{which}_distance_meters", distance_meters(job, latitude, longitude))
    job._change_reason = f"{which.capitalize()} recorded {Recorded(how).label.lower()}"
    job.save(update_fields=[f"{which}_at", f"{which}_how", f"{which}_distance_meters"])
    if finishes:
        job.completed_at = now
        booking.set_status(job, Appointment.Status.COMPLETED)
    return True


def reopen(job, user):
    """Mark a completed job booked again, to undo Completed (decision 0179).
    Its Completed time is cleared, logged like any change to the times, so
    Completed can finish it again."""
    from . import booking

    with transaction.atomic():
        booking.set_status(job, Appointment.Status.BOOKED)
        if job.departed_at is not None:
            edit_time(job, "departed", None, user)


def edit_time(job, which, moment, user, now=None):
    """Change Arrived or Departed by hand (or clear it), logged."""
    before, before_how = getattr(job, f"{which}_at"), getattr(job, f"{which}_how")
    if before == moment:
        return None
    if moment is not None and which == "departed" and job.arrived_at and moment < job.arrived_at:
        raise DayOfError("Completed can't be before Arrived.")
    if moment is not None and which == "arrived" and job.departed_at and moment > job.departed_at:
        raise DayOfError("Arrived can't be after Completed.")
    with transaction.atomic():
        edit = VisitTimeEdit.objects.create(appointment=job, which=which, before=before, before_how=before_how, after=moment,
                                            edited_by=user, edited_at=now or timezone.now())
        setattr(job, f"{which}_at", moment)
        setattr(job, f"{which}_how", Recorded.EDITED if moment else "")
        if moment is None:
            setattr(job, f"{which}_distance_meters", None)
        job._change_reason = f"{which.capitalize()} edited"
        job.save(update_fields=[f"{which}_at", f"{which}_how", f"{which}_distance_meters"])
    return edit
