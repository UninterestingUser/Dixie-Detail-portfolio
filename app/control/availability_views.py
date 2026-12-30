"""Price & book (decision 0180, which joined decisions 0153 and 0155): one
screen that answers "how much?" and "when?" on a call.

The choices are the website's, over the same vehicle catalog and pricing
engine. Once a service is picked it shows the price before tax, the time on
site for one and two people, the sales tax once there is an address, and
the open days from the availability check, two weeks at a time. It saves
nothing and changes no rule.

A start time opens the booking screen filled in, once the customer is
picked; opened from a customer, it goes straight to their booking. A
manager's Override opens the booking for any day, with the time to pick. A
class or condition with no set price has no length either, so it goes to
the booking screen, where the price and time are typed."""

import datetime
from dataclasses import replace
from decimal import Decimal

from django.http import QueryDict
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.utils.http import urlencode
from django.views.decorators.http import require_safe

from appointments import booking
from billing.tax import tax_line
from customers.models import Customer
from geo.verification import VerificationError
from pricebook.models import PricebookVersion, Service
from pricebook.pricing import BookedByQuote, NotPriced, PricingError, price_job
from promotions import offers
from publicapi import catalog
from publicapi.http import ApiError
from staff.authorization import user_is_manager
from vehicles.models import SizeVariant, Vehicle, VehicleClass

from core import formats

from .choices import NEW, PARTS, address_on_record, one, ranked, start_address, start_vehicle, vehicle_on_record, vehicles_of, with_id
from .forms import condition_chips
from .job_place import Place, place_for
from .location_views import places_context
from .open_days import day_batch, parse_day
from .search import find_customers
from .service_names import in_order, short_name
from .templatetags.control import money, percent
from .vehicle_picker import Picker

# What a booking is filled in from: the job, its day and time, the vehicle
# as checked, to pick the customer's own vehicle record, and the address
# typed, for a new customer.
BOOK_KEYS = ("date", "time", "override", "service", "vehicle_class", "size_variant", "condition_level", "add_ons",
             "crew_size", "promotion", "year", "make", "model", "street", "zip", "place_id")
# "1 person", "2 people": the crew sizes a job can have, the service's
# default preselected.
CREW_CHOICES = [(str(size), "1 person" if size == 1 else f"{size} people") for size, _ in Service._meta.get_field("default_crew_size").choices]
CUSTOM = "Custom price"


def booking_query(params):
    """The booking keys of params as a query string, and nothing else."""
    pairs = [(key, value) for key in BOOK_KEYS for value in params.getlist(key) if value != ""]
    return urlencode(pairs)


def number(params, key):
    try:
        return int(params.get(key, ""))
    except ValueError:
        return None


def priced_services(vehicle_class, size_variant, version):
    """The services booked as jobs that the pricebook prices for the
    vehicle: the website's choice of services, with the maintenance plans."""
    takes_level = version.condition_service_ids() if version else set()
    services = Service.objects.filter(
        on_price_list=True, kind__in=[Service.Kind.MAIN, Service.Kind.MAINTENANCE_PLAN]
    ).order_by("kind", "name")
    offered = []
    for service in services:
        try:
            price_job(service, vehicle_class, size_variant=size_variant,
                      condition_level=1 if service.pk in takes_level else None, version=version)
        except NotPriced:
            continue
        except PricingError:
            pass
        offered.append(service)
    return offered


def customer_params(params, customer):
    """The choices for a customer: the vehicle and address picked, or the ones
    to start on (choices.py), as the search takes them."""
    params = params.copy()
    vehicle, address = start_vehicle(customer, params), start_address(customer, params)
    drawn = params.get("vehicle_for")
    if drawn is not None and drawn != str(getattr(vehicle, "pk", vehicle)):
        # Another vehicle: the size and class were answered for the last one.
        for key in ("size", "vehicle_class", "by_class", *(PARTS if vehicle == NEW else ())):
            params.pop(key, None)
    params["vehicle"], params["address"] = str(getattr(vehicle, "pk", vehicle)), str(getattr(address, "pk", address))
    if address != NEW:
        params["street"], params["zip"], params["place_id"] = address.line1, address.zip_code, ""
    if vehicle == NEW:
        return params
    for key in PARTS:
        params[key] = str(getattr(vehicle, key) or "")
    params.pop("by_class", None)
    if vehicle.size_variant is not None:
        params["size"] = str(vehicle.size_variant.value)
    alone = QueryDict(mutable=True)
    alone.update({key: params.get(key, "") for key in (*PARTS, "size")})
    search = Search(alone)
    if vehicle.vehicle_class is not None and not as_recorded(search, vehicle):
        # Not in the catalog's lists, or a class of its own: the class on its record.
        params["by_class"], params["vehicle_class"] = "1", str(vehicle.vehicle_class_id)
    elif vehicle.vehicle_class is None and search.found is None:
        # No class on its record or in the catalog: picked here, for the price.
        params["by_class"] = "1"
    return params


def as_recorded(search, vehicle):
    """Whether the catalog gives a customer's vehicle the class and size on its record."""
    found = search.found
    return bool(search.model) and found is not None and found.vehicle_class == vehicle.vehicle_class and (
        found.size_variant == vehicle.size_variant or vehicle.size_variant is None)


class Search:
    """The choices so far, each filtering the next, as on the website, and
    what they come to: the price, and the job to place in the days."""

    def __init__(self, params, customer=None, session=None, again=False):
        self.params, self.customer = params, customer
        self.session, self.again = session if session is not None else {}, again
        self.errors = []
        self.vehicles = vehicles_of(customer) if customer else []
        self.addresses = ranked(customer.addresses) if customer else []
        self.by_class = params.get("by_class") == "1"
        # The year, make and model dropdowns (vehicle_picker.py).
        self.picker = Picker(params.get("year"), params.get("make", ""), params.get("model", ""))
        self.year, self.make, self.model = self.picker.year, self.picker.make, self.picker.model
        self.models = catalog.models(self.year, self.make)["models"] if self.make else []
        model = next((row for row in self.models if row["name"] == self.model), None)
        if self.by_class:
            # A vehicle that isn't in the lists keeps its own words.
            year = params.get("year", "")
            self.year = int(year) if year.isdigit() else None
            self.make, self.model = params.get("make", "").strip(), params.get("model", "").strip()
        elif model is None:
            self.model = ""
        self.classes = self.all_classes() if self.by_class else []
        self.asked = None
        self.found = self.vehicle(model)
        self.vehicle_class = self.size_variant = None
        # A class or a condition with no set price.
        self.custom = False
        if self.found is not None:
            if self.found.needs_photo_card:
                self.by_class = True
                self.classes = self.all_classes()
            elif self.found.booked_by_quote:
                self.custom = True
            elif self.found.question is None:
                self.vehicle_class, self.size_variant = self.found.vehicle_class, self.found.size_variant
        self.version = PricebookVersion.current()
        self.services = in_order(priced_services(self.vehicle_class, self.size_variant, self.version)) if self.vehicle_class else []
        self.service = next((service for service in self.services if service.pk == number(params, "service")), None)
        self.levels, self.level, self.add_ons, self.chosen_add_ons = [], None, [], []
        self.takes_level = False
        if self.service is not None:
            self.pick_service_details()
        # The crew picked, or None for the service's default.
        self.crew = number(params, "crew_size") if any(params.get("crew_size") == size for size, _ in CREW_CHOICES) else None
        # The customer's record picked in each control, or None (choices.py).
        self.own_vehicle = self.own_address = None
        if customer is not None:
            self.own_vehicle = with_id(self.vehicles, params.get("vehicle"))
            self.own_address = with_id(self.addresses, params.get("address"))
        self.place = self.job = self.to_place = self.tax = None
        self.priced = {}
        self.promotion_row = offers.Row()
        self.find_address()
        if self.service is not None and not (self.takes_level and self.level is None):
            self.price()

    @staticmethod
    def all_classes():
        return list(VehicleClass.objects.offered().order_by("sort_order", "name"))

    def vehicle(self, model):
        """The catalog's answer for the vehicle, or None until it is chosen."""
        size = number(self.params, "size")
        if self.by_class:
            chosen = number(self.params, "vehicle_class")
            if not any(vehicle_class.pk == chosen for vehicle_class in self.classes):
                return None
            given = {"photo_card": chosen, "year": self.year, "make": self.make, "model": self.model}
        elif model is not None:
            given = {"year": self.year, "make": self.make, "model": model["name"], "type": model["type"]}
        else:
            return None
        unanswered = catalog.resolve(given)
        self.asked = unanswered.question
        if self.asked is None or size is None:
            return unanswered
        try:
            return catalog.resolve(given, size)
        except ApiError:
            # A size that isn't an answer to the question: ask again.
            return unanswered

    def pick_service_details(self):
        self.takes_level = self.version is not None and self.version.takes_condition_level(self.service)
        if self.takes_level:
            choices, _ = condition_chips(self.version)
            self.levels = [(str(level), text) for level, text in choices]
            # The lowest level, the regular price, until another is picked.
            chosen = self.params.get("condition_level", "")
            if any(level == chosen for level, _ in self.levels):
                self.level = int(chosen)
            elif self.levels:
                self.level = int(self.levels[0][0])
        fits = self.version.add_on_ids_for(self.service) if self.version else set()
        self.add_ons = in_order(Service.objects.filter(pk__in=fits, on_price_list=True))
        wanted = set(self.params.getlist("add_ons"))
        self.chosen_add_ons = [add_on for add_on in self.add_ons if str(add_on.pk) in wanted]

    @property
    def crew_shown(self):
        """The crew size the chips show: the one picked, or the service's default."""
        return str(self.crew or self.service.default_crew_size) if self.service else ""

    def find_address(self):
        """The place typed, picked from Google's suggestions, or on the
        customer's record, looked up once."""
        street, zip_code = self.params.get("street", "").strip(), self.params.get("zip", "").strip()
        if not street:
            return
        if self.own_address is not None:
            # As the booking prices and places it.
            self.place = Place(self.own_address.point, self.own_address)
            return
        try:
            self.place = place_for(self.session, street, zip_code, self.params.get("place_id"), self.again)
        except VerificationError as error:
            self.errors.append(str(error))

    @property
    def adding_vehicle(self):
        """Whether the lists show: with no customer, or for a new vehicle of theirs."""
        return self.own_vehicle is None

    @property
    def adding_address(self):
        return self.own_address is None

    @property
    def asks_class(self):
        """Whether the class is picked here: by class, for a vehicle with none on its record."""
        return self.by_class and (self.own_vehicle is None or self.own_vehicle.vehicle_class is None)

    @property
    def asks_size(self):
        """Whether the size question shows: not for a vehicle with its size on record."""
        return self.asked is not None and (self.own_vehicle is None or self.own_vehicle.size_variant is None)

    @property
    def kept(self):
        """The service and its choices, kept while the vehicle isn't picked yet."""
        return [(key, value) for key in ("service", "condition_level", "add_ons", "crew_size") for value in self.params.getlist(key) if value]

    @property
    def vehicle_matches(self):
        """Their current vehicles the new one could be."""
        return vehicle_on_record(self.customer, self.year, self.make, self.model) if self.customer and self.adding_vehicle and self.model else []

    @property
    def address_matches(self):
        if not self.customer or not self.adding_address or self.place is None:
            return []
        found = address_on_record(self.customer, self.place.address)
        return [found] if found else []

    def price(self):
        """The price in effect today, from the pricing engine, as the
        website's quote gives it, for the service's own crew and for one and
        two people; then the job as the availability check places it."""
        today = timezone.localdate()
        inputs = booking.JobInputs(self.service, self.vehicle_class, self.size_variant, self.level, self.chosen_add_ons, crew_size=self.crew,
                                   customer=self.customer, vehicle=self.own_vehicle or (Vehicle(customer=self.customer) if self.customer else None))
        # With the customer's own pricing and the promotion, as the booking takes them.
        try:
            self.promotion_row = inputs.pick_promotions(today, self.params.get("promotion", ""), self.params.get("promotion_auto", ""))
            for crew in (None, 1, 2):
                self.priced[crew] = inputs.priced(today, crew_size=crew)
            self.to_place = replace(booking.job_to_place(inputs, today), point=self.place.point if self.place else None)
        except BookedByQuote:
            self.custom, self.priced = True, {}
            return
        except PricingError as error:
            self.errors.append(str(error))
            self.priced = {}
            return
        self.job = self.priced[None]
        if self.place is not None:
            self.tax = tax_line(self.place.address, self.job.total_before_tax, today)

    @property
    def one_person(self):
        return self.priced[1].time_on_site.total_minutes

    @property
    def two_people(self):
        return self.priced[2].time_on_site.total_minutes

    @property
    def total_with_tax(self):
        return self.job.total_before_tax + self.tax.sales_tax if self.tax else None

    @property
    def place_words(self):
        """The county and the tax rate of the address: "Bradley County · 9.75% tax"."""
        if self.place is None:
            return ""
        tax = self.tax or tax_line(self.place.address, Decimal("0"), timezone.localdate())
        county = self.place.address.county or getattr(tax.jurisdiction, "county", "")
        return " · ".join(part for part in (f"{county} County" if county else "", f"{percent(tax.rate)}% tax" if tax.jurisdiction else "") if part)

    @property
    def address_open(self):
        """Whether the address fold is open: while one is being typed."""
        return any(self.params.get(key, "").strip() for key in ("street", "zip"))

    # Where the screen goes next.

    def pairs(self):
        """The choices as the booking is filled in from them."""
        vehicle_class = self.vehicle_class or (self.found.vehicle_class if self.custom else None)
        size = self.size_variant or (self.found.size_variant if self.custom else None)
        level = self.level
        if self.custom and self.service is None:
            # A class with no set price takes the condition priced by hand,
            # which has the boxes for the price and the time.
            level = next((level for level, _ in self.by_hand_levels()), None)
        pairs = [("service", self.service.pk if self.service else ""), ("vehicle_class", vehicle_class.pk), ("size_variant", size.pk if size else ""),
                 ("condition_level", level or "")]
        pairs += [("add_ons", add_on.pk) for add_on in self.chosen_add_ons]
        pairs += [("crew_size", self.crew or "")]
        if self.promotion_row.by_hand:
            pairs += [("promotion", self.promotion_row.value)]
        if self.make and self.model:
            pairs += [("year", self.year or ""), ("make", self.make), ("model", self.model)]
        return pairs

    def by_hand_levels(self):
        choices, by_quote = condition_chips(self.version)
        return [(level, text) for level, text in choices if str(level) in by_quote]

    def booking_url(self, **extra):
        """The booking screen filled in: the customer's, or by way of picking one."""
        pairs = self.pairs() + list(extra.items())
        if self.customer is not None:
            pairs += [("vehicle", self.own_vehicle.pk if self.own_vehicle else NEW), ("address", self.own_address.pk if self.own_address else NEW)]
            if self.adding_address:
                pairs += [(key, self.params.get(key, "")) for key in ("street", "zip", "place_id")]
            where = reverse("appointment-new", args=[self.customer.pk])
        else:
            pairs += [(key, self.params.get(key, "")) for key in ("street", "zip", "place_id")] + [("back", self.params.urlencode())]
            where = reverse("availability-book")
        return f"{where}?{urlencode([(key, value) for key, value in pairs if value != ''])}"

    def days(self, first):
        """(rows, the day the next batch starts or None) from first."""
        rows, later = day_batch(self.to_place, first)
        for row in rows:
            row["override"] = self.booking_url(date=row["key"], override=1)
            for time in row["times"]:
                time["url"] = self.booking_url(date=row["key"], time=time["value"].split("T")[1])
        return rows, later


@require_safe
def check_availability(request):
    """Price & book. htmx asks for the whole form again as a choice changes,
    and for later days (after) as the list scrolls."""
    pk = request.GET.get("customer", "")
    customer = Customer.objects.filter(pk=pk).first() if pk.isdigit() else None
    params = customer_params(request.GET, customer) if customer else request.GET.copy()
    after = parse_day(params.get("after"))
    params.pop("after", None)
    partial = bool(request.headers.get("HX-Request"))
    more = partial and after is not None
    search = Search(params, customer, request.session, again=more)
    context = {"search": search, "crew_choices": CREW_CHOICES, "is_manager": user_is_manager(request.user), "in_book": True}
    if search.to_place is not None:
        rows, later = search.days(after if more else timezone.localdate())
        context.update(rows=rows, later=later, more_url=f"{reverse('check-availability')}?{params.urlencode()}&after=")
    context.update(places_context())
    whole = "control/_price_book.html" if partial else "control/check_availability.html"
    response = render(request, "control/_open_days.html" if more else whole, context)
    patch_vary_headers(response, ["HX-Request"])
    return response


def job_words(params):
    """The job being booked, from its booking keys: "Full Detail · 2021
    Toyota Highlander · $310.00", priced again here, never from the address."""
    service, vehicle_class = one(Service, params, "service"), one(VehicleClass, params, "vehicle_class")
    name = " ".join(params.get(key, "") for key in ("year", "make", "model")).strip()
    parts = [short_name(service) if service else "", name or str(vehicle_class or "")]
    if vehicle_class is not None:
        try:
            if service is None:
                parts.append(CUSTOM)
            else:
                inputs = booking.JobInputs(service, vehicle_class, one(SizeVariant, params, "size_variant"), number(params, "condition_level"),
                                           list(Service.objects.filter(pk__in=[pk for pk in params.getlist("add_ons") if pk.isdigit()])))
                inputs.pick_promotions(timezone.localdate(), params.get("promotion", ""))
                parts.append(money(inputs.priced(timezone.localdate()).total_before_tax))
        except BookedByQuote:
            parts.append(CUSTOM)
        except PricingError:
            pass
    return " · ".join(part for part in parts if part)


def booking_notice(params):
    """What is being booked, for the top of the customer step and New
    customer: {when, override, job}."""
    day = parse_day(params.get("date"))
    when = formats.list_date(day) if day else ""
    override = bool(params.get("override"))
    if day and params.get("time") and not override:
        try:
            when += f", {formats.clock(datetime.time.fromisoformat(params['time']))}"
        except ValueError:
            pass
    return {"when": when, "override": override, "job": job_words(params)}


@require_safe
def availability_book(request):
    """Who the job is for, before the booking screen opens filled in."""
    query = booking_query(request.GET)
    search = request.GET.get("q", "")
    found, more = find_customers(search)
    context = {"query": search, "customers": found, "more": more, "book_query": query, "back_query": request.GET.get("back", "")}
    if request.headers.get("HX-Request"):
        return render(request, "control/_customer_results.html", context)
    return render(request, "control/availability_book.html", {**context, "booking": booking_notice(QueryDict(query))})
