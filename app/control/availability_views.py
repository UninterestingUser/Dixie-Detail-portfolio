"""Check availability (decision 0153): the website's booking steps over the
same vehicle catalog and pricing engine, then every day in the booking
window with its open start times, or why it is closed, from the existing
availability check. It shows the check's answers and changes no rule.

A start time opens the booking screen with the job filled in, once the
customer is picked; a manager's Override opens it for any day, with the
time to pick and the outside-the-rules flow of the booking screen."""

import datetime
from dataclasses import replace

from django.http import QueryDict
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.views.decorators.http import require_safe

from appointments import booking
from geo import census, http as geo_http, service_area
from geo.verification import VerificationError, parse_location
from pricebook.models import PricebookVersion, Service
from pricebook.pricing import BookedByQuote, NotPriced, PricingError, price_job
from publicapi import catalog
from publicapi.http import ApiError
from scheduling import availability
from scheduling.models import CONTROL_APP, SchedulingSettings
from staff.authorization import user_is_manager
from vehicles.models import VehicleClass

from core import formats

from .forms import condition_choices
from .vehicle_picker import Picker
from .search import find_customers

# What a booking is filled in from: the job, its day and time, and the
# vehicle as checked, to pick the customer's own vehicle record.
BOOK_KEYS = ("date", "time", "override", "service", "vehicle_class", "size_variant", "condition_level", "add_ons",
             "crew_size", "year", "make", "model")
# "1 person", "2 people": the crew sizes a job can have, the service's
# default preselected.
CREW_CHOICES = [(str(size), "1 person" if size == 1 else f"{size} people") for size, _ in Service._meta.get_field("default_crew_size").choices]


def booking_query(params):
    """The booking keys of params as a query string, and nothing else."""
    pairs = [(key, value) for key in BOOK_KEYS for value in params.getlist(key) if value != ""]
    return urlencode(pairs)


def number(params, key):
    try:
        return int(params.get(key, ""))
    except ValueError:
        return None


def short_reason(day):
    """The one or two words for a day with no open start time: Closed,
    Time off, Too soon, Too far ahead, Booked or Doesn't fit."""
    texts = [reason.text for reason in day.reasons]
    if any(text.startswith("Closed") or text.endswith("is a closed day") for text in texts):
        return "Closed"
    if any(text.startswith("Time Off") for text in texts):
        return "Time off"
    if any(text.startswith("Too soon") for text in texts):
        return "Too soon"
    if any(text.startswith("Past the") for text in texts):
        return "Too far ahead"
    if day.reasons or not day.slots:
        return "Closed"
    rules = [{reason.rule for reason in slot.reasons} for slot in day.closed_slots]
    if any("capacity" in found for found in rules):
        return "Booked"
    # A lead time in hours closes the start times before it, one by one.
    if all(any(reason.text.startswith("Too soon") for reason in slot.reasons) for slot in day.closed_slots):
        return "Too soon"
    if all("time_off" in found for found in rules):
        return "Time off"
    return "Doesn't fit"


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


def find_place(street, zip_code, purpose="the drive between jobs isn't counted"):
    """(latitude, longitude, county) for a typed street and ZIP code, with
    the Census geocoder, or pasted coordinates (county ""); None without a
    street. Raises VerificationError."""
    if not street:
        return None
    try:
        return (*parse_location(street), "")
    except VerificationError:
        pass
    if not zip_code:
        raise VerificationError("Add the ZIP code to find the address.")
    try:
        match = census.geocode(street, "", service_area.home_state(), zip_code)
    except geo_http.FetchError as error:
        raise VerificationError(f"The Census geocoder can't be reached, so {purpose}.") from error
    if match is None:
        raise VerificationError("That address wasn't found. Check the street and ZIP code, or leave it out.")
    return float(match["latitude"]), float(match["longitude"]), match.get("county", "")


def locate(street, zip_code):
    """(latitude, longitude) for a typed street and ZIP code, or pasted
    coordinates; raises VerificationError."""
    found = find_place(street, zip_code)
    return found[:2] if found else None


class Search:
    """The choices so far, each filtering the next, as on the website."""

    def __init__(self, params):
        self.params = params
        self.errors = []
        self.by_class = params.get("by_class") == "1"
        # The year, make and model dropdowns (vehicle_picker.py).
        self.picker = Picker(params.get("year"), params.get("make", ""), params.get("model", ""))
        self.year, self.make, self.model = self.picker.year, self.picker.make, self.picker.model
        self.years, self.makes = self.picker.years, self.picker.makes
        self.models = catalog.models(self.year, self.make)["models"] if self.make else []
        model = next((row for row in self.models if row["name"] == self.model), None)
        if model is None:
            self.model = ""
        self.classes = list(VehicleClass.objects.offered().order_by("sort_order", "name")) if self.by_class else []
        self.asked = None
        self.found = self.vehicle(model)
        self.vehicle_class = self.size_variant = None
        self.question = None
        self.by_quote = False
        if self.found is not None:
            self.question = self.found.question
            if self.found.needs_photo_card:
                self.by_class = True
                self.classes = list(VehicleClass.objects.offered().order_by("sort_order", "name"))
            elif self.found.booked_by_quote:
                self.by_quote = True
            elif self.question is None:
                self.vehicle_class, self.size_variant = self.found.vehicle_class, self.found.size_variant
        self.version = PricebookVersion.current()
        self.services = priced_services(self.vehicle_class, self.size_variant, self.version) if self.vehicle_class else []
        self.service = next((service for service in self.services if service.pk == number(params, "service")), None)
        self.levels, self.level, self.add_ons, self.chosen_add_ons = [], None, [], []
        self.shares = False
        if self.service is not None:
            self.pick_service_details()
        # The crew picked, or None for the service's default.
        self.crew = number(params, "crew_size") if any(params.get("crew_size") == size for size, _ in CREW_CHOICES) else None
        self.point = None
        self.job = None
        self.days = None
        if self.ready:
            self.when_ready()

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
        takes_level = self.version is not None and self.version.takes_condition_level(self.service)
        if takes_level:
            choices, by_quote = condition_choices(self.version)
            self.levels = [(str(level), text, str(level) in by_quote) for level, text in choices]
            # The lowest level, the regular price, until another is picked.
            chosen = self.params.get("condition_level", "")
            if any(level == chosen for level, _, _ in self.levels):
                self.level = int(chosen)
            elif self.levels:
                self.level = int(self.levels[0][0])
        fits = self.version.add_on_ids_for(self.service) if self.version else set()
        self.add_ons = list(Service.objects.filter(pk__in=fits, on_price_list=True).order_by("name"))
        wanted = set(self.params.getlist("add_ons"))
        self.chosen_add_ons = [add_on for add_on in self.add_ons if str(add_on.pk) in wanted]
        self.takes_level = takes_level
        # Any day can take a second job (decision 0158), so the address
        # counts the drive whenever a day already has one.
        self.shares = True

    @property
    def crew_shown(self):
        """The crew size the Crew list shows: the one picked, or the service's default."""
        return str(self.crew or self.service.default_crew_size) if self.service else ""

    @property
    def ready(self):
        """Whether the job is chosen in full, so it can be placed."""
        if self.service is None:
            return False
        return not (getattr(self, "takes_level", False) and self.level is None)

    def when_ready(self):
        self.place()

    def place(self):
        """The job's length from the pricing engine, then every day in the
        booking window from the availability check."""
        today = timezone.localdate()
        inputs = booking.JobInputs(self.service, self.vehicle_class, self.size_variant, self.level,
                                   self.chosen_add_ons, crew_size=self.crew)
        try:
            job = booking.job_to_place(inputs, today)
        except BookedByQuote:
            self.errors.append(f"{self.service} at condition level {self.level} is priced by hand, so it has no set length. "
                               "Book it from the customer's page with the time on site.")
            return
        except PricingError as error:
            self.errors.append(str(error))
            return
        if self.shares:
            try:
                self.point = locate(self.params.get("street", "").strip(), self.params.get("zip", "").strip())
            except VerificationError as error:
                self.errors.append(str(error))
        self.job = replace(job, point=self.point)
        # Every day the control app can book (decision 0172).
        last = SchedulingSettings.get().last_bookable_date(today, CONTROL_APP)
        self.days = availability.open_times(self.job, today, last, channel=CONTROL_APP)

    def query(self, **extra):
        """The booking's query string for a start time or an override."""
        pairs = [("service", self.service.pk), ("vehicle_class", self.vehicle_class.pk)]
        if self.size_variant is not None:
            pairs.append(("size_variant", self.size_variant.pk))
        if self.level is not None:
            pairs.append(("condition_level", self.level))
        pairs += [("add_ons", add_on.pk) for add_on in self.chosen_add_ons]
        if self.crew:
            pairs.append(("crew_size", self.crew))
        if self.year and self.make and self.model:
            pairs += [("year", self.year), ("make", self.make), ("model", self.model)]
        pairs += list(extra.items())
        return urlencode(pairs)

    def rows(self):
        book = reverse("availability-book")
        back = self.params.urlencode()
        rows = []
        for day in self.days or []:
            times = [
                {"label": formats.button_clock(slot.start), "words": formats.clock(slot.start), "url": f"{book}?{self.query(date=day.date.isoformat(), time=f'{slot.local_time:%H:%M}', back=back)}"}
                for slot in day.open_slots
            ]
            rows.append({
                "date": day.date,
                "times": times,
                "reason": None if times else short_reason(day),
                "override": f"{book}?{self.query(date=day.date.isoformat(), override=1, back=back)}",
            })
        return rows

    @property
    def summary(self):
        """The job as checked, in one line."""
        parts = [f"{self.year} {self.make} {self.model}" if self.model else str(self.vehicle_class)]
        service = str(self.service)
        if self.level is not None:
            service += f", level {self.level}"
        parts.append(service)
        parts += [str(add_on) for add_on in self.chosen_add_ons]
        if self.crew:
            parts.append("1 person" if self.crew == 1 else "2 people")
        return " · ".join(parts)


@require_safe
def check_availability(request):
    search = Search(request.GET)
    context = {
        "search": search,
        "rows": search.rows() if search.days is not None else None,
        "is_manager": user_is_manager(request.user),
        "crew_choices": CREW_CHOICES,
    }
    template = "control/_availability.html" if request.headers.get("HX-Request") else "control/check_availability.html"
    return render(request, template, context)


@require_safe
def availability_book(request):
    """Who the job is for, before the booking screen opens filled in."""
    query = booking_query(request.GET)
    search = request.GET.get("q", "")
    found, more = find_customers(search)
    params = QueryDict(query)
    date = params.get("date")
    try:
        day = datetime.date.fromisoformat(date) if date else None
    except ValueError:
        day = None
    when = formats.long_date(day) if day else ""
    if day and params.get("time") and not params.get("override"):
        try:
            when += f", {formats.clock(datetime.time.fromisoformat(params['time']))}"
        except ValueError:
            pass
    context = {"query": search, "customers": found, "more": more, "book_query": query, "when": when,
               "override": bool(params.get("override")), "back_query": request.GET.get("back", "")}
    if request.headers.get("HX-Request"):
        return render(request, "control/_customer_results.html", context)
    return render(request, "control/availability_book.html", context)
