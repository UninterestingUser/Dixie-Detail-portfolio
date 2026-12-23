"""The Current and Previous switch on a customer's addresses, and the Current
and Retired switch on their vehicles (decision 0168). Each is the record's
own active field, saved the moment it is flipped; the section is then drawn
again, current records first. A switched-off record still on booked jobs
gets a note listing them; the jobs themselves are not changed."""

from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from appointments.models import Appointment
from customers.models import Address
from pricebook.models import PricedLine
from vehicles.models import Vehicle

from .customer_view import customer_part
from .location_views import address_summary


def booked_jobs(**where):
    """The booked jobs, not completed or canceled, matching where, soonest
    first, each with its service."""
    jobs = list(
        Appointment.objects.filter(status=Appointment.Status.BOOKED, **where)
        .prefetch_related("lines").order_by("scheduled_start")
    )
    for job in jobs:
        services = [line.description for line in job.lines.all() if line.kind == PricedLine.Kind.SERVICE]
        job.service_text = services[0] if services else "No service recorded"
    return jobs


def address_rows(customer):
    """The customer's addresses, current ones first, each with its summary
    and, when it is Previous, the booked jobs still there."""
    addresses = list(customer.addresses.select_related("tax_jurisdiction", "verified_by").order_by("-active", "line1"))
    for address in addresses:
        address.summary = address_summary(address)
        address.booked_jobs = [] if address.active else booked_jobs(service_address=address)
    return addresses


def vehicle_rows(customer):
    """The customer's vehicles, current ones first, each Retired one with the
    booked jobs still on it."""
    vehicles = list(customer.vehicles.select_related("vehicle_class", "size_variant").order_by("-active", "make", "model", "year", "color"))
    for vehicle in vehicles:
        vehicle.booked_jobs = [] if vehicle.active else booked_jobs(vehicle=vehicle)
    return vehicles


def flip(record, request, on_word, off_word):
    """Save the switch as posted, with the change in the record's history.
    An unticked checkbox sends nothing, so a missing value is off."""
    active = request.POST.get("active") == "on"
    if record.active != active:
        record.active = active
        record._change_reason = f"Marked {on_word if active else off_word} in the control app"
        record.save()


@require_POST
def address_active(request, pk):
    address = get_object_or_404(Address.objects.select_related("customer"), pk=pk)
    flip(address, request, "Current", "Previous")
    if not request.headers.get("HX-Request"):
        return customer_part(address.customer_id, "details")
    return render(request, "control/_addresses.html", {"customer": address.customer, "addresses": address_rows(address.customer)})


@require_POST
def vehicle_active(request, pk):
    vehicle = get_object_or_404(Vehicle.objects.select_related("customer"), pk=pk)
    flip(vehicle, request, "Current", "Retired")
    if not request.headers.get("HX-Request"):
        return customer_part(vehicle.customer_id, "details")
    return render(request, "control/_vehicles.html", {"customer": vehicle.customer, "vehicles": vehicle_rows(vehicle.customer)})
