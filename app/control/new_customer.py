"""New customer (decisions 0180 and 0198): the customer, their address and
their vehicle on one form, with the checks of the three screens it is made
from. All three are saved together or not at all.

It opens from the Customers tab, and from Price & book with the vehicle priced
there; then the booking opens next. A mobile number already on a record, a
customer's own or a second contact's, shows that customer to pick instead."""

from django.contrib import messages
from django.db import transaction
from django.http import QueryDict
from django.shortcuts import redirect, render
from django.urls import reverse

from .availability_views import booking_notice, booking_query
from .choices import NewVehicle, new_address_form
from .forms import CustomerForm
from .location_views import more_open, places_context, say_address, verify_form
from .search import customers_with_number


def new_customer(request):
    # On the way to a booking, the vehicle comes from Price & book.
    query = booking_query(request.GET) if request.GET.get("vehicle_class") else ""
    params = QueryDict(query)
    if query:
        request.place_url_name = "check-availability"
    data = request.POST if request.method == "POST" else None
    refresh = data is not None and data.get("part") == "1"
    vehicle = NewVehicle(request.user, data=data, params=params, fixed=bool(params.get("model")), refresh=refresh)
    if refresh:
        # The lists, the class and the size, drawn again after a change (htmx).
        return render(request, "control/_vehicle_class_part.html", {"part": vehicle.part, "vehicle": vehicle.vehicle})
    contact = CustomerForm(data)
    place = new_address_form(request, data=data, params=params)
    known = []
    if data is not None:
        valid = contact.is_valid()
        known = customers_with_number(contact.cleaned_data.get("mobile"))
        if known:
            contact.add_error("mobile", "This number is on a record. Pick the customer.")
            valid = False
        # The address is looked up last, once everything else is right.
        if place.is_valid() & vehicle.is_valid() and valid:
            address = place.save(commit=False)
            address._change_reason = verify_form(request, place, address)
            if not place.errors:
                customer = save(contact, address, vehicle)
                messages.success(request, f"Saved {customer}.")
                say_address(request, address)
                if query:
                    return redirect(f"{reverse('appointment-new', args=[customer.pk])}?{query}&vehicle={vehicle.vehicle.pk}")
                return redirect("customer", pk=customer.pk)
    return render(request, "control/new_customer.html", {
        "contact": contact, "place": place, "new": vehicle, "customers": known, "book_query": query,
        "booking": booking_notice(params) if query else None,
        "contact_more_open": any(contact.errors.get(name) for name in ("company", "source", "notes")),
        "more_open": more_open(place),
        **places_context(),
    })


@transaction.atomic
def save(contact, address, new):
    """The three records, or none of them."""
    customer = contact.save()
    address.customer = customer
    address.save()
    new.build().customer = customer
    new.save()
    return customer
