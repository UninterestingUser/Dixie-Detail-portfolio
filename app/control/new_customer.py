"""New customer, on the way to a booking (decision 0180): the customer, their
address and the vehicle priced on Price & book, on one form made of the
three existing ones, with their checks. All three are saved together or not
at all, then the booking opens. A mobile number already on a record, a
customer's own or a second contact's, shows that customer to pick instead."""

from django.contrib import messages
from django.db import transaction
from django.http import QueryDict
from django.shortcuts import redirect, render
from django.urls import reverse

from customers.models import Address
from geo import service_area
from geo.verification import VerificationError, parse_location
from staff.authorization import user_is_manager
from vehicles.models import SizeVariant, Vehicle, VehicleClass

from .availability_views import booking_notice, booking_query, one
from .forms import AddressForm, CustomerForm, VehicleForm
from .location_views import address_summary, kept_place, places_context, verify_form
from .search import customers_with_number
from .vehicle_class_part import ClassPart, class_text
from .vehicle_picker import Picker

PARTS = ("year", "make", "model")


class NewCustomerForm(CustomerForm):
    class Meta(CustomerForm.Meta):
        fields = ["first_name", "last_name", "mobile", "email", "company", "source"]


class NewAddressForm(AddressForm):
    """A new customer's address is Current; there is no switch to turn off."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        del self.fields["active"]


class NewVehicleForm(VehicleForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, prefix="vehicle", **kwargs)
        del self.fields["active"]


class CheckedVehicle:
    """The vehicle as priced on Price & book: the year, make and model from
    its search, or typed here when only a class was picked there, and the
    class and size, checked with the catalog as on the vehicle's own screen."""

    def __init__(self, params, user, data=None):
        self.vehicle_class, self.size = one(VehicleClass, params, "vehicle_class"), one(SizeVariant, params, "size_variant")
        self.known = bool(params.get("model"))
        self.vehicle = Vehicle()
        if data is not None and self.known:
            data = data.copy()
            for key in PARTS:
                data[f"vehicle-{key}"] = params.get(key, "")
        self.form = NewVehicleForm(data, instance=self.vehicle)
        values = {key: (data.get(f"vehicle-{key}", "") if data is not None else params.get(key, "")) for key in PARTS}
        picker = Picker(*values.values())
        chosen = {**values, "typed": "" if picker.model else "1", "vehicle_class": getattr(self.vehicle_class, "pk", ""),
                  "size_variant": getattr(self.size, "pk", "")}
        self.part = ClassPart(self.vehicle, user, chosen)
        if self.part.question is not None and self.size is not None:
            # The size was asked, and answered, on Price & book.
            self.part = ClassPart(self.vehicle, user, {**chosen, "size_answer": str(self.size.value)})
        self.words = " · ".join(part for part in (" ".join(values[key] for key in PARTS if values[key]) if self.known else "",
                                                 class_text(self.vehicle_class, self.size)) if part)

    def is_valid(self):
        valid = self.form.is_valid()
        if not self.part.is_valid():
            self.form.add_error(None, "Check the vehicle on Price & book, then try again.")
            return False
        return valid


def address_start(request, params):
    """The address typed or picked on Price & book, to start from."""
    street, zip_code = params.get("street", "").strip(), params.get("zip", "").strip()
    kept = kept_place(request.session, params.get("place_id"), line1=street, zip_code=zip_code)
    if kept is not None:
        return {**{name: kept[name] for name in ("line1", "line2", "city", "state", "zip_code")}, "place_id": params["place_id"]}
    try:
        parse_location(street)
    except VerificationError:
        return {"line1": street, "zip_code": zip_code}
    return {"by_hand": True, "location": street, "zip_code": zip_code}


def new_customer(request):
    """The form for customer-new when a vehicle comes with it from Price & book."""
    request.place_url_name = "check-availability"
    query = booking_query(request.GET)
    params = QueryDict(query)
    data = request.POST if request.method == "POST" else None
    contact = NewCustomerForm(data)
    address = Address(state=service_area.home_state())
    place = NewAddressForm(data, instance=address, can_approve=user_is_manager(request.user), initial=address_start(request, params))
    vehicle = CheckedVehicle(params, request.user, data)
    known = []
    if data is not None:
        valid = contact.is_valid()
        known = customers_with_number(contact.cleaned_data.get("mobile"))
        if known:
            contact.add_error("mobile", "This number is on a record. Pick the customer.")
            valid = False
        # The address is looked up last, once everything else is right.
        if place.is_valid() & vehicle.is_valid() and valid:
            place.save(commit=False)
            address._change_reason = verify_form(request, place, address)
            if not place.errors:
                customer, saved = save(contact, address, vehicle)
                messages.success(request, f"Saved {customer}. {address_summary(address)}.")
                if address.tax_needs_check:
                    messages.warning(request, f"Check the sales tax: {address.tax_note}")
                return redirect(f"{reverse('appointment-new', args=[customer.pk])}?{query}&vehicle={saved.pk}")
    more = ("line2", "notes", "by_hand", "location", "hand_county", "approved_out_of_area")
    return render(request, "control/new_customer.html", {
        "contact": contact, "place": place, "vehicle": vehicle, "customers": known, "book_query": query, "booking": booking_notice(params),
        "contact_more_open": any(contact.errors.get(name) for name in ("company", "source")),
        # A fold never hides a problem, or the location by hand that answers one.
        "place_more_open": bool(place.is_bound and place.errors and (place.non_field_errors() or any(place.errors.get(name) for name in more)))
        or bool(place["by_hand"].value()),
        **places_context(),
    })


@transaction.atomic
def save(contact, address, checked):
    """The three records, or none of them."""
    customer = contact.save()
    address.customer = customer
    address.save()
    vehicle = checked.form.save(commit=False)
    vehicle.customer = customer
    checked.part.apply(vehicle)
    vehicle.save()
    return customer, vehicle
