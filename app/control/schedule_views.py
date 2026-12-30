"""The Schedule screen's views, like the Google Calendar app (decision 0096):
Schedule, a list of the days with jobs that loads more as it scrolls; Day,
3 Days and Week, with hour rows and a column a day; and Month, a grid.

Weeks start on Sunday. Canceled jobs are on none of them. An unconfirmed
job is yellow in every view, with its reason, and one line at the top, "2 to
settle", opens those that start soon and the calendar flags (decision 0178). Time Off and closed dates are gray
in every view, beside the jobs (decision 0167, blocked_time). The last view
used is remembered on each device in a cookie; with none, the screen opens
in Schedule. A bar of icons along the top, one per view, picks the view
(decision 0097).
"""

import calendar
import datetime
from dataclasses import dataclass, field

from django.db.models import Prefetch
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_safe

from appointments import confirmation
from appointments.models import Appointment
from calendars import sync as calendar_sync
from calendars.models import CalendarFlag
from core import formats
from geo import google
from scheduling.availability import day_reasons, load_rules, local_midnight
from scheduling.models import DateException, OpenWeekday, SchedulingSettings, TimeOffEvent
from staff.authorization import user_is_manager
from staff.models import Assignment

from . import blocked_time, calendar_views
from .blocked_time import minutes_of
from .request_views import contact_links

VIEWS = {"schedule": "List", "day": "Day", "3day": "3 Days", "week": "Week", "month": "Month"}
# Each view's icon in the bar along the top: the Material Symbols the Google
# Calendar app's views are drawn from, served from the app (decision 0097).
ICONS = {"schedule": "view_agenda", "day": "calendar_view_day", "3day": "view_column", "week": "calendar_view_week", "month": "calendar_view_month"}
COOKIE = "schedule_view"
COOKIE_AGE = 400 * 24 * 60 * 60
# Days with jobs the Schedule list loads at a time, each way.
CHUNK = 14
# Jobs and blocked times a month box shows before "+N more".
MONTH_BOX = 3
# The working day when no day in view is open.
DEFAULT_HOURS = (8, 17)
DAY = datetime.timedelta(days=1)


def parse_date(text):
    try:
        return datetime.date.fromisoformat(text)
    except (TypeError, ValueError):
        return timezone.localdate()


def week_start(day):
    """The Sunday on or before day."""
    return day - datetime.timedelta(days=(day.weekday() + 1) % 7)


def add_months(day, months):
    index = day.month - 1 + months
    return datetime.date(day.year + index // 12, index % 12 + 1, 1)


def jobs(first, last):
    """The jobs from first to last, inclusive, by start, without canceled jobs."""
    return with_details(
        Appointment.objects.filter(scheduled_start__gte=local_midnight(first), scheduled_start__lt=local_midnight(last + DAY))
        .exclude(status=Appointment.Status.CANCELED)
    ).order_by("scheduled_start")


def with_details(appointments):
    """The jobs with what a row or a block shows of each."""
    return (
        appointments.select_related("customer", "vehicle", "service_address")
        .prefetch_related(
            "lines", Prefetch("assignments", queryset=Assignment.objects.select_related("staff_member")),
            Prefetch("calendar_flags", to_attr="clash_flags", queryset=CalendarFlag.objects.filter(
                kind=CalendarFlag.Kind.CLASH, outcome__in=[CalendarFlag.Outcome.OPEN, CalendarFlag.Outcome.KEPT])),
        )
    )


def mark_clashes(appointments):
    """Set each job's clash: "Time Off clash" while its clash flag is open,
    "Time Off clash, kept" once a manager kept it. A kept flag stays after
    the job or the event moves away, so it counts only while they overlap."""
    kept_ids = {flag.event_id for job in appointments for flag in job.clash_flags if flag.outcome == CalendarFlag.Outcome.KEPT}
    events, buffer = {}, None
    if kept_ids:
        events = {event.event_id: event for event in TimeOffEvent.objects.filter(
            calendar=TimeOffEvent.Calendar.TIME_OFF, event_id__in=kept_ids)}
        buffer = datetime.timedelta(minutes=SchedulingSettings.get().time_off_buffer_minutes)
    for job in appointments:
        job.clash = ""
        if any(flag.outcome == CalendarFlag.Outcome.OPEN for flag in job.clash_flags):
            job.clash = "Time Off clash"
        elif any(flag.event_id in events and calendar_sync.covers(events[flag.event_id], job, buffer) for flag in job.clash_flags):
            job.clash = "Time Off clash, kept"


def by_day(first, last):
    found = {}
    appointments = list(jobs(first, last))
    mark_clashes(appointments)
    for appointment in appointments:
        found.setdefault(timezone.localtime(appointment.scheduled_start).date(), []).append(appointment)
    return found


def closed_days(first, last):
    """{date: [reason text]} for the closed days from first to last: a
    closed weekday, a closed date or Time Off all day."""
    rules = load_rules(first, last)
    today = timezone.localdate()
    found, day = {}, first
    while day <= last:
        _, reasons = day_reasons(rules, day, today, window=False)
        if reasons:
            found[day] = [reason.text for reason in reasons]
        day += DAY
    return found


# The Schedule list ------------------------------------------------------------


def job_dates(**lookups):
    """The Eastern dates that have jobs, by the given scheduled_start lookups."""
    return (
        Appointment.objects.filter(**lookups).exclude(status=Appointment.Status.CANCELED)
        .annotate(day=TruncDate("scheduled_start")).values_list("day", flat=True).distinct()
    )


def in_order(appointments, timed):
    """A day's jobs and timed blocks by start, each {"job": …} or {"off": …}."""
    entries = [(minutes_of(job.scheduled_start), 1, {"job": job}) for job in appointments]
    entries += [(off.start, 0, {"off": off}) for off in timed]
    return [entry for _, _, entry in sorted(entries, key=lambda item: item[:2])]


def groups(first, last, is_manager):
    """[(date, {"bars", "entries", "jobs"})] for the days with jobs or
    blocked time from first to last, with today even when it has none."""
    found = by_day(first, last)
    bars, timed = blocked_time.between(first, last, is_manager)
    days = set(found) | set(bars) | set(timed)
    today = timezone.localdate()
    if first <= today <= last:
        days.add(today)
    return [(day, {"bars": bars.get(day, []), "jobs": found.get(day, []),
                   "entries": in_order(found.get(day, []), timed.get(day, []))}) for day in sorted(days)]


def later_chunk(day, is_manager):
    """The days from day on, up to CHUNK days with jobs or blocked time, and
    the date to load from next, or None when there is nothing later."""
    dates = set(job_dates(scheduled_start__gte=local_midnight(day)).order_by("day")[:CHUNK])
    dates = sorted(dates | blocked_time.dates(first=day))[:CHUNK]
    today = timezone.localdate()
    if len(dates) == CHUNK:
        return groups(day, dates[-1], is_manager), dates[-1] + DAY
    last = max(dates + ([today] if today >= day else []), default=None)
    return (groups(day, last, is_manager) if last else []), None


def earlier_chunk(day, is_manager):
    """The days before day, back to CHUNK days with jobs or blocked time, and
    the date to load before next, or None when there is nothing earlier."""
    dates = set(job_dates(scheduled_start__lt=local_midnight(day)).order_by("-day")[:CHUNK])
    dates = sorted(dates | blocked_time.dates(last=day - DAY), reverse=True)[:CHUNK]
    today = timezone.localdate()
    if len(dates) == CHUNK:
        return groups(dates[-1], day - DAY, is_manager), dates[-1]
    first = min(dates + ([today] if today < day else []), default=None)
    return (groups(first, day - DAY, is_manager) if first else []), None


@require_safe
def schedule_more(request):
    """More of the Schedule list as it scrolls (htmx): later days after=,
    or earlier days before=."""
    is_manager = user_is_manager(request.user)
    if "before" in request.GET:
        days, before = earlier_chunk(parse_date(request.GET["before"]), is_manager)
        context = {"days": days, "before": before, "earlier": True}
    else:
        days, after = later_chunk(parse_date(request.GET.get("after")), is_manager)
        context = {"days": days, "after": after}
    context["today"] = timezone.localdate()
    return render(request, "control/_schedule_days.html", context)


# Day, 3 Days and Week ------------------------------------------------------


@dataclass
class Block:
    """A job, or a timed Time Off event (off), in a day's column."""

    appointment: Appointment | None
    start: int  # minutes since midnight, Eastern
    end: int
    off: blocked_time.Blocked | None = None
    lane: int = 0
    lanes: int = 1
    style: str = ""


@dataclass
class Column:
    day: datetime.date
    closed: list
    blocks: list = field(default_factory=list)
    bars: list = field(default_factory=list)  # all-day Time Off and a closed date
    now: str = ""


def place(appointment, day):
    start = minutes_of(appointment.scheduled_start)
    ends_at = appointment.ends_at
    if ends_at is None:
        end = start + 60
    elif timezone.localtime(ends_at).date() > day:
        end = 24 * 60
    else:
        end = max(minutes_of(ends_at), start + 15)
    return Block(appointment, start, end)


def set_lanes(blocks):
    """Side by side where blocks overlap: each cluster of overlapping blocks
    shares the column's width, each block in the first lane free at its start."""
    cluster, cluster_end = [], 0

    def close():
        lanes = max(block.lane for block in cluster) + 1
        for block in cluster:
            block.lanes = lanes

    for block in sorted(blocks, key=lambda b: (b.start, b.end)):
        if cluster and block.start >= cluster_end:
            close()
            cluster = []
        lane_ends = {}
        for other in cluster:
            lane_ends[other.lane] = max(lane_ends.get(other.lane, 0), other.end)
        block.lane = next(lane for lane in range(len(cluster) + 1) if lane_ends.get(lane, 0) <= block.start)
        cluster_end = max(cluster_end if cluster else 0, block.end)
        cluster.append(block)
    if cluster:
        close()


def working_hours(days, closed):
    """(first hour, last hour) of the open days' hours, or the default."""
    weekdays = {row.weekday: row for row in OpenWeekday.objects.filter(is_open=True)}
    open_rows = [weekdays[day.weekday()] for day in days if day.weekday() in weekdays and day not in closed]
    if not open_rows:
        open_rows = list(weekdays.values())
    if not open_rows:
        return DEFAULT_HOURS
    first = min(row.opens_at for row in open_rows)
    last = max(row.closes_at for row in open_rows)
    return first.hour, last.hour + (1 if last.minute else 0)


def time_grid(days, is_manager):
    """The columns and hour rows for days: the working day, stretched to fit
    any job or timed Time Off outside it."""
    found = by_day(days[0], days[-1])
    closed = closed_days(days[0], days[-1])
    bars, timed = blocked_time.between(days[0], days[-1], is_manager)
    columns = []
    for day in days:
        blocks = [place(appointment, day) for appointment in found.get(day, [])]
        blocks += [Block(None, off.start, off.end, off=off) for off in timed.get(day, [])]
        column = Column(day, closed.get(day, []), blocks, bars.get(day, []))
        set_lanes(column.blocks)
        columns.append(column)
    first_hour, last_hour = working_hours(days, closed)
    blocks = [block for column in columns for block in column.blocks]
    if blocks:
        first_hour = min(first_hour, min(block.start for block in blocks) // 60)
        last_hour = max(last_hour, -(-max(block.end for block in blocks) // 60))
    span = (last_hour - first_hour) * 60
    for column in columns:
        for block in column.blocks:
            top = (block.start - first_hour * 60) / span * 100
            height = (block.end - block.start) / span * 100
            width = 100 / block.lanes
            block.style = f"top:{top:.3f}%;height:{height:.3f}%;left:{block.lane * width:.3f}%;width:{width:.3f}%"
    now = timezone.localtime()
    for column in columns:
        minute = now.hour * 60 + now.minute
        if column.day == now.date() and first_hour * 60 <= minute <= last_hour * 60:
            column.now = f"top:{(minute - first_hour * 60) / span * 100:.3f}%"
    hours = [datetime.time(hour) for hour in range(first_hour, last_hour)]
    return {"columns": columns, "has_bars": bool(bars), "hours": hours, "first_minute": first_hour * 60, "last_minute": last_hour * 60}


# Month -------------------------------------------------------------------------


def month_grid(day, is_manager):
    first = day.replace(day=1)
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    start, end = week_start(first), week_start(last) + 6 * DAY
    found = by_day(start, end)
    closed = closed_days(start, end)
    bars, timed = blocked_time.between(start, end, is_manager)
    weeks, cell = [], start
    while cell <= end:
        week = []
        for _ in range(7):
            day_jobs = found.get(cell, [])
            # The bars first: they say the day is closed.
            entries = [{"off": bar} for bar in bars.get(cell, [])] + in_order(day_jobs, timed.get(cell, []))
            shown = entries if len(entries) <= MONTH_BOX else entries[: MONTH_BOX - 1]
            week.append({
                "day": cell, "in_month": cell.month == first.month, "closed": cell in closed,
                "jobs": day_jobs, "entries": shown, "more": len(entries) - len(shown),
                "blocked": bool(bars.get(cell) or timed.get(cell)),
            })
            cell += DAY
        weeks.append(week)
    return weeks


# The screen --------------------------------------------------------------------


def chosen_view(request):
    view = request.GET.get("view") or request.COOKIES.get(COOKIE) or "schedule"
    return view if view in VIEWS else "schedule"


def span_title(first, last):
    """The date bar's days: "Dec 22 – Tuesday" or "Dec 20 – 26"."""
    if first == last:
        return formats.long_date(first)
    until = formats.month_day(last) if first.month != last.month else str(last.day)
    return f"{formats.month_day(first)} {formats.DASH} {until}"


def unconfirmed_soon():
    """[(job, contact links)] for the unconfirmed jobs that start within the
    banner's hours (a scheduling setting), soonest first."""
    hours = SchedulingSettings.get().unconfirmed_banner_hours
    return {"hours": hours, "jobs": [(job, contact_links(job.customer)) for job in confirmation.soon(hours)]}


def notices():
    """The notices Today and Schedule share, each one line that opens
    (_day_notices.html): old Time Off data (decision 0098) and the website's
    share of today's address lookups used up (decision 0115)."""
    return {"time_off_line": calendar_sync.time_off_line(), "time_off_warning": calendar_sync.time_off_warning(),
            "lookups_used_up": google.public_share_used()}


@require_safe
def schedule(request):
    view = chosen_view(request)
    day = parse_date(request.GET.get("date"))
    today = timezone.localdate()
    is_manager = user_is_manager(request.user)
    flags, unconfirmed = list(calendar_views.open_flags()), unconfirmed_soon()
    context = {
        "view": view,
        "views": VIEWS,
        "view_bar": [(key, label, ICONS[key]) for key, label in VIEWS.items()],
        "day": day,
        "today": today,
        **notices(),
        "is_manager": is_manager,
        # In one line that opens: the calendar flags (decision 0098), and the
        # unconfirmed jobs that start soon, with call and text links (0112).
        "calendar_flags": flags,
        "unconfirmed_soon": unconfirmed,
        "to_settle": len(flags) + len(unconfirmed["jobs"]),
    }
    if view == "schedule":
        days, after = later_chunk(day, is_manager)
        context.update(days=days, after=after, before=day, title=day.strftime("%B %Y"), step=7)
    elif view == "month":
        first = day.replace(day=1)
        context.update(weeks=month_grid(day, is_manager), title=first.strftime("%B %Y"),
                       previous=add_months(first, -1), next=add_months(first, 1))
    else:
        count = {"day": 1, "3day": 3, "week": 7}[view]
        first = week_start(day) if view == "week" else day
        days = [first + offset * DAY for offset in range(count)]
        context.update(time_grid(days, is_manager), title=span_title(days[0], days[-1]), step=count, first=first)
    if "step" in context:
        anchor = context.get("first", day)
        context.update(previous=anchor - context["step"] * DAY, next=anchor + context["step"] * DAY)
    response = render(request, "control/schedule.html", context)
    if "view" in request.GET and request.GET["view"] in VIEWS:
        response.set_cookie(COOKIE, view, max_age=COOKIE_AGE, samesite="Lax", httponly=True, secure=request.is_secure())
    return response


# Blocked time ------------------------------------------------------------------


@require_safe
def time_off_detail(request, pk):
    """One event from the stored Time Off copy, read-only: it changes only in
    Google Calendar."""
    event = get_object_or_404(TimeOffEvent, pk=pk)
    return render(request, "control/blocked_time.html", {
        "title": blocked_time.title_of(event, user_is_manager(request.user)),
        "event": event, "last_day": blocked_time.last_day(event),
        "source": blocked_time.SOURCES[event.calendar],
        "back_date": parse_date(request.GET.get("date") or event.first_date.isoformat()),
    })


@require_safe
def closed_date_detail(request, pk):
    """One closed day of the Closed days list, read-only: it changes on
    More, Schedule. date= is the day tapped, for a range or a yearly one."""
    closed = get_object_or_404(DateException, pk=pk, kind=DateException.Kind.CLOSED)
    day = parse_date(request.GET.get("date") or closed.date.isoformat())
    first, last = next(iter(closed.occurrences(day, day)), (closed.date, closed.last_date or closed.date))
    return render(request, "control/blocked_time.html", {
        "title": closed.reason or "Closed", "closed": closed, "first_day": first, "last_day": last,
        "source": "Closed in the control app", "back_date": day,
    })
