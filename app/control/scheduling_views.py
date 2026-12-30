"""The scheduling settings screen, date exceptions, the booked jobs a change
leaves outside the rules, (decision 0056).

Only a manager changes the scheduling settings. Every signed-in user can see
them. Price & book (availability_views) shows what the rules allow.

The website's date picker for a request takes the website scheduling window
when the site is built, so saving a new website window asks for a rebuild
(decision 0172), as a pricebook publish does. So does saving or removing a
closed day with a customer note, which the site shows (decision 0192).
"""

import datetime

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe

from geo.models import LocationSettings
from core.formats import short_date
from pricebook.site_rebuild import request_rebuild
from scheduling import changes
from scheduling.models import WEEKDAYS, AffectedJob, DateException, OpenWeekday, SchedulingSettings, SettingsChange
from staff.authorization import user_is_manager

from .location_views import require_manager
from .scheduling_forms import DateExceptionForm, SchedulingSettingsForm, WeekdayForm, hours_words


def weekday_forms(data=None):
    rows = {row.weekday: row for row in OpenWeekday.objects.all()}
    forms = []
    for number, name in enumerate(WEEKDAYS):
        row = rows.get(number)
        initial = {"is_open": row.is_open, "opens_at": row.opens_at, "closes_at": row.closes_at, "latest_start": row.latest_start} if row else {}
        forms.append((number, name, WeekdayForm(data, prefix=f"day{number}", initial=initial)))
    return forms


def dates_words(first, last):
    """One date, or the first and last of a range."""
    return short_date(first) if first == last else f"{short_date(first)} to {short_date(last)}"


def rebuild_for_note(*notes):
    """The website shows a closed day's customer note, so a save that adds,
    changes or removes one asks for a rebuild."""
    if any(notes):
        transaction.on_commit(lambda: request_rebuild("closed days changed"))


def closed_days(posted=None):
    """The Closed days still to come or under way, by their next day, each with
    the form that changes it, and the form that adds one. posted is a refused one."""
    rows, adding = [], posted
    today = timezone.localdate()
    coming = [(exception.next_occurrence(today), exception) for exception in DateException.objects.all()]
    for (first, last), exception in sorted((row for row in coming if row[0]), key=lambda row: (row[0], row[1].pk)):
        form = DateExceptionForm(instance=exception, form_id=f"closed-day-{exception.pk}")
        if posted is not None and posted.instance.pk == exception.pk:
            form, adding = posted, None
        words = "Closed"
        if exception.kind == DateException.Kind.HOURS:
            words = hours_words(exception.opens_at, exception.closes_at, exception.latest_start)
        elif exception.repeats_yearly:
            words = "Closed every year"
        rows.append({"exception": exception, "when": dates_words(first, last), "words": words, "form": form})
    return rows, adding or DateExceptionForm()


def after_change(request, before, summary):
    """List the booked jobs the change left outside the rules, if any."""
    change = changes.record(before, summary, request.user)
    if change is None:
        messages.success(request, f"{summary}. No booked job is outside the new rules.")
        return redirect("scheduling-settings")
    count = change.affected_jobs.count()
    jobs = "1 booked job now falls" if count == 1 else f"{count} booked jobs now fall"
    messages.warning(request, f"{summary}. {jobs} outside the rules: keep or reschedule each.")
    return redirect("scheduling-change", pk=change.pk)


def scheduling_settings(request):
    settings = SchedulingSettings.get()
    data = request.POST if request.method == "POST" else None
    if data is not None:
        require_manager(request, "change the scheduling settings")
    # Read before the form, which writes the new values onto the row as it checks them.
    website_window = (settings.website_window, settings.website_window_unit)
    form = SchedulingSettingsForm(data, instance=settings)
    days = weekday_forms(data)
    if data is not None and form.is_valid() and all(f.is_valid() for _, _, f in days):
        before = changes.snapshot()
        with transaction.atomic():
            settings = form.save(commit=False)
            settings._change_reason = "Changed in the control app"
            settings.save()
            for number, _, day_form in days:
                values = day_form.cleaned_data
                row, _ = OpenWeekday.objects.get_or_create(weekday=number)
                # A closed day keeps no hours.
                is_open = values["is_open"]
                new = (is_open, *(values[name] if is_open else None for name in ("opens_at", "closes_at", "latest_start")))
                if new != (row.is_open, row.opens_at, row.closes_at, row.latest_start):
                    row.is_open, row.opens_at, row.closes_at, row.latest_start = new
                    row._change_reason = "Changed in the control app"
                    row.save()
            if (settings.website_window, settings.website_window_unit) != website_window:
                transaction.on_commit(lambda: request_rebuild("website scheduling window changed"))
        return after_change(request, before, "Saved the scheduling settings")
    return settings_screen(request, form, days)


def settings_screen(request, form, days, posted_day=None):
    """Schedule, under More. A mistake opens the fold it is in, and the notice on
    top names each one, so none is out of sight (decision 0183)."""
    folds = form.folds()
    exceptions, exception_form = closed_days(posted_day)
    wrong = [name[:3] for _, name, day_form in days if day_form.errors] + [fold["name"] for fold in folds.values() if fold["wrong"]]
    context = {
        "form": form,
        "days": days,
        "folds": folds,
        "wrong": wrong + (["Closed days"] if posted_day is not None else []),
        "days_wrong": posted_day is not None,
        "can_edit": user_is_manager(request.user),
        "exceptions": exceptions,
        "exception_form": exception_form,
        "home": LocationSettings.get().home is not None,
        "waiting": changes.waiting().count(),
        "history": SchedulingSettings.get().history.order_by("-history_date")[:5],
    }
    return render(request, "control/scheduling_settings.html", context)


@require_POST
def date_exception_add(request):
    require_manager(request, "change the scheduling settings")
    try:
        day = datetime.date.fromisoformat(request.POST.get("date", ""))
    except ValueError:
        day = None
    # A date that already has an exception gets the new one in its place.
    known = DateException.objects.filter(date=day).first() if day else None
    old_note = known.customer_note if known else ""
    form = DateExceptionForm(request.POST, instance=known, form_id=f"closed-day-{known.pk}" if known else "closed-day")
    if not form.is_valid():
        # Back with what was typed and the mistake beside it, the fold open.
        return settings_screen(request, SchedulingSettingsForm(instance=SchedulingSettings.get()), weekday_forms(), posted_day=form)
    before = changes.snapshot()
    exception = form.save(commit=False)
    exception._change_reason = "Set in the control app"
    with transaction.atomic():
        exception.save()
        rebuild_for_note(old_note, exception.customer_note)
    summary = f"{exception.date:%a %b %-d, %Y}"
    if exception.last_date:
        summary += f" to {exception.last_date:%a %b %-d, %Y}"
    summary += f"{' are' if exception.last_date else ' is'} {exception.get_kind_display().lower()}"
    return after_change(request, before, summary + (", every year" if exception.repeats_yearly else ""))


@require_POST
def date_exception_delete(request, pk):
    require_manager(request, "change the scheduling settings")
    exception = get_object_or_404(DateException, pk=pk)
    before = changes.snapshot()
    when = f"{exception.date:%a %b %-d, %Y}"
    exception._change_reason = "Removed in the control app"
    with transaction.atomic():
        exception.delete()
        rebuild_for_note(exception.customer_note)
    return after_change(request, before, f"Removed the exception on {when}")


def scheduling_change(request, pk):
    """The booked jobs a settings change left outside the rules, to keep or
    reschedule. Rescheduling is done on the job's own screen."""
    change = get_object_or_404(SettingsChange, pk=pk)
    jobs = change.affected_jobs.select_related("appointment__customer", "appointment__vehicle", "decided_by")
    if request.method == "POST":
        require_manager(request, "decide the jobs a settings change affects")
        for affected in jobs.filter(choice=""):
            if request.POST.get(f"keep-{affected.pk}") == "on" or request.POST.get("all") == "keep":
                changes.decide(affected, AffectedJob.Choice.KEEP, request.user)
        messages.success(request, "Saved.")
        return redirect("scheduling-change", pk=pk)
    context = {"change": change, "jobs": jobs, "can_edit": user_is_manager(request.user)}
    return render(request, "control/scheduling_change.html", context)


@require_safe
def scheduling_waiting(request):
    """Every booked job still waiting for a keep-or-reschedule choice."""
    context = {"jobs": changes.waiting().select_related("appointment__customer", "change"), "can_edit": user_is_manager(request.user)}
    return render(request, "control/scheduling_waiting.html", context)
