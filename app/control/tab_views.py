"""The screens that hold other screens (docs/guides/control-app-ui.md): More,
one line for each setting and list with its current value; Alerts, which
links the lists its items come from; and the Alerts badge's count. The
price is on Price & book (availability_views)."""

from dataclasses import dataclass

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from appointments.models import Appointment, MatchFlag
from billing import gift_cards, payments
from billing.models import TaxRate
from contacts import status as contacts_status
from contacts.models import QuoContact, QuoMatch
from customers.models import Address
from geo.models import LocationSettings
from marketing.models import Review
from messaging import outbox
from notifications.models import Subscription
from pricebook.models import PricebookVersion
from promotions import offers
from publicapi.models import QuoteRequest, SecondVehicleRequest, TimeRequest
from scheduling.models import OpenWeekday, SchedulingSettings
from staff.authorization import user_is_manager
from staff.models import StaffMember

from core import formats

from . import action_items, today_views
from .catalog_views import queue_count
from .consent_views import needing_consent
from .models import SignInLockout
from .templatetags.control import money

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


# Each row's value. A function gives (value, warn, count): a few words, whether
# they are a problem, and the number for the red count, or 0.


def scheduling_summary():
    rules = SchedulingSettings.get()  # First: it adds the launch values, weekdays too, when there are none.
    days = list(OpenWeekday.objects.filter(is_open=True).values_list("weekday", flat=True))
    unit = "hour" if rules.lead_time_unit == rules.LeadUnit.HOURS else "day"
    return f"{open_days(days) if days else 'No open days'} · {rules.lead_time}-{unit} lead", not days, 0


def location_summary():
    home = LocationSettings.get().home
    return ("Home base set", False, 0) if home is not None else ("No home base", True, 0)


def sales_tax_summary():
    waiting = TaxRate.objects.filter(approved_at__isnull=True, rejected_at__isnull=True).count()
    flagged = Address.objects.filter(tax_needs_check=True, active=True).count()
    parts = []
    if waiting:
        parts.append(f"{waiting} to approve")
    if flagged:
        parts.append(f"{flagged} to check")
    return (" · ".join(parts), True, 0) if parts else ("Up to date", False, 0)


def time_on_site_summary():
    measured = Appointment.objects.filter(arrived_at__isnull=False, departed_at__isnull=False, is_test=False).count()
    return plural(measured, "job") if measured else "None", False, 0


def texts_summary():
    return MODES.get(settings.TEXTS_MODE, settings.TEXTS_MODE), settings.TEXTS_MODE == "off", 0


def consent_summary():
    waiting = needing_consent().count()
    return f"{waiting} to ask" if waiting else "None", False, 0


def quo_contacts_summary():
    summary = contacts_status.summary()
    if not summary.on:
        return "Off", False, 0
    if summary.worker_problem:
        return "Not sending", True, 0
    if summary.failed or summary.needs_choice:
        parts = [f"{summary.failed} failed"] if summary.failed else []
        parts += [f"{summary.needs_choice} to choose"] if summary.needs_choice else []
        return " · ".join(parts), True, 0
    return f"{QuoContact.objects.filter(status=QuoContact.Status.IN_QUO).count()} synced", False, 0


def notifications_summary(user):
    devices = Subscription.objects.filter(user=user).count()
    return plural(devices, "device") if devices else "Off", False, 0


def reviews_summary():
    return f"{Review.objects.filter(shown=True).count()} shown", False, 0


def staff_summary():
    return f"{StaffMember.objects.filter(active=True).count()} active", False, 0


def lockouts_summary():
    active = SignInLockout.objects.filter(cleared_at=None, until__gt=timezone.now()).count()
    return (f"{active} in force", True, 0) if active else ("None", False, 0)


def unpaid_summary():
    owed = [amount for _, amount in payments.unpaid_jobs()]
    return (f"{plural(len(owed), 'job')} · {money(sum(owed))}", True, len(owed)) if owed else ("None", False, 0)


def stripe_summary():
    waiting = payments.open_charges().count()
    return f"{waiting} to match" if waiting else "None", False, 0


def gift_cards_summary():
    return f"{money(gift_cards.totals().outstanding)} out", False, 0


def payments_summary():
    return ("Live" if settings.PAYMENTS_LIVE else "Not live"), False, 0


def pricebook_summary():
    current = PricebookVersion.current()
    return f"Version {current.number}" if current else "None in effect", current is None, 0


def promotions_summary():
    running = len({promotion.pk for applies_to in (offers.BOOKINGS, offers.GIFT_CARDS) for promotion in offers.active_at(applies_to=applies_to)})
    return f"{running} active" if running else "None", False, 0


def vehicles_summary():
    waiting = queue_count()
    return f"{waiting} to classify" if waiting else "All classified", False, 0


def requests_summary():
    waiting = (
        QuoteRequest.objects.filter(status__in=[QuoteRequest.Status.NEW, QuoteRequest.Status.REPLIED]).count()
        + TimeRequest.objects.filter(status=TimeRequest.Status.NEW).count()
        + SecondVehicleRequest.objects.filter(status=SecondVehicleRequest.Status.NEW).count()
    )
    return f"{waiting} open" if waiting else "None", False, waiting


def matches_summary():
    jobs = Appointment.objects.filter(pk__in=MatchFlag.objects.filter(resolution="").values("appointment")).count()
    waiting = jobs + QuoMatch.objects.filter(choice="").count()
    return f"{waiting} open" if waiting else "None", False, waiting


NO_VALUE = ("", False, 0)


@dataclass(frozen=True)
class Row:
    """One line of More: its name, icon, value, and the words that find it
    in Find a setting besides its name."""

    name: str
    url: str
    icon: str
    value: str
    warn: bool
    count: int
    keywords: str


def row(name, url_name, icon, summary, keywords):
    return Row(name, reverse(url_name), icon, *summary, keywords)


def more_groups(user):
    """[(heading, rows)]: every setting and list, under the group a person
    would look in. A managers' screen is a row for managers only."""
    manager = user_is_manager(user)
    return [
        ("Money", [
            row("Unpaid", "unpaid-jobs", "receipt", unpaid_summary(), "balance owed owes jobs"),
            row("Stripe payments", "unmatched-payments", "credit_card", stripe_summary(), "unmatched card tap to pay match"),
            row("Gift cards", "gift-cards", "redeem", gift_cards_summary(), "sell code balance void outstanding"),
            row("Sales tax", "sales-tax", "account_balance", sales_tax_summary(), "rates county city jurisdiction approve"),
            row("Payments", "payment-settings", "contactless", payments_summary(), "stripe pay links live unpaid days reminder"),
        ]),
        ("Pricing", [
            row("Price check", "price", "sell", NO_VALUE, "quick price quote cost how much"),
            row("Pricebook", "pricebook", "book", pricebook_summary(), "prices services add-ons hours condition surcharge version draft publish"),
            *([row("Promotions", "promotions", "redeem", promotions_summary(), "sale discount percent dollars off offer")] if manager else []),
            row("Vehicles", "catalog", "directions_car", vehicles_summary(),
                "vehicle catalog classes sizes classify queue rules differences approvals override third row model"),
        ]),
        ("Website", [
            row("Requests", "requests", "inbox", requests_summary(), "website quote offline booking second vehicle photos"),
            row("Matches", "customer-matches", "swap", matches_summary(), "customer returning differences duplicate"),
            *([row("Reviews", "site-reviews", "star", reviews_summary(), "google testimonials website")] if manager else []),
        ]),
        ("Messages", [
            row("Texts", "texts-settings", "sms", texts_summary(),
                "sms messages quiet hours wording templates reminders early reminder advance reminder review request keywords stop help start preparation notes test mode"),
            row("Consent", "customers-consent", "check", consent_summary(), "need text consent permission opt in ask"),
            row("Quo contacts", "quo-contacts", "contacts", quo_contacts_summary(), "contacts in quo sync phone"),
            row("Notifications", "notifications", "notifications", notifications_summary(user), "push devices morning digest alerts phone"),
        ]),
        ("Business", [
            row("Schedule", "scheduling-settings", "tune", scheduling_summary(),
                "booking rules scheduling settings lead time business hours open days closed dates latest start window setup breakdown "
                "gap buffer between jobs drive leave time jobs a day unconfirmed limits"),
            *([row("Locations", "location-settings", "home_pin", location_summary(),
                   "location settings home base service area address lookups google")] if manager else []),
            row("Time on site", "time-on-site", "timer", time_on_site_summary(), "report arrived completed actual estimate"),
        ]),
        ("Team", [
            row("Staff", "staff", "badge", staff_summary(), "people helpers services authorized account start point"),
            *([row("Lockouts", "sign-in-lockouts", "shield", lockouts_summary(), "sign-in failed password locked")] if manager else []),
        ]),
    ]


@require_safe
def more(request):
    """More: every setting and list, grouped, each with its current value."""
    return render(request, "control/more.html", {
        "groups": more_groups(request.user), "member": getattr(request.user, "staff_member", None),
        "opens_on": today_views.opens_on(request), "opens_on_choices": today_views.OPENS_ON.items(),
    })


@require_safe
def account(request):
    """The old Account screen's address: More now."""
    return redirect("settings")


@require_safe
def alerts(request):
    """Alerts: the action items in their groups (action_items), and the
    screens listing each kind, with how many each holds."""
    return render(request, "control/alerts.html", {
        "alerts": action_items.board(request.user),
        "lists": [
            row("Requests", "requests", "inbox", requests_summary(), ""),
            row("Matches", "customer-matches", "swap", matches_summary(), ""),
            row("Unpaid", "unpaid-jobs", "receipt", unpaid_summary(), ""),
            row("Stripe payments", "unmatched-payments", "credit_card", stripe_summary(), ""),
        ],
    })


@never_cache
@require_safe
def alerts_count(request):
    """The badge on the bell and in the sidebar, asked for on focus and every minute."""
    return JsonResponse({"count": action_items.count(request.user)})
