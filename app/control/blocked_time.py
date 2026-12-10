"""Blocked time on the Schedule screen (decision 0167): the events in the
stored Time Off copy, which the availability check reads, and the dates
closed in the control app. It only shows them: nothing here asks Google,
changes an event or decides what can be booked.

An all-day event or a closed date is a gray bar on every day it covers; a
timed event is a gray block at its times. Only managers see an event's
title; anyone else sees "Time off".
"""

import datetime
import re
from dataclasses import dataclass

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from core.formats import clock
from scheduling.availability import local_midnight
from scheduling.models import DateException, TimeOffEvent

DAY = datetime.timedelta(days=1)
DAY_MINUTES = 24 * 60
# The shortest block drawn, as for a job.
SHORTEST = 15

SOURCES = {
    TimeOffEvent.Calendar.TIME_OFF: "Dixie Detail Time Off calendar",
    TimeOffEvent.Calendar.JOBS: "Dixie Detail Jobs calendar, added by hand",
}


def title_of(event, is_manager):
    return (event.summary if is_manager else "") or "Time off"


# The availability check's two reasons that name an event.
ALL_DAY_REASON = re.compile(r"Time Off all day: .*", re.DOTALL)
TIMED_REASON = re.compile(r"Overlaps .*, (\d{1,2}:\d\d [AP]M to \d{1,2}:\d\d [AP]M)", re.DOTALL)


def rule_text(text, is_manager):
    """A broken rule's words as this person may see them: the event's title
    only for managers. It works on the words, because an override and a job
    a settings change affected keep them as they were logged."""
    if is_manager:
        return text
    if ALL_DAY_REASON.fullmatch(text):
        return "Time off all day"
    timed = TIMED_REASON.fullmatch(text)
    return f"Overlaps time off, {timed[1]}" if timed else text


@dataclass(frozen=True)
class Blocked:
    """One event or closed date on one day."""

    day: datetime.date
    label: str
    url: str
    # A timed event's part of the day, in minutes since midnight, Eastern.
    start: int = 0
    end: int = DAY_MINUTES
    times: str = ""


def last_day(event):
    """The last Eastern date an event covers. A timed event that ends at
    midnight doesn't reach the next day."""
    if event.all_day:
        return event.last_date
    last_moment = max(event.starts_at, event.ends_at - datetime.timedelta(microseconds=1))
    return timezone.localtime(last_moment).date()


def days_of(event, first=None, last=None):
    """Each date the event covers, within first to last."""
    day, end = event.first_date, last_day(event)
    day = max(day, first) if first else day
    end = min(end, last) if last else end
    while day <= end:
        yield day
        day += DAY


def stored_events(first=None, last=None):
    """The stored events that may touch first to last; days_of settles it."""
    events = TimeOffEvent.objects.all()
    if first:
        events = events.filter(last_date__gte=first)
    if last:
        events = events.filter(first_date__lte=last)
    return events.order_by("first_date", "starts_at", "pk")


def closed_dates(first=None, last=None):
    found = DateException.objects.filter(kind=DateException.Kind.CLOSED)
    if first:
        found = found.filter(date__gte=first)
    if last:
        found = found.filter(date__lte=last)
    return found


def dates(first=None, last=None):
    """Every date from first to last with blocked time on it."""
    found = set(closed_dates(first, last).values_list("date", flat=True))
    for event in stored_events(first, last):
        found.update(days_of(event, first, last))
    return found


def minutes_of(moment):
    local = timezone.localtime(moment)
    return local.hour * 60 + local.minute


def timed_part(event, day):
    """(start, end, times) of a timed event on one of its days."""
    starts_here = event.starts_at >= local_midnight(day)
    ends_here = event.ends_at <= local_midnight(day + DAY)
    start = minutes_of(event.starts_at) if starts_here else 0
    end = DAY_MINUTES if event.ends_at >= local_midnight(day + DAY) else minutes_of(event.ends_at)
    # The clocks going back can put the end before the start on the clock.
    end = min(max(end, start + SHORTEST), DAY_MINUTES)
    start = min(start, end - SHORTEST)
    if starts_here and ends_here:
        times = f"{clock(event.starts_at)} to {clock(event.ends_at)}"
    elif starts_here:
        times = f"From {clock(event.starts_at)}"
    elif ends_here:
        times = f"Until {clock(event.ends_at)}"
    else:
        times = "All day"
    return start, end, times


def between(first, last, is_manager):
    """({date: [bars]}, {date: [timed blocks]}) from first to last."""
    bars, timed = {}, {}
    for closed in closed_dates(first, last):
        label = f"Closed: {closed.reason}" if closed.reason else "Closed"
        url = reverse("schedule-closed-date", args=[closed.pk])
        bars.setdefault(closed.date, []).append(Blocked(closed.date, label, url))
    for event in stored_events(first, last):
        title = title_of(event, is_manager)
        for day in days_of(event, first, last):
            url = f"{reverse('schedule-time-off', args=[event.pk])}?date={day.isoformat()}"
            if event.all_day:
                label = title if title == "Time off" else f"Time off: {title}"
                bars.setdefault(day, []).append(Blocked(day, label, url))
            else:
                timed.setdefault(day, []).append(Blocked(day, title, url, *timed_part(event, day)))
    return bars, timed
