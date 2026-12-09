"""The control app's pages (decision 0046): the shell, and finding, viewing,
adding and editing customers and their vehicles. The schedule and jobs, staff
and pricebook are in their own modules."""

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.db.models import Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.templatetags.static import static
from django.utils.cache import patch_vary_headers
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_safe

from appointments.models import Appointment
from billing import gift_cards
from billing.models import Payment
from customers.models import Consent, Customer
from messaging.models import OptOut
from pricebook.models import PricedLine
from staff.authorization import user_is_manager
from vehicles.classification.lookup import classify
from vehicles.models import Vehicle

from . import consent_views
from .availability_views import booking_query
from .context_processors import brand_colors
from .forms import CustomerForm, VehicleForm, VehicleOverrideForm
from .location_views import address_summary
from .search import find_customers
from .vehicle_picker import Picker


@require_safe
def home(request):
    """The control app opens on today's schedule."""
    return redirect("schedule")


@require_safe
def customers(request):
    """Search by name or phone. htmx asks for just the results as the owner types."""
    query = request.GET.get("q", "")
    found, more = find_customers(query)
    context = {"query": query, "customers": found, "more": more}
    template = "control/_customer_results.html" if request.headers.get("HX-Request") else "control/customers.html"
    response = render(request, template, context)
    # The same address gives a whole page or just the results.
    patch_vary_headers(response, ["HX-Request"])
    return response


SERVICE_KINDS = (PricedLine.Kind.SERVICE, PricedLine.Kind.ADD_ON, PricedLine.Kind.CUSTOM)


def appointment_rows(customer):
    """Every appointment, newest first, with its price and what was paid."""
    appointments = customer.appointments.select_related("vehicle", "service_address").prefetch_related(
        "lines", Prefetch("payments", queryset=Payment.objects.order_by("paid_at"))
    )
    rows = []
    for appointment in appointments:
        total = appointment.total_before_tax
        payments = list(appointment.payments.all())
        paid = sum((payment.amount for payment in payments), Decimal("0.00"))
        lines = list(appointment.lines.all())
        rows.append({
            "appointment": appointment,
            "lines": lines,
            "services": [line.description for line in lines if line.kind in SERVICE_KINDS],
            "total": total,
            "payments": payments,
            "paid": paid,
            "balance": total - paid,
            "is_canceled": appointment.status == Appointment.Status.CANCELED,
        })
    return rows


def with_summaries(addresses):
    """Each address with how it was verified, its tax and its area."""
    addresses = list(addresses)
    for address in addresses:
        address.summary = address_summary(address)
    return addresses


@require_safe
def customer(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    context = {
        "customer": customer,
        "second_contacts": customer.second_contacts.all(),
        "addresses": with_summaries(customer.addresses.select_related("tax_jurisdiction", "verified_by").order_by("-active", "line1")),
        "vehicles": customer.vehicles.select_related("vehicle_class", "size_variant").order_by("-active", "make", "model", "year", "color"),
        # Text consent and its history, and the latest texts (decision 0133).
        "text_consent": customer.has_consent(Consent.Kind.APPOINTMENT),
        "consent_history": list(customer.consents.select_related("recorded_by").order_by("-recorded_at", "-id")),
        "opted_out": OptOut.objects.filter(phone=customer.mobile, active=True).first() if customer.mobile else None,
        "texts": list(customer.messages.order_by("-created_at")[:20]),
        # "Request Google review", managers only (decision 0163).
        "is_manager": user_is_manager(request.user),
        # Cards bought or received (decision 0146).
        "gift_cards": list(gift_cards.for_customer(customer)),
    }
    # The latest appointment-text answer, shown beside the status, and
    # whether a manager may mark it recorded by mistake (decision 0165).
    latest = next((row for row in context["consent_history"] if row.kind == Consent.Kind.APPOINTMENT), None)
    context["latest_consent"] = latest
    context["can_mark_mistake"] = context["is_manager"] and consent_views.can_mark_mistake(latest)
    # Canceled jobs are listed apart, below the appointments (decision 0095).
    rows = appointment_rows(customer)
    context["appointments"] = [row for row in rows if not row["is_canceled"]]
    context["canceled"] = [row for row in rows if row["is_canceled"]]
    return render(request, "control/customer.html", context)


def customer_form(request, pk=None):
    customer = get_object_or_404(Customer, pk=pk) if pk else None
    form = CustomerForm(request.POST or None, instance=customer)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"Saved {saved}.")
        # Added from Check availability: on to the booking, filled in.
        if customer is None and request.GET.get("service"):
            return redirect(f"{reverse('appointment-new', args=[saved.pk])}?{booking_query(request.GET)}")
        return redirect("customer", pk=saved.pk)
    return render(request, "control/customer_form.html", {"form": form, "customer": customer})


def vehicle_form(request, customer_pk=None, pk=None):
    if pk:
        vehicle = get_object_or_404(Vehicle.objects.select_related("customer"), pk=pk)
        customer = vehicle.customer
    else:
        customer = get_object_or_404(Customer, pk=customer_pk)
        vehicle = Vehicle(customer=customer)
    # From the booking screen of Check availability: the vehicle as checked.
    checked = {key: request.GET[key] for key in ("year", "make", "model") if request.GET.get(key)} if not pk else {}
    form = VehicleForm(request.POST or None, instance=vehicle, initial=checked)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"Saved {saved}.")
        if checked and request.GET.get("service"):
            return redirect(f"{reverse('appointment-new', args=[customer.pk])}?{booking_query(request.GET)}&vehicle={saved.pk}")
        return redirect("customer", pk=customer.pk)
    # The year, make and model dropdowns, or the typed boxes for a vehicle
    # the catalog doesn't have (vehicle_picker.py).
    picker = Picker.for_vehicle(form["year"].value(), form["make"].value(), form["model"].value())
    context = {"form": form, "customer": customer, "vehicle": vehicle, "picker": picker}
    if vehicle.pk:
        # The vehicle's own class override, beside what the catalog gives it (decision 0076).
        context.update(
            catalog=classify(vehicle.year, vehicle.make, vehicle.model) if vehicle.year and vehicle.make and vehicle.model else None,
            override_form=VehicleOverrideForm(
                prefix="override",
                initial={"vehicle_class": vehicle.vehicle_class, "size_variant": vehicle.size_variant, "note": vehicle.class_override_note},
            ),
            can_override=user_is_manager(request.user),
        )
    return render(request, "control/vehicle_form.html", context)


# Installing the app (decision 0046). These three are reached before sign-in:
# the browser fetches the manifest and the service worker without the
# session, and the offline page is shown when the server cannot be reached.


@login_not_required
@require_safe
def manifest(request):
    colors = brand_colors()
    data = {
        "id": "/",
        "name": "Dixie Detail Control",
        "short_name": "Dixie Detail",
        "description": "Run Dixie Detail: customers, vehicles and jobs.",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": colors["white"],
        "theme_color": colors["navy"],
        "icons": [
            {"src": static("control/icons/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": static("control/icons/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": static("control/icons/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    return JsonResponse(data, content_type="application/manifest+json")


@login_not_required
@require_safe
@cache_control(no_cache=True)
def service_worker(request):
    # Served from the root so it controls every page.
    return render(request, "control/sw.js", content_type="text/javascript")


@require_safe
def phone_fallback(request):
    """Where a call or text button goes on an Android phone without Quo
    (control.phone_links, decision 0149): it opens the plain tel: or sms:
    link after the "#", which the server never sees."""
    return render(request, "control/phone.html")


@login_not_required
@require_safe
def offline(request):
    return render(request, "control/offline.html")
