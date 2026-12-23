"""Today (decision 0178): the job at hand with its time and one next step,
the day's other jobs, the first alerts and the next jobs. It only shows
them: each button posts where the job's own screen does, and comes back.

"/" opens it, or Schedule on a device that says so under More, Opens on.
"""

import datetime
from dataclasses import dataclass, field

from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe

from appointments import day_of
from appointments.models import Appointment
from billing import payments
from core import formats
from core.scheduling import format_minutes, format_running
from messaging.models import Message
from scheduling.availability import local_midnight
from staff.authorization import user_is_manager

from . import action_items, blocked_time, schedule_views
from .request_views import contact_links
from .templatetags.control import money

DAY = datetime.timedelta(days=1)
# The first screen "/" opens, kept on each device like the schedule's view.
OPENS_ON = {"today": "Today", "schedule": "Schedule"}
COOKIE = "opens_on"
ALERTS_SHOWN = 5
NEXT_SHOWN = 3
UNSENT = (Message.Status.BLOCKED, Message.Status.FAILED)


def opens_on(request):
    chosen = request.COOKIES.get(COOKIE)
    return chosen if chosen in OPENS_ON else "today"


@require_POST
def set_opens_on(request):
    """More, Opens on: which screen "/" opens on this device."""
    chosen = request.POST.get("opens_on")
    response = redirect("settings")
    if chosen in OPENS_ON:
        response.set_cookie(COOKIE, chosen, max_age=schedule_views.COOKIE_AGE, samesite="Lax", httponly=True, secure=request.is_secure())
        messages.success(request, f"Opens on {OPENS_ON[chosen]}.")
    return response


# The jobs ----------------------------------------------------------------------


def jobs_for(user):
    """The jobs Today may show this person, by start: every job but canceled
    ones, as on Schedule. The one place to filter by person."""
    return schedule_views.with_details(Appointment.objects.exclude(status=Appointment.Status.CANCELED)).order_by("scheduled_start")


def booked(user):
    return jobs_for(user).filter(status=Appointment.Status.BOOKED)


def owed_today(user, today):
    """The first job finished today with a balance, and the balance, or
    None. Not an imported job, as on Unpaid."""
    finished = jobs_for(user).filter(
        status=Appointment.Status.COMPLETED, paid_at__isnull=True,
        completed_at__gte=local_midnight(today), completed_at__lt=local_midnight(today + DAY),
    ).exclude(source=Appointment.Source.IMPORT)
    return next(((job, owed) for job in finished for owed in [payments.balance(job)] if owed > 0), None)


@dataclass
class Step:
    label: str
    state: str = ""  # done, next or neither
    when: object = None


@dataclass
class AtHand:
    """The job at hand: its state, the time that matters and its label, two
    lines beside it, and how far along it is. The template picks the state's
    one button."""

    job: Appointment
    state: str  # before, sent, on_site, again, owed or next
    label: str
    big: str
    small: str = ""
    beside: list = field(default_factory=list)
    steps: list = field(default_factory=list)
    contact: dict = None

    @property
    def to_confirm(self):
        return self.job.is_unconfirmed and self.state in ("before", "sent", "next")

    @property
    def is_waiting(self):
        """Before arriving, when the drive and On my way still matter."""
        return self.state in ("before", "sent")


def clock_parts(moment):
    """("7:25", "AM"), so the time can be large."""
    return tuple(formats.clock(moment).split(" "))


def steps_of(job):
    """Arrived, Completed, Paid (V2.md): On my way is never one of them."""
    steps = [Step("Arrived", when=job.arrived_at), Step("Completed", when=job.departed_at), Step("Paid", when=job.paid_at)]
    is_completed = job.status == Appointment.Status.COMPLETED
    done = [job.arrived_at is not None, is_completed, job.paid_at is not None]
    waiting = next((place for place, is_done in enumerate(done) if not is_done and not any(done[place:])), None)
    for place, step in enumerate(steps):
        step.state = "done" if done[place] else "next" if place == waiting else ""
    return steps


def at_hand(job, now, owed=None):
    """What Today shows for the job at hand, by how far along it is."""
    start, end = job.scheduled_start, job.ends_at
    contact = contact_links(job.customer)
    today = timezone.localdate(now)
    if owed is not None:
        done_at = job.departed_at or job.completed_at
        return AtHand(job, "owed", "Balance", money(owed), beside=[f"Completed {formats.clock(done_at)}"], steps=steps_of(job), contact=contact)
    if timezone.localdate(start) > today:
        day = timezone.localdate(start)
        return AtHand(job, "next", "Next job", f"{day:%b} {day.day}", beside=[f"{day:%a}, {formats.clock(start)}"], contact=contact)
    if job.arrived_at is not None or job.departed_at is not None:
        # Booked again after it was completed: its times are fixed on the job.
        state = "on_site" if job.departed_at is None else "again"
        label, (big, small) = ("Done by", clock_parts(end)) if end else ("Arrived", clock_parts(job.arrived_at or start))
        beside = []
        if state == "on_site":
            beside = [f"On site {format_running(max(int((now - job.arrived_at).total_seconds() // 60), 0))}"]
        return AtHand(job, state, label, big, small, beside, steps_of(job), contact)
    times = formats.time_span(start, end) if end else ""
    sent = day_of.on_my_way_sent(job)
    if sent is not None:
        words = "Text not sent" if sent.status in UNSENT else f"Texted {formats.clock(sent.created_at)}"
        return AtHand(job, "sent", "Arrive", *clock_parts(start), [words, times], steps_of(job), contact)
    leave = day_of.leave_at(job)
    if leave is None:
        return AtHand(job, "before", "Starts", *clock_parts(start), [times], steps_of(job), contact)
    return AtHand(job, "before", "Leave by", *clock_parts(leave), [f"{format_minutes(job.drive_minutes)} drive", times], steps_of(job), contact)


def off_today(today, is_manager):
    """(words, address) for today's Time Off or closed day in one line, or
    None. Only managers see an event's title (blocked_time)."""
    bars, timed = blocked_time.between(today, today, is_manager)
    found = [(off.label, off.url) for off in bars.get(today, [])]
    if not found:
        found = [(reason, "") for reasons in schedule_views.closed_days(today, today).values() for reason in reasons]
    found += [(f"{off.label}, {off.times}", off.url) for off in timed.get(today, [])]
    if not found:
        return None
    return " · ".join(words for words, _ in found), found[0][1] if len(found) == 1 else ""


@require_safe
def today(request):
    now, day = timezone.now(), timezone.localdate()
    is_manager = user_is_manager(request.user)
    waiting = list(booked(request.user).filter(scheduled_start__gte=local_midnight(day), scheduled_start__lt=local_midnight(day + DAY)))
    ahead = booked(request.user).filter(scheduled_start__gte=local_midnight(day + DAY))
    hand, coming = None, list(ahead[:NEXT_SHOWN + 1])
    if waiting:
        hand = at_hand(waiting[0], now)
    elif found := owed_today(request.user, day):
        hand = at_hand(found[0], now, owed=found[1])
    elif coming:
        hand = at_hand(coming.pop(0), now)
    later, coming = waiting[1:], coming[:NEXT_SHOWN]
    schedule_views.mark_clashes([*later, *coming])
    alerts = action_items.items(request.user)
    return render(request, "control/today.html", {
        "day": day, "hand": hand, "later": later, "coming": coming, "alert_items": alerts[:ALERTS_SHOWN], "alerts_open": len(alerts),
        "off": off_today(day, is_manager), "is_manager": is_manager, **schedule_views.notices(),
    })
