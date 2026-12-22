"""The availability check: one function for every case (decisions 0056
and 0158, scheduling-and-calendars.md). Check availability, the website and
a manager's booking outside the rules all use it.

A start time is open when all six conditions hold:

1. Open day: an open weekday, not closed by a date exception or an all-day
   Time Off event, after the lead time and within the scheduling window:
   the website's for a customer booking online, the control app's for
   anyone booking there (decision 0172). A check that doesn't say whose
   uses the website's, the shorter.
2. Start times: the first job of a day starts every half hour from the Open
   time to the Latest start. A second job starts after the first, on the
   rounding step; the Latest start doesn't apply to it.
3. Time Off: the time on site doesn't overlap a timed Time Off event, plus
   the buffer.
4. Two jobs a day: a day holds at most two jobs, of any services.
5. Job buffer window: a second job starts no earlier than the first job's
   scheduled end (after breakdown) plus the buffer, the longer of the drive
   between the two addresses and the minimum buffer, rounded up by the
   rounding setting.
6. Closing time: when the day holds two jobs, the second ends by the Close
   time. A single job may run past closing.

Every rule is in Eastern time: a lead time in days counts from today's
date in Eastern time, so it turns over at midnight Eastern, and start times are
Eastern clock times, so they stay put across the change to and from daylight
saving time. Lengths of time are added in UTC, so a job across the change
lasts exactly its minutes.

The check reads everything it needs for a range of dates in a handful of
queries (load_rules), so 90 days are answered at once.
"""

import datetime
import math
from dataclasses import dataclass, field

from django.db.models import Prefetch, Q
from django.utils import timezone

from appointments.models import Appointment, AppointmentLine
from geo import drive
from pricebook.models import PricedLine

from .models import (
    MOST_JOBS_A_DAY, WEBSITE, WEEKDAYS, WINDOW_NAMES, DateException, OpenWeekday, SchedulingSettings, TimeOffEvent, half_hours,
)

UTC = datetime.timezone.utc

RULE_NAMES = {
    "day": "Open day",
    "start_time": "Start times",
    "time_off": "Time Off",
    "capacity": "Two jobs a day",
    "gap": "Job buffer window",
    "closing": "Closing time",
}


def clock(moment):
    """8:00 AM as "8:00 AM", in Eastern time."""
    if isinstance(moment, datetime.datetime):
        moment = timezone.localtime(moment).time()
    return moment.strftime("%-I:%M %p")


def plural(number, word):
    return f"{number} {word}{'' if number == 1 else 's'}"


@dataclass(frozen=True)
class Reason:
    """Why a start time is closed, under one of the six rules."""

    rule: str
    text: str

    def __str__(self):
        return f"{RULE_NAMES[self.rule]}: {self.text}"


@dataclass(frozen=True)
class Job:
    """A job to place: its time on site, its main service and where it is.
    service_id is None for a job with no service from the pricebook; point
    is None when the address has no location, and the buffer is then the
    minimum buffer alone."""

    minutes: int
    service_id: int = None
    service_name: str = "A custom job"
    point: tuple = None


@dataclass(frozen=True)
class Booked:
    """A job already on the schedule, as the check sees it."""

    pk: int
    start: datetime.datetime  # UTC
    minutes: int
    service_id: int
    service_name: str
    point: tuple

    @property
    def end(self):
        return self.start + datetime.timedelta(minutes=self.minutes)


@dataclass
class Slot:
    """One start time on one day, open when it has no reasons. placed_after
    is the start of the job it is placed after, for a later job."""

    start: datetime.datetime
    reasons: list
    placed_after: datetime.datetime = None

    @property
    def is_open(self):
        return not self.reasons

    @property
    def local_time(self):
        return timezone.localtime(self.start).time()


@dataclass
class Day:
    date: datetime.date
    # Why the whole day is closed, when it is.
    reasons: list
    slots: list
    jobs: list = field(default_factory=list)
    closes_at: datetime.time = None

    @property
    def open_slots(self):
        return [slot for slot in self.slots if slot.is_open]

    @property
    def closed_slots(self):
        return [slot for slot in self.slots if not slot.is_open]


@dataclass
class Rules:
    """The settings and calendar facts for a range of dates."""

    settings: SchedulingSettings
    weekdays: dict
    exceptions: dict
    all_day_off: list  # (first date, last date, summary)
    timed_off: list  # (start, end, summary), UTC
    booked: dict  # date -> [Booked]
    drives: dict = field(default_factory=dict)
    # False for the public open-times list: drives not in the cache are
    # estimated, never asked of Google (geo.drive.drive_time).
    ask_google: bool = True

    def jobs_on(self, day, exclude=None):
        return [job for job in self.booked.get(day, []) if job.pk != exclude]

    def drive_minutes(self, origin, destination, departure):
        """The drive in minutes, or None without both points. Remembered for
        the pair and the Eastern hour, as geo.drive caches it."""
        if origin is None or destination is None:
            return None
        key = (origin, destination, timezone.localtime(departure).hour)
        if key not in self.drives:
            self.drives[key] = drive.drive_time(origin, destination, departure, ask_google=self.ask_google)
        return self.drives[key].minutes


def local_midnight(day):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time())).astimezone(UTC)


def at(day, time):
    """The moment a clock time happens on a day in Eastern time, in UTC, or
    None when the clocks skip it (2:30 AM on the day daylight saving time
    starts). A time that happens twice, on the day it ends, is the first."""
    naive = datetime.datetime.combine(day, time)
    moment = timezone.make_aware(naive).astimezone(UTC)
    if timezone.localtime(moment).replace(tzinfo=None) != naive:
        return None
    return moment


def round_up(moment, step):
    """Round up to the next step of minutes. Steps divide the hour, and
    Eastern time is a whole number of hours from UTC, so this is the same
    quarter hour on the Eastern clock."""
    seconds = step * 60
    stamp = moment.timestamp()
    return datetime.datetime.fromtimestamp(math.ceil(stamp / seconds) * seconds, UTC)


def main_service(appointment):
    """(service id, name) of a booked job's main service, or (None, "A custom job")."""
    if appointment.quote_id and appointment.quote.service_id:
        return appointment.quote.service_id, appointment.quote.service.name
    for line in appointment.lines.all():
        if line.kind == PricedLine.Kind.SERVICE and line.service_id:
            return line.service_id, line.service.name
    return None, "A custom job"


def booked_from(appointment):
    service_id, name = main_service(appointment)
    address = appointment.service_address
    return Booked(
        appointment.pk,
        appointment.scheduled_start.astimezone(UTC),
        appointment.time_on_site_minutes or 0,
        service_id,
        name,
        address.point if address else None,
    )


def job_from(appointment):
    """A booked job as a job to place, to check it against the rules."""
    booked = booked_from(appointment)
    return Job(booked.minutes, booked.service_id, booked.service_name, booked.point)


def load_rules(first, last):
    """Everything the check needs from first to last, inclusive."""
    settings = SchedulingSettings.get()
    start, end = local_midnight(first), local_midnight(last + datetime.timedelta(days=1))
    weekdays = {row.weekday: row for row in OpenWeekday.objects.all()}
    exceptions = {row.date: row for row in DateException.objects.filter(date__gte=first, date__lte=last)}
    events = TimeOffEvent.objects.filter(
        Q(all_day=True, first_date__lte=last, last_date__gte=first)
        | Q(all_day=False, starts_at__lt=end + datetime.timedelta(days=1), ends_at__gt=start - datetime.timedelta(days=1))
    )
    all_day_off, timed_off = [], []
    for event in events:
        if event.all_day:
            all_day_off.append((event.first_date, event.last_date, event.summary or "Time off"))
        else:
            timed_off.append((event.starts_at.astimezone(UTC), event.ends_at.astimezone(UTC), event.summary or "Time off"))
    appointments = (
        Appointment.objects.filter(scheduled_start__gte=start, scheduled_start__lt=end)
        .exclude(status=Appointment.Status.CANCELED)
        .select_related("service_address", "quote__service")
        .prefetch_related(Prefetch(
            "lines", queryset=AppointmentLine.objects.filter(kind=PricedLine.Kind.SERVICE).select_related("service")
        ))
        .order_by("scheduled_start")
    )
    booked = {}
    for appointment in appointments:
        booked.setdefault(timezone.localtime(appointment.scheduled_start).date(), []).append(booked_from(appointment))
    return Rules(settings, weekdays, exceptions, all_day_off, timed_off, booked)


@dataclass(frozen=True)
class Hours:
    opens: datetime.time
    closes: datetime.time
    latest_start: datetime.time
    # "on Tuesdays" or "on this date", for the reasons.
    where: str

    @property
    def starts(self):
        """The first job's start times: every half hour from Open to Latest start."""
        return half_hours(self.opens, self.latest_start or self.opens)


def hours_on(rules, day):
    """(Hours, None) for an open day, or (None, Reason) when the weekday or
    a date exception closes it."""
    exception = rules.exceptions.get(day)
    weekday = rules.weekdays.get(day.weekday())
    if exception and exception.kind == DateException.Kind.CLOSED:
        return None, Reason("day", f"Closed{': ' + exception.reason if exception.reason else ' on this date'}")
    if exception:
        return Hours(exception.opens_at, exception.closes_at, exception.latest_start, "on this date"), None
    if weekday is None or not weekday.is_open:
        return None, Reason("day", f"{WEEKDAYS[day.weekday()]} is a closed day")
    return Hours(weekday.opens_at, weekday.closes_at, weekday.latest_start, f"on {WEEKDAYS[day.weekday()]}s"), None


def too_soon(rules, earliest):
    """The lead time's reason, naming the first date (days) or moment (hours)."""
    settings = rules.settings
    if settings.lead_time_unit == settings.LeadUnit.HOURS:
        first = timezone.localtime(earliest)
        return Reason("day", f"Too soon: bookings need {settings.lead_time_text}' notice, "
                             f"so the first start is {first:%a %b %-d}, {clock(first)}")
    first = timezone.localdate(earliest)
    return Reason("day", f"Too soon: bookings need {settings.lead_time_text}' notice, so the first date is {first:%a %b %-d}")


def window_reason(rules, day, now, channel=WEBSITE):
    """The lead time and the website's or the control app's scheduling
    window, for a whole day."""
    settings = rules.settings
    earliest = settings.earliest_start(now)
    latest = settings.last_bookable_date(timezone.localdate(now), channel)
    if day < timezone.localdate(earliest):
        return too_soon(rules, earliest)
    if day > latest:
        return Reason("day", f"Past the {WINDOW_NAMES[channel]}: bookings go up to {settings.window_text(channel)} ahead, "
                             f"to {latest:%a %b %-d}")
    return None


def day_reasons(rules, day, now, window=True, channel=WEBSITE):
    """Why the whole day is closed: the weekday, a date exception, an all-day
    Time Off event, and, with window, the lead time and the channel's
    scheduling window. now is the moment of booking."""
    hours, closed = hours_on(rules, day)
    reasons = [closed] if closed else []
    for first, last, summary in rules.all_day_off:
        if first <= day <= last:
            reasons.append(Reason("day", f"Time Off all day: {summary}"))
    if window:
        reason = window_reason(rules, day, now, channel)
        if reason:
            reasons.append(reason)
    return hours, reasons


def earliest_after(rules, earlier_end, earlier_point, later_point):
    """When a second job can start after the first ends: the buffer, the
    longer of the drive between them and the minimum buffer, rounded up.
    Returns (start, text)."""
    minutes = rules.drive_minutes(earlier_point, later_point, earlier_end)
    gap = max(minutes or 0, rules.settings.minimum_gap_minutes)
    start = round_up(earlier_end + datetime.timedelta(minutes=gap), rules.settings.round_start_up_to_minutes)
    if minutes is None:
        how = f"the {rules.settings.minimum_gap_minutes}-minute minimum buffer; no drive time without both locations"
    elif minutes < rules.settings.minimum_gap_minutes:
        how = f"a {minutes}-minute drive, so the {rules.settings.minimum_gap_minutes}-minute minimum buffer"
    else:
        how = f"a {minutes}-minute drive"
    return start, how


def capacity_reasons(others):
    """A day holds at most two jobs, of any services."""
    if len(others) >= MOST_JOBS_A_DAY:
        return [Reason("capacity", f"The day already has {plural(len(others), 'job')}; a day holds at most {MOST_JOBS_A_DAY}")]
    return []


def placed_starts(rules, job, others):
    """For each job already on the day, the earliest a second job can start
    after it: (start, the earlier job)."""
    return [(earliest_after(rules, other.end, other.point, job.point)[0], other) for other in others]


def slot_reasons(rules, job, start, day, hours, others, check_start_time=True, earliest=None):
    """Conditions 2 to 6 for one start time on an open day. earliest is the
    first moment the lead time allows, when it counts hours."""
    reasons = []
    end = start + datetime.timedelta(minutes=job.minutes)
    step = rules.settings.round_start_up_to_minutes

    if earliest is not None and start < earliest:
        reasons.append(too_soon(rules, earliest))

    if check_start_time and hours is not None:
        local = timezone.localtime(start).time()
        before = [other for other in others if other.start <= start]
        if not before:
            # The first job of the day: every half hour from Open to Latest start.
            if local not in hours.starts:
                starts = hours.starts or [hours.opens]
                first, last = starts[0], starts[-1]
                when = f"at {clock(first)}" if first == last else f"every half hour from {clock(first)} to {clock(last)}"
                reasons.append(Reason("start_time", f"{clock(local)} is not a start time {hours.where}: the first job starts {when}"))
        elif start != round_up(start, step):
            # A second job: on the rounding step after the first; the buffer is condition 5.
            reasons.append(Reason("start_time", f"{clock(local)} is not on the {step}-minute step a second job starts on"))

    buffer = datetime.timedelta(minutes=rules.settings.time_off_buffer_minutes)
    for off_start, off_end, summary in rules.timed_off:
        if start < off_end + buffer and off_start - buffer < end:
            reasons.append(Reason("time_off", f"Overlaps {summary}, {clock(off_start)} to {clock(off_end)}"))

    reasons += capacity_reasons(others)

    for other in others:
        if other.start <= start:
            earliest, how = earliest_after(rules, other.end, other.point, job.point)
            if start < earliest:
                reasons.append(Reason("gap", f"Too close to the {clock(other.start)} job, which ends at {clock(other.end)}: "
                                             f"the earliest start after it is {clock(earliest)} ({how})"))
        else:
            earliest, how = earliest_after(rules, end, job.point, other.point)
            if other.start < earliest:
                reasons.append(Reason("gap", f"Ends at {clock(end)}, too close to the {clock(other.start)} job, "
                                             f"which would have to start at {clock(earliest)} or later ({how})"))

    if others and hours is not None:
        closing = at(day, hours.closes) or local_midnight(day + datetime.timedelta(days=1))
        last_end = max([end] + [other.end for other in others])
        if last_end > closing:
            reasons.append(Reason("closing", f"With {plural(len(others) + 1, 'job')} the day would run to {clock(last_end)}, "
                                             f"past closing at {clock(hours.closes)}; only a job alone may run past closing"))
    return reasons


def check(job, start, *, rules=None, now=None, exclude=None, window=True, channel=WEBSITE):
    """Every rule a job starting at start (aware) would break, as Reasons;
    an empty list means the time is open. exclude is an appointment's pk to
    leave out, for checking a booked job against the rules. window=False
    skips the lead time and the scheduling window, which a booked job has
    passed. channel is who is booking, WEBSITE or CONTROL_APP, for the
    scheduling window."""
    start = start.astimezone(UTC)
    day = timezone.localtime(start).date()
    rules = rules or load_rules(day, day)
    now = now or timezone.now()
    hours, reasons = day_reasons(rules, day, now, window, channel)
    earliest = hours_lead(rules, now) if window and not reasons else None
    return reasons + slot_reasons(rules, job, start, day, hours, rules.jobs_on(day, exclude),
                                  check_start_time=hours is not None, earliest=earliest)


def hours_lead(rules, now):
    """The first moment a booking can start, when the lead time counts
    hours: it can fall in the middle of a day. None for days."""
    if rules.settings.lead_time_unit == rules.settings.LeadUnit.HOURS:
        return rules.settings.earliest_start(now).astimezone(UTC)
    return None


def open_times(job, first, last, *, rules=None, now=None, channel=WEBSITE, exclude=None):
    """For each date from first to last, the start times with the reasons
    each closed one is closed (Day). A day with a job on it also offers the
    placed start after it, the earliest a second job can start; the day has
    no open time when no second job fits. channel is who is looking,
    WEBSITE or CONTROL_APP, for the scheduling window. exclude is the pk of
    a job being moved, left out of its own day as check does."""
    rules = rules or load_rules(first, last)
    now = now or timezone.now()
    earliest = hours_lead(rules, now)
    days = []
    for offset in range((last - first).days + 1):
        day = first + datetime.timedelta(days=offset)
        hours, reasons = day_reasons(rules, day, now, channel=channel)
        others = rules.jobs_on(day, exclude)
        slots = []
        if hours is not None:
            listed = []
            for time in hours.starts:
                moment = at(day, time)
                if moment is None:
                    slots.append(Slot(local_midnight(day), [Reason("start_time", f"{clock(time)} does not happen on {day:%b %-d}: the clocks go forward")]))
                else:
                    listed.append(moment)
            placed = {}
            closing = at(day, hours.closes)
            for moment, other in placed_starts(rules, job, others):
                if moment not in listed and (closing is None or moment < closing):
                    placed.setdefault(moment, other)
            for moment in sorted(set(listed) | set(placed)):
                slot_rules = reasons or slot_reasons(rules, job, moment, day, hours, others, earliest=earliest)
                after = placed.get(moment)
                slots.append(Slot(moment, list(slot_rules), after.start if after else None))
        slots.sort(key=lambda slot: slot.start)
        days.append(Day(day, reasons, slots, others, hours.closes if hours else None))
    return days
