"""The day of a job in the control app (decisions 0062, 0141 and 0178): On my
way, Arrived and Completed (stored as departed) on the job screen, on Today
and from a notification's buttons, Directions, edits to the recorded times,
and the time-on-site report.

A notification's button posts to a signed link (notifications.notify.
action_url) from the service worker, which can't send the page's CSRF
token: the signature, made only for pushes, stands in for it, and the
person must still be signed in."""

from collections import defaultdict
from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST, require_safe

from appointments import day_of
from appointments.models import Appointment, AppointmentLine, Recorded
from core.scheduling import format_minutes
from notifications import notify
from staff.authorization import user_is_manager

from .move_views import back_to


def job_url(job, part="day-of"):
    return reverse("appointment", args=[job.pk]) + f"#{part}"


def clock(moment):
    return f"{timezone.localtime(moment):%-I:%M %p}"


def reading(request):
    """The one location reading a job-screen tap may send, as floats, or
    (None, None). It is used for the distance only and not kept."""
    try:
        latitude, longitude = float(request.POST["latitude"]), float(request.POST["longitude"])
    except (KeyError, ValueError):
        return None, None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None, None
    return latitude, longitude


def do(job, act, user, how, latitude=None, longitude=None, again=False):
    """(message, the screen to open or None) for one tap."""
    if act == "on_my_way":
        result = day_of.on_my_way(job, user, again=again)
        if result is None:
            sent = day_of.on_my_way_sent(job)
            return f"On my way was already sent at {clock(sent.created_at)}. Send it again from the job screen.", job_url(job, "on-my-way")
        message, arrival = result
        if message is None:
            return "No mobile number on record, so no text. Call them.", job_url(job)
        return f"On my way: texting {job.customer.first_name or 'the customer'} you'll arrive around {arrival:%-I:%M %p}.", None
    which = act
    done = day_of.record(job, which, how, latitude=latitude, longitude=longitude)
    when = getattr(job, f"{which}_at")
    label = day_of.WORDS[which]
    if not done:
        return f"{label} was already recorded at {clock(when)}.", None
    if which == "departed":
        from billing import payments

        return f"Completed at {clock(when)}.", payments.payment_screen(job)
    return f"Arrived at {clock(when)}.", None


@csrf_exempt
@require_POST
def notification_act(request, token):
    """A notification's button: does it at once, without location, and
    answers in JSON for the service worker."""
    found = notify.read_action(token)
    if found is None or found[1] not in ("on_my_way", "arrived", "departed"):
        return JsonResponse({"message": "That button has expired. Open the job instead."}, status=400)
    job = get_object_or_404(Appointment.objects.select_related("customer", "service_address"), pk=found[0])
    try:
        text, open_url = do(job, found[1], request.user, Recorded.NOTIFICATION)
    except day_of.DayOfError as error:
        return JsonResponse({"message": str(error), "open": job_url(job)})
    return JsonResponse({"message": text, **({"open": open_url} if open_url else {})})


@require_POST
def appointment_day_of(request, pk, act):
    """On my way, Arrived or Completed (stored as departed) from the job
    screen or Today, back to the screen it was tapped on (next)."""
    job = get_object_or_404(Appointment.objects.select_related("customer", "service_address"), pk=pk)
    back = back_to(request, job_url(job))
    latitude, longitude = reading(request) if act != "on_my_way" else (None, None)
    try:
        text, open_url = do(job, act, request.user, Recorded.JOB_SCREEN, latitude, longitude, again=request.POST.get("again") == "yes")
    except day_of.DayOfError as error:
        messages.error(request, str(error))
        return redirect(back)
    messages.success(request, text)
    return redirect(open_url or back)


@require_safe
def appointment_directions(request, pk):
    """Google Maps directions to the job's address, kept out of the push."""
    job = get_object_or_404(Appointment.objects.select_related("service_address"), pk=pk)
    if job.service_address is None:
        messages.error(request, "The job has no address.")
        return redirect(job_url(job))
    return redirect("https://www.google.com/maps/dir/?" + urlencode({"api": 1, "destination": str(job.service_address)}))


class VisitTimesForm(forms.Form):
    arrived_at = forms.DateTimeField(label="Arrived", required=False, widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"))
    departed_at = forms.DateTimeField(label="Completed", required=False, widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"))


def visit_form(job):
    return VisitTimesForm(initial={
        "arrived_at": timezone.localtime(job.arrived_at) if job.arrived_at else None,
        "departed_at": timezone.localtime(job.departed_at) if job.departed_at else None,
    })


@require_POST
def appointment_visit_edit(request, pk):
    """A manager corrects Arrived or Departed; each change is logged."""
    job = get_object_or_404(Appointment, pk=pk)
    if not user_is_manager(request.user):
        messages.error(request, "Only a manager can change the recorded times.")
        return redirect(job_url(job, "times"))
    form = VisitTimesForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Give each time as a date and time, or leave it empty.")
        return redirect(job_url(job, "times"))
    changed = []
    try:
        # Departed first when clearing or moving both earlier, Arrived first otherwise.
        order = ["arrived", "departed"]
        new_departed = form.cleaned_data["departed_at"]
        if job.arrived_at and new_departed and new_departed < job.arrived_at:
            order.reverse()
        for which in order:
            if day_of.edit_time(job, which, form.cleaned_data[f"{which}_at"], request.user):
                changed.append(day_of.WORDS[which])
    except day_of.DayOfError as error:
        messages.error(request, str(error))
        return redirect(job_url(job, "times"))
    messages.success(request, f"Changed {' and '.join(changed)}." if changed else "Nothing changed.")
    return redirect(job_url(job, "times"))


def day_of_context(job, user):
    """What the job screen shows of the day: the leave time, On my way and the times."""
    leave = day_of.leave_at(job)
    return {
        "leave_at": leave,
        "on_my_way_sent": day_of.on_my_way_sent(job),
        "visit_form": visit_form(job),
        "can_edit_times": user_is_manager(user),
    }


# The time-on-site report ---------------------------------------------------


def against_estimate(minutes):
    """ "15 min longer", "1 hour shorter" or "As estimated"."""
    if minutes is None:
        return "No estimate"
    return f"{format_minutes(abs(minutes))} {'longer' if minutes > 0 else 'shorter'}" if minutes else "As estimated"


@require_safe
def time_on_site_report(request):
    """Actual time on site, Arrived to Departed, against the estimate, per
    job and averaged per service and vehicle class, so the pricebook's hours
    can be checked (decision 0062)."""
    jobs = Appointment.objects.filter(
        arrived_at__isnull=False, departed_at__isnull=False, is_test=False,
    ).exclude(status=Appointment.Status.CANCELED).select_related("customer").order_by("-scheduled_start")
    lines = defaultdict(list)
    for line in AppointmentLine.objects.filter(appointment__in=jobs, kind=AppointmentLine.Kind.SERVICE).select_related("service", "vehicle_class").order_by("position", "pk"):
        lines[line.appointment_id].append(line)
    rows, groups = [], defaultdict(list)
    for job in jobs:
        first = (lines.get(job.pk) or [None])[0]
        service = first.service.name if first and first.service else (first.description if first else "No service line")
        vehicle_class = first.vehicle_class.name if first and first.vehicle_class else "No class"
        actual, estimate = job.minutes_on_site, job.time_on_site_minutes
        row = {"job": job, "service": service, "vehicle_class": vehicle_class, "actual": actual, "estimate": estimate,
               "difference": actual - estimate if actual is not None and estimate is not None else None}
        rows.append(row)
        if row["difference"] is not None:
            groups[(service, vehicle_class)].append(row)
    averages = [
        {"service": service, "vehicle_class": vehicle_class, "jobs": len(found),
         "estimate": round(sum(r["estimate"] for r in found) / len(found)),
         "actual": round(sum(r["actual"] for r in found) / len(found)),
         "difference": round(sum(r["difference"] for r in found) / len(found))}
        for (service, vehicle_class), found in sorted(groups.items())
    ]
    for row in [*rows, *averages]:
        row["against"] = against_estimate(row["difference"])
    return render(request, "control/time_on_site.html", {"rows": rows, "averages": averages})
