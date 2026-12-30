"""The vehicle and the address of a job: the two controls Price & book, the
booking and Edit job share (decision 0198).

Each is a menu of the customer's current records, starting on the one with the
most completed jobs, with "Add new vehicle" or "Add new address" under it, which
puts the boxes of a new one in the menu's place. A new one is saved with the
job, never before it. If it matches a current record, that one is offered.

The form sends vehicle and address as a record's id or NEW. vehicle_for and
address_for say what the control was drawn for: when they differ from what is
picked, the control is drawn again, and the class and size follow the vehicle.
New customer uses the same boxes, with no menu."""

from django.db.models import Count, F, Max, Q

from appointments.models import Appointment
from customers.matching import color_key, same_address, street_key, vehicle_matches
from customers.models import Address
from geo import service_area
from geo.verification import VerificationError, parse_location
from staff.authorization import user_is_manager
from vehicles.classification import owner
from vehicles.models import SizeVariant, Vehicle, VehicleClass

from .forms import AddressForm, VehicleForm
from .job_place import city_found, place_for
from .location_views import kept_place, more_open, verify_form
from .vehicle_class_part import ClassPart, class_text
from .vehicle_picker import Picker

NEW = "new"
PARTS = ("year", "make", "model")


def ranked(records, keep=None):
    """A customer's current vehicles or addresses, the one to start on first:
    the most completed jobs, then the latest of them, then the newest record.
    keep is the id of a job's own, listed even when it is no longer current."""
    done = Q(appointments__status=Appointment.Status.COMPLETED)
    return list(records.filter(Q(active=True) | Q(pk=keep)).annotate(
        jobs_done=Count("appointments", filter=done), last_done=Max("appointments__scheduled_start", filter=done),
    ).order_by("-jobs_done", F("last_done").desc(nulls_last=True), "-pk"))


def vehicles_of(customer, keep=None):
    return ranked(customer.vehicles.select_related("vehicle_class", "size_variant"), keep)


def with_id(records, value):
    return next((record for record in records if str(record.pk) == str(value or "")), None)


# Where the controls start.


def vehicle_on_record(customer, year, make, model, color=""):
    """The current vehicles a new one could be. Two with different colors are
    two vehicles (decision 0067)."""
    found = vehicle_matches(customer, {"year": int(year) if str(year or "").isdigit() else None, "make": make, "model": model})
    return [vehicle for vehicle in found
            if not (color_key(color) and color_key(vehicle.color) and color_key(color) != color_key(vehicle.color))]


def start_vehicle(customer, params):
    """The vehicle a screen opens with: the one asked for, the current one the
    price was checked for, NEW for one not on record, or the usual one."""
    vehicles = vehicles_of(customer)
    sent = params.get("vehicle", "")
    if sent == NEW or not vehicles:
        return NEW
    if (named := with_id(vehicles, sent)) is not None:
        return named
    year, make, model = (params.get(key, "").strip() for key in PARTS)
    if make and model:
        same = {vehicle.pk for vehicle in vehicle_on_record(customer, year, make, model)}
        return next((vehicle for vehicle in vehicles if vehicle.pk in same), NEW)
    if year or make or params.get("by_class") == "1":
        return NEW
    if params.get("vehicle_class", "").isdigit():
        # A price checked for a class alone.
        size = params.get("size_variant", "")
        return next((vehicle for vehicle in vehicles if str(vehicle.vehicle_class_id) == params["vehicle_class"]
                     and str(vehicle.size_variant_id or "") in (size, "")), NEW)
    return vehicles[0]


def address_on_record(customer, address):
    """The current address a new one is, or None. Two units are two addresses."""
    current = customer.addresses.filter(active=True).order_by("pk")
    return next((own for own in current if same_address(own, address) and street_key(own.line2) == street_key(address.line2)), None)


def start_address(customer, params):
    """The address a screen opens with, as start_vehicle."""
    addresses = ranked(customer.addresses)
    sent = params.get("address", "")
    if sent == NEW or not addresses:
        return NEW
    if (named := with_id(addresses, sent)) is not None:
        return named
    street, zip_code = params.get("street", "").strip(), params.get("zip", "").strip()
    if street:
        return next((address for address in addresses if street_key(address.line1) == street_key(street) and address.zip_code[:5] == zip_code[:5]), NEW)
    return addresses[0]


# A new vehicle.


class NewVehicleForm(VehicleForm):
    """A new vehicle's details. Year, make and model are the shared lists'
    fields; the rest start with "vehicle-", because the forms they sit in
    have notes of their own."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        del self.fields["active"]

    def add_prefix(self, field_name):
        return field_name if field_name in PARTS else f"vehicle-{field_name}"

    def clean(self):
        cleaned = super().clean()
        if not self.errors and not all(cleaned.get(name) for name in PARTS):
            self.add_error("year", "Pick the year, make and model.")
        return cleaned


def one(model, params, key):
    value = str(params.get(key, ""))
    return model.objects.filter(pk=value).first() if value.isdigit() else None


class NewVehicle:
    """The boxes of a vehicle not on record: the lists, or typed, with the class
    and size as on a vehicle's own screen, and its color.

    data is the posted form. params is a price check to start from; with fixed,
    its year, make, model and class stay as checked. refresh draws the boxes
    again without checking them."""

    def __init__(self, user, customer=None, data=None, params=None, fixed=False, refresh=False):
        self.user, self.fixed = user, fixed
        self.vehicle = Vehicle(customer=customer) if customer is not None else Vehicle()
        self.vehicle_class, self.size = (one(VehicleClass, params, "vehicle_class"), one(SizeVariant, params, "size_variant")) if params else (None, None)
        if data is not None and fixed:
            data = data.copy()
            for key in PARTS:
                data[key] = params.get(key, "")
        self.values = data if data is not None else params or {}
        checked = params is not None and any(params.get(key) for key in (*PARTS, "vehicle_class"))
        if checked and (fixed or data is None):
            self.part = self.as_checked(params)
        else:
            self.part = ClassPart(self.vehicle, user, data, refresh=refresh)
        if refresh or data is None:
            self.form = NewVehicleForm(initial={key: self.values.get(f"vehicle-{key}", "") for key in ("color", "notes")}, instance=self.vehicle)
        else:
            self.form = NewVehicleForm(data, instance=self.vehicle)

    def as_checked(self, params):
        """The class part as the price check answered it."""
        values = {key: params.get(key, "") for key in PARTS}
        chosen = {**values, "typed": "" if Picker(*values.values()).model else "1", "vehicle_class": getattr(self.vehicle_class, "pk", ""),
                  "size_variant": getattr(self.size, "pk", "")}
        part = ClassPart(self.vehicle, self.user, chosen)
        if part.question is not None and self.size is not None:
            # The size was asked, and answered, on Price & book.
            part = ClassPart(self.vehicle, self.user, {**chosen, "size_answer": str(self.size.value)})
        return part

    @property
    def words(self):
        """The vehicle as checked: "2019 Toyota RAV4 · Medium, two rows"."""
        name = " ".join(self.values.get(key, "") for key in PARTS if self.values.get(key))
        return " · ".join(part for part in (name, class_text(self.vehicle_class, self.size)) if part)

    @property
    def class_and_size(self):
        """The ids of the class and size picked so far, or ""."""
        part = self.part
        if part.manual or part.own_class:
            found = (part.form["vehicle_class"].value(), part.form["size_variant"].value())
        else:
            found = (part.base_class, part.chosen_size())
        return tuple(str(getattr(value, "pk", value) or "") for value in found)

    @property
    def key(self):
        """What the boxes were drawn for (see the module's note)."""
        return "|".join((NEW, self.part.key, str(self.values.get("size_answer", "")), str(self.values.get("own_class", ""))))

    def draft(self):
        """The vehicle as picked so far, not checked and not saved."""
        picker = self.part.picker
        color = self.values.get("vehicle-color", "")
        return Vehicle(customer=self.vehicle.customer if self.vehicle.customer_id else None, year=picker.year, make=picker.make, model=picker.model, color=color)

    def is_valid(self):
        valid = self.form.is_valid()
        if not self.part.is_valid():
            if self.fixed:
                self.form.add_error(None, "Check the vehicle on Price & book, then try again.")
            return False
        return valid

    def build(self):
        """The checked vehicle, not saved."""
        self.vehicle = self.form.save(commit=False)
        self.part.apply(self.vehicle)
        return self.vehicle

    def save(self):
        """Save the built vehicle, with a manager's own class for it."""
        self.vehicle.save()
        if self.part.override == "set":
            owner.override_vehicle(self.vehicle, self.user, self.part.vehicle_class, self.part.size_variant, self.part.note)


class VehicleChoice:
    """The vehicle control of a booking. start is a Vehicle, an id, NEW or None;
    keep the id of the job's own vehicle."""

    def __init__(self, customer, user, data=None, start=None, params=None, keep=None, refresh=False):
        self.customer, self.data = customer, data
        self.vehicles = vehicles_of(customer, keep)
        sent = data.get("vehicle", "") if data is not None else getattr(start, "pk", start)
        self.adding = sent == NEW
        self.picked = with_id(self.vehicles, sent)
        self.new = NewVehicle(user, customer, data, params, refresh=refresh) if self.adding else None
        self.draft = self.new.draft() if self.adding else None
        self.key = self.new.key if self.adding else str(sent or "")
        drawn = data.get("vehicle_for") if data is not None else None
        self.redraw = drawn is not None and drawn != self.key
        self.different = bool(data is not None and data.get("vehicle_another"))

    @property
    def shown(self):
        """The vehicle picked, on record or not, once it has a name."""
        return self.draft if self.adding and self.draft.model else self.picked

    @property
    def matches(self):
        if not (self.adding and self.draft.make and self.draft.model):
            return []
        return vehicle_on_record(self.customer, self.draft.year, self.draft.make, self.draft.model, self.draft.color)

    def class_and_size(self):
        """The class and size to price with, when they come from the vehicle
        and not from the form: a new one, or another one just picked."""
        if self.adding:
            return self.new.class_and_size
        if self.redraw and self.picked is not None:
            return str(self.picked.vehicle_class_id or ""), str(self.picked.size_variant_id or "")
        return None

    def check(self):
        """(the new vehicle, not saved, or None, and what is wrong)."""
        if not self.new.is_valid():
            return None, "Check the new vehicle."
        if self.matches and not self.different:
            return None, "Already on record. Use it, or say it's a different vehicle."
        return self.new.build(), ""


# A new address.


class NewAddressForm(AddressForm):
    """A new address is Current; there is no switch to turn off."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, prefix="address", **kwargs)
        del self.fields["active"]


def address_boxes(session, params):
    """The address typed or picked on Price & book, to start from."""
    street, zip_code = params.get("street", "").strip(), params.get("zip", "").strip()
    kept = kept_place(session, params.get("place_id"), line1=street, zip_code=zip_code)
    if kept is not None:
        return {**{name: kept[name] for name in ("line1", "line2", "city", "state", "zip_code")}, "place_id": params["place_id"]}
    try:
        parse_location(street)
    except VerificationError:
        return {"line1": street, "zip_code": zip_code, "city": city_found(session, street, zip_code)}
    return {"by_hand": True, "location": street, "zip_code": zip_code}


def new_address_form(request, customer=None, data=None, params=None):
    address = Address(state=service_area.home_state()) if customer is None else Address(customer=customer, state=service_area.home_state())
    return NewAddressForm(data, instance=address, can_approve=user_is_manager(request.user), initial=address_boxes(request.session, params or {}))


class AddressChoice:
    """The address control of a booking, as VehicleChoice."""

    def __init__(self, customer, request, data=None, start=None, params=None, keep=None):
        self.customer, self.request, self.data = customer, request, data
        self.addresses = ranked(customer.addresses, keep)
        sent = data.get("address", "") if data is not None else getattr(start, "pk", start)
        self.adding = sent == NEW
        self.picked = with_id(self.addresses, sent)
        self.key = str(sent or "")
        drawn = data.get("address_for") if data is not None else None
        self.redraw = drawn is not None and drawn != self.key
        # Boxes just opened have nothing to check yet.
        typed = data if data is not None and "address-line1" in data else None
        self.form = new_address_form(request, customer, typed, params) if self.adding else None
        self.note = ""

    def said(self, name):
        return str(self.form[name].value() or "").strip()

    @property
    def is_blank(self):
        return not any(self.said(name) for name in ("line1", "city", "zip_code", "location"))

    @property
    def more_open(self):
        return more_open(self.form)

    @property
    def matches(self):
        if not self.adding or not self.said("line1"):
            return []
        typed = Address(**{name: self.said(name) for name in ("line1", "line2", "zip_code")}, google_place_id=self.said("place_id"))
        found = address_on_record(self.customer, typed)
        return [found] if found else []

    def draft(self):
        """The new address placed for the live price: its point and county, not
        verified and not saved. None until it can be found."""
        if self.said("by_hand") == "True" or self.said("by_hand") == "on":
            try:
                latitude, longitude = parse_location(self.said("location"))
            except VerificationError:
                return None
            return Address(customer=self.customer, line1=self.said("line1"), state=self.said("state").upper(), county=self.said("hand_county"),
                           zip_code=self.said("zip_code"), latitude=latitude, longitude=longitude)
        if not (self.said("line1") and self.said("zip_code")):
            return None
        try:
            place = place_for(self.request.session, self.said("line1"), self.said("zip_code"), self.said("place_id"),
                              again=True, city=self.said("city"), state=self.said("state").upper())
        except VerificationError as error:
            self.note = str(error)
            return None
        place.address.customer = self.customer
        return place.address

    def check(self):
        """(the new address, not looked up and not saved, or None, and what is
        wrong). A customer with no address can be booked without one."""
        if self.is_blank and not self.addresses:
            return None, ""
        if not self.form.is_valid():
            return None, "Check the new address."
        if self.matches:
            return None, "Already on record. Use it."
        return self.form.save(commit=False), ""

    def verify(self, address):
        """Look the checked address up, as its own screen does. What is wrong,
        or ""."""
        address._change_reason = verify_form(self.request, self.form, address)
        if self.form.errors:
            return "Check the new address."
        return "Already on record. Use it." if address_on_record(self.customer, address) else ""
