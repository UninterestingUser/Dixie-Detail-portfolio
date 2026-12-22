"""Move (decision 0177): a booked job's new day and time, picked from the
open times for the job's own length, service and address, with the job
itself left out of its day. A manager can override a day with a time and a
reason. The days load two weeks at a time, each batch checked on its own."""

import datetime

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from appointments import booking
from appointments.models import Appointment
from calendars import sync as calendar_sync
from core import formats
from pricebook.pricing import PricingError
from scheduling import availability
from scheduling.models import CONTROL_APP, SchedulingSettings
from staff.authorization import user_is_manager

from . import job_changes
from .availability_views import short_reason
from .blocked_time import rule_text
from .job_changes import JobChange

# The days in one batch of the list.
BATCH = datetime.timedelta(days=14)
DAY = datetime.timedelta(days=1)


def back_to(request, default):
    """The screen the change was opened from, which the links name as next:
    this app's own addresses only, or default."""
    back = request.POST.get("next") or request.GET.get("next") or ""
    if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return back
    return default


def parse_day(text):
    try:
        return datetime.date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def day_batch(job, first, *, through=None, exclude=None):
    """(rows, the day the next batch starts or None at the end) for the open
    days from first: two weeks, or through a later day, within the control
    app's scheduling window. Only those dates are checked."""
    today = timezone.localdate()
    end = SchedulingSettings.get().last_bookable_date(today, CONTROL_APP)
    first = max(first, today)
    last = min(max(first + BATCH - DAY, through or first), end)
    if first > end:
        return [], None
    rows = []
    for day in availability.open_times(job, first, last, channel=CONTROL_APP, exclude=exclude):
        times = [{"value": f"{slot.local_time:{day.date}T%H:%M}", "label": formats.button_clock(slot.start), "words": formats.clock(slot.start)}
                 for slot in day.open_slots]
        rows.append({"date": day.date, "key": day.date.isoformat(), "times": times, "many": len(times) > 3,
                     "reason": None if times else short_reason(day)})
    return rows, (last + DAY if last < end else None)


class Picked:
    """The time chosen: one from the list ("2026-12-30T08:30"), or a day's
    Override ("override-2026-12-30") with its own time and reason."""

    def __init__(self, data):
        self.value = data.get("start", "")
        self.is_override = self.value.startswith("override-")
        self.start = self.day = self.time = None
        self.reason = ""
        if self.is_override:
            self.day = parse_day(self.value.removeprefix("override-"))
            if self.day:
                self.time = data.get(f"time-{self.day}", "")
                self.reason = data.get(f"reason-{self.day}", "").strip()
        elif "T" in self.value:
            day, self.time = self.value.split("T", 1)
            self.day = parse_day(day)
        try:
            clock = datetime.time.fromisoformat(self.time or "")
        except ValueError:
            return
        if self.day:
            self.start = timezone.make_aware(datetime.datetime.combine(self.day, clock.replace(second=0, microsecond=0, tzinfo=None)))


def movable(pk):
    return get_object_or_404(Appointment.objects.select_related("customer", "vehicle", "service_address", "quote__service"), pk=pk)


def rules_for(job, picked, is_manager):
    """The rules the picked time breaks, in words. May raise PricingError."""
    if picked.start is None or picked.start == job.scheduled_start:
        return []
    change = JobChange.keeping(job, start=picked.start, own_length=True)
    return [rule_text(reason.text, is_manager) for _, reasons in job_changes.rules_broken(change) for reason in reasons]


def appointment_move(request, pk):
    job = movable(pk)
    is_manager = user_is_manager(request.user)
    back = back_to(request, reverse("appointment", args=[pk]))
    if job.status != Appointment.Status.BOOKED:
        messages.error(request, "Only a booked job can be moved.")
        return redirect("appointment", pk=pk)
    here = reverse("appointment-move", args=[pk])
    length = availability.job_from(job)
    day = parse_day(request.GET.get("override"))
    if request.headers.get("HX-Request"):
        if day and is_manager:
            panel = {"day": day, "key": day.isoformat(), "time": ""}
            return render(request, "control/_move_override.html", {"appointment": job, "panel": panel})
        rows, later = day_batch(length, parse_day(request.GET.get("after")) or timezone.localdate(), exclude=job.pk)
        return render(request, "control/_open_days.html", {"rows": rows, "later": later, "is_manager": is_manager, "days_url": here})
    errors, panel, picked, text_customer = [], None, Picked(request.POST), True
    if request.method == "POST":
        text_customer = "text_customer" in request.POST
        errors, change = save_move(request, job, picked, text_customer)
        if not errors:
            return redirect(back)
        if is_manager and picked.day and (picked.is_override or change is not None and change.broken):
            panel = {"day": picked.day, "time": picked.time, "reason": picked.reason,
                     "rules": [rule_text(reason.text, is_manager) for _, reasons in (change.broken if change else []) for reason in reasons],
                     "error": bool(change and change.broken)}
    elif day and is_manager:
        # The Override link opened as a page of its own.
        panel = {"day": day, "time": ""}
    if panel:
        panel["key"] = panel["day"].isoformat()
    job = movable(pk)
    rows, later = day_batch(length, timezone.localdate(), through=panel["day"] if panel else picked.day, exclude=pk)
    # A day outside the list, such as one past the window, still gets its panel.
    context = {
        "appointment": job, "rows": rows, "later": later, "is_manager": is_manager, "days_url": here, "errors": errors,
        "panel": panel, "panel_listed": panel and any(row["key"] == panel["key"] for row in rows), "picked": picked.value,
        "text_customer": text_customer, "back": back, "next": back, "length": length.minutes, "time_off_warning": calendar_sync.time_off_warning(),
    }
    return render(request, "control/move.html", context, status=400 if errors else 200)


def save_move(request, job, picked, text_customer):
    """([what is wrong], the change): nothing is wrong once it is saved."""
    if picked.start is None:
        return ["Pick a time first."], None
    if picked.start == job.scheduled_start:
        return ["The job is already at that time."], None
    change = JobChange.keeping(job, start=picked.start, own_length=True, text_customer=text_customer, override_reason=picked.reason)
    try:
        job_changes.save(request, change, lambda done: (
            f"Moved to {formats.short_when(picked.start)}." + (" The job was re-priced." if done.changed_services else "")))
    except booking.RulesBroken:
        if user_is_manager(request.user):
            return [f"{formats.short_when(picked.start)}: outside the rules."], change
        words = [rule_text(reason.text, False) for _, reasons in change.broken for reason in reasons]
        return [*words, "Only a manager can book off hours. Pick another time."], change
    except (PricingError, booking.BookingError) as error:
        return [str(error)], change
    return [], change


@require_POST
def appointment_move_check(request, pk):
    """The rules an Override's time breaks, as it is typed (htmx)."""
    job = movable(pk)
    is_manager = user_is_manager(request.user)
    picked = Picked(request.POST)
    try:
        rules = rules_for(job, picked, is_manager)
    except (PricingError, booking.BookingError) as error:
        rules = [str(error)]
    panel = {"key": picked.day.isoformat() if picked.day else "", "rules": rules, "reason": picked.reason}
    return render(request, "control/_move_rules.html", {"appointment": job, "panel": panel, "is_manager": is_manager})
