"""The tab screens that hold other screens (docs/guides/control-app-ui.md):
Admin, with a one-line summary of each setting's current state; Price and
Alerts, which link the screens that move there; and the Alerts badge's count."""

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from appointments.models import Appointment
from billing.models import TaxRate
from customers.models import Address
from geo.models import LocationSettings
from marketing.models import Review
from messaging import outbox
from notifications.models import Subscription
from scheduling.models import OpenWeekday, SchedulingSettings
from staff.authorization import user_is_manager
from staff.models import StaffMember

from core import formats

from . import needs_you
from .models import SignInLockout

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MODES = {"off": "Off", "test": "Test mode", "live": "Live"}


def plural(count, word, words=None):
    return f"{count} {word if count == 1 else (words or word + 's')}"


def open_days(numbers):
    """[1, 2, 3, 4, 5] as "Tue–Sat"; runs of three or more joined by a dash."""
    runs = []
    for number in sorted(numbers):
        if runs and number == runs[-1][-1] + 1:
            runs[-1].append(number)
        else:
            runs.append([number])
    parts = []
    for run in runs:
        if len(run) >= 3:
            parts.append(f"{DAYS[run[0]]}{formats.DASH}{DAYS[run[-1]]}")
        else:
            parts.extend(DAYS[number] for number in run)
    return ", ".join(parts)


def scheduling_summary():
    days = list(OpenWeekday.objects.filter(is_open=True).values_list("weekday", flat=True))
    rules = SchedulingSettings.get()
    opened = f"Open {open_days(days)}" if days else "No open days"
    return f"{opened} · {plural(rules.jobs_per_day, 'job')} a day"


def location_summary():
    place = LocationSettings.get()
    return "Home base set" if place.home is not None else "Home base not set", place.home is None


def sales_tax_summary():
    waiting = TaxRate.objects.filter(approved_at__isnull=True, rejected_at__isnull=True).count()
    flagged = Address.objects.filter(tax_needs_check=True, active=True).count()
    parts = []
    if waiting:
        parts.append(f"{plural(waiting, 'rate')} waiting for approval")
    if flagged:
        parts.append(f"{plural(flagged, 'address', 'addresses')} to check")
    return (" · ".join(parts), True) if parts else ("Up to date", False)


def time_on_site_summary():
    measured = Appointment.objects.filter(arrived_at__isnull=False, departed_at__isnull=False, is_test=False).count()
    return f"{plural(measured, 'job')} measured" if measured else "No job measured yet"


def texts_summary():
    start, end = outbox.quiet_hours()
    return f"{MODES.get(settings.TEXTS_MODE, settings.TEXTS_MODE)} · quiet {formats.short_clock(start)}{formats.DASH}{formats.short_clock(end)}"


def notifications_summary(user):
    devices = Subscription.objects.filter(user=user).count()
    return f"On for {plural(devices, 'device')}" if devices else "Not on for any of your devices"


def reviews_summary():
    shown = Review.objects.filter(shown=True).count()
    return f"{shown} shown on the website" if shown else "None shown on the website"


def staff_summary():
    active = StaffMember.objects.filter(active=True).count()
    return f"{active} active"


def lockouts_summary():
    now = timezone.now()
    active = SignInLockout.objects.filter(cleared_at=None, until__gt=now).count()
    return (f"{active} in force", True) if active else ("None in force", False)


def row(name, url_name, summary, warn=False):
    return {"name": name, "url": reverse(url_name), "summary": summary, "warn": warn}


@require_safe
def admin_home(request):
    """Admin: every setting, grouped, each with a line on its current state."""
    manager = user_is_manager(request.user)
    location, location_warn = location_summary()
    tax, tax_warn = sales_tax_summary()
    lockouts, lockouts_warn = lockouts_summary()
    business = [
        row("Scheduling settings", "scheduling-settings", scheduling_summary()),
        *([row("Location settings", "location-settings", location, location_warn)] if manager else []),
        row("Sales tax", "sales-tax", tax, tax_warn),
        row("Time on site", "time-on-site", time_on_site_summary()),
    ]
    messages = [
        row("Texts", "texts-settings", texts_summary(), settings.TEXTS_MODE == "off"),
        row("Notifications", "notifications", notifications_summary(request.user)),
        *([row("Reviews", "site-reviews", reviews_summary())] if manager else []),
    ]
    money = [row("Payments", "payment-settings", f"Payments live: {'on' if settings.PAYMENTS_LIVE else 'off'}")]
    people = [
        row("Staff", "staff", staff_summary()),
        *([row("Sign-in lockouts", "sign-in-lockouts", lockouts, lockouts_warn)] if manager else []),
    ]
    groups = [
        ("Business", business),
        ("Customers and messages", messages),
        ("Money", money),
        ("People and security", people),
    ]
    return render(request, "control/admin.html", {"groups": groups})


@require_safe
def account(request):
    """The old Account screen's address: Admin now."""
    return redirect("settings")


@require_safe
def price(request):
    """Price: the pricebook, the vehicle catalog and gift cards, until the
    Price tab's own screen is built."""
    return render(request, "control/price.html")


@require_safe
def alerts(request):
    """Alerts: the "needs you" list, and the screens its items open."""
    return render(request, "control/alerts.html", {
        "needs_you": needs_you.summary(request.user), "is_manager": user_is_manager(request.user),
    })


@never_cache
@require_safe
def alerts_count(request):
    """The Alerts tab's badge, asked for on focus and every minute."""
    return JsonResponse({"count": needs_you.count(request.user)})
