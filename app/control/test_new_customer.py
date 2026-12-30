"""Booking for a customer (decision 0180): Price & book opened from a
customer, the customer step with each one's city, and New customer, which
saves the customer, address and vehicle together or not at all. Every name,
address and number is made up."""

import re
from decimal import Decimal
from html import unescape
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from appointments import booking
from appointments.models import Appointment
from billing.tax import tax_line_for_appointment
from customers.models import Address, Customer, SecondContact
from geo.fixtures import FakeServices, import_fixture_rates
from geo.google import quota_day
from geo.models import ApiUsage, LocationSettings
from pricebook.models import CustomerPriceRule
from vehicles.models import Vehicle, VehicleClass

from core import formats

from .fixtures import NEW_VEHICLE, chips, local, open_day, picked
from .search import find_customers
from .test_availability import AvailabilityTestCase

PICKED = "ChIJmadeUpCleveland0001"


class BookJobTests(AvailabilityTestCase):
    """Price & book opened from a customer."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        import_fixture_rates()

    def open(self, **params):
        return self.client.get(reverse("check-availability"), {"customer": self.customer.pk, **params})

    def test_the_customer_page_has_book_job_and_blank_booking(self):
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, f'<a class="button primary" href="{reverse("check-availability")}?customer={self.customer.pk}">', count=2)
        self.assertContains(page, f'<a href="{reverse("appointment-new", args=[self.customer.pk])}">Blank booking</a>')

    def test_with_no_completed_job_it_starts_with_the_newest_current_ones(self):
        Vehicle.objects.create(customer=self.customer, year=2019, make="Toyota", model="Highlander", active=False)
        newest = Address.objects.create(customer=self.customer, line1="7 Newer Way", city="Etowah", state="TN", zip_code="37331", county="McMinn",
                                        latitude=Decimal("35.32"), longitude=Decimal("-84.52"))
        Address.objects.create(customer=self.customer, line1="9 Former Pl", city="Athens", state="TN", zip_code="37303", active=False)
        with FakeServices().patch() as asked:
            page = self.open()
        self.assertEqual(asked.call_count, 0)
        search = page.context["search"]
        self.assertEqual((search.year, search.make, search.model, search.size_variant), (2019, "Toyota", "RAV4", self.two_rows))
        self.assertEqual((search.own_vehicle, search.place.address, search.place.point), (self.vehicle, newest, newest.point))
        self.assertContains(page, f'<input type="hidden" name="customer" value="{self.customer.pk}">')

    def test_a_time_goes_straight_to_the_booking(self):
        day = open_day(7)
        page = self.open(year=2019, make="Toyota", model="RAV4", service=self.full_detail.pk, street=self.address.line1, zip=self.address.zip_code)
        row = self.row(page, day)
        link = unescape(re.search(r'<a class="slot available" href="([^"]+)" aria-label="[^"]*8:00 AM"', row).group(1))
        self.assertEqual(urlsplit(link).path, reverse("appointment-new", args=[self.customer.pk]))
        form = self.client.get(link).context["form"]
        self.assertEqual((form.initial["vehicle"], form.initial["address"], form.initial["date"], form.initial["service"]),
                         (self.vehicle, self.address, day, self.full_detail.pk))
        self.assertIn(f"customer={self.customer.pk}", re.search(r'class="day-more" hx-get="([^"]+)"', page.content.decode()).group(1))

    def test_a_vehicle_with_a_class_of_its_own_keeps_it(self):
        large = VehicleClass.objects.get(name="Large")
        lifted = Vehicle.objects.create(customer=self.customer, year=2019, make="Toyota", model="RAV4", color="red", vehicle_class=large,
                                        size_variant=large.size_variants.filter(active=True).last())
        search = self.open(service=self.full_detail.pk).context["search"]
        self.assertEqual((search.vehicle_class, search.size_variant, search.own_vehicle), (large, lifted.size_variant, lifted))
        self.assertIn(f"vehicle={lifted.pk}", search.booking_url())

    def test_a_vehicle_not_in_the_catalog_uses_the_class_on_its_record(self):
        old = Vehicle.objects.create(customer=self.customer, year=1979, make="Ford", model="Bronco", vehicle_class=self.crossover, size_variant=self.two_rows)
        search = self.open(service=self.full_detail.pk).context["search"]
        self.assertEqual((search.vehicle_class, search.model, search.own_vehicle), (self.crossover, "Bronco", old))

    def test_the_price_is_what_their_booking_comes_to(self):
        rule = CustomerPriceRule.objects.create(customer=self.customer, name="Friends & Family", kind=CustomerPriceRule.Kind.PERCENT_OFF, value=Decimal("10"))
        rule.services.set([self.full_detail])
        search = self.open(service=self.full_detail.pk).context["search"]
        job = booking.book(self.customer, self.vehicle, local(open_day(7)), booking.JobInputs(
            self.full_detail, self.crossover, self.two_rows, 1, customer=self.customer, vehicle=self.vehicle), address=self.address)
        self.assertEqual(search.job.total_before_tax, job.total_before_tax)
        self.assertEqual(search.tax.sales_tax, tax_line_for_appointment(job).sales_tax)
        self.assertLess(search.job.total_before_tax, self.search().context["search"].job.total_before_tax)

    def test_no_such_customer_is_the_plain_screen(self):
        for pk in ("999999", "x"):
            self.assertEqual(self.client.get(reverse("check-availability"), {"customer": pk}).status_code, 200)


class CustomerStepTests(AvailabilityTestCase):
    def step(self, **extra):
        return self.client.get(reverse("availability-book"), {
            "service": self.full_detail.pk, "vehicle_class": self.crossover.pk, "size_variant": self.two_rows.pk, "condition_level": 1,
            "year": 2019, "make": "Toyota", "model": "RAV4", "date": open_day(7).isoformat(), "time": "08:00", **extra})

    def test_it_says_the_time_the_job_and_the_price(self):
        page = self.step()
        self.assertContains(page, f"<strong>{formats.list_date(open_day(7))}, 8:00 AM</strong>")
        self.assertContains(page, "Full Detail · 2019 Toyota RAV4 · $250.00")
        # A price in the address is never believed.
        self.assertNotContains(self.step(price="1.00"), "$1.00")

    def test_each_name_is_followed_by_the_newest_current_city(self):
        Address.objects.create(customer=self.customer, line1="7 Newer Way", city="Etowah", state="TN", zip_code="37331")
        Address.objects.create(customer=self.customer, line1="9 Former Pl", city="Athens", state="TN", zip_code="37303", active=False)
        Customer.objects.create(first_name="Lee", last_name="Sample")
        for page in (self.step(), self.client.get(reverse("customers"))):
            self.assertContains(page, '<strong>Pat Example<span class="city">, Etowah</span></strong>')
            self.assertContains(page, "<strong>Lee Sample</strong>")

    def test_the_cities_come_with_the_customers(self):
        def asked():
            with CaptureQueriesContext(connection) as queries:
                [customer.city for customer in find_customers("")[0]]
            return len(queries)

        before = asked()
        for number in range(5):
            customer = Customer.objects.create(first_name="Lee", last_name=f"Sample {number}")
            Address.objects.create(customer=customer, line1="1 Example St", city="Athens", state="TN", zip_code="37303")
        self.assertEqual(asked(), before)


@override_settings(GOOGLE_MAPS_CONTROL_KEY="made-up-browser-key-for-tests", GOOGLE_MAPS_SERVER_KEY="made-up-google-key-for-tests")
class NewCustomerTests(AvailabilityTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        import_fixture_rates()

    def setUp(self):
        super().setUp()
        self.fake = FakeServices(places={PICKED: "place_cleveland.json"}, census={"100 Example St NW": "census_cleveland.json"})
        patcher = self.fake.patch()
        patcher.start()
        self.addCleanup(patcher.stop)
        self.day = open_day(7)

    def url(self, **changes):
        params = {"service": self.full_detail.pk, "vehicle_class": self.crossover.pk, "size_variant": self.two_rows.pk, "condition_level": 1,
                  "year": 2019, "make": "Toyota", "model": "RAV4", "date": self.day.isoformat(), "time": "08:00", **changes}
        return reverse("customer-new") + "?" + "&".join(f"{key}={value}" for key, value in params.items() if value != "")

    def data(self, **changes):
        return {"first_name": "Nora", "last_name": "Invented", "mobile": "(423) 555-0188", "email": "", "address-line1": "100 Example St NW", "address-city": "Cleveland",
                "address-state": "tn", "address-zip_code": "37311", "address-place_id": "", "vehicle-color": "blue", **changes}

    def counts(self):
        return Customer.objects.count(), Address.objects.count(), Vehicle.objects.count()

    def pick(self):
        return self.client.post(reverse("address-place-new"), {"place_id": PICKED, "session_token": "a-made-up-session-token"})

    def test_all_three_are_saved_then_the_booking_opens(self):
        page = self.client.get(self.url())
        self.assertContains(page, "2019 Toyota RAV4 · Medium, ")
        self.assertEqual(page.context["current_tab"], "book")
        response = self.client.post(self.url(), self.data())
        customer = Customer.objects.get(first_name="Nora")
        address, vehicle = customer.addresses.get(), customer.vehicles.get()
        self.assertEqual((customer.mobile, address.verification, address.county, address.active), ("4235550188", "census", "Bradley", True))
        self.assertEqual((str(vehicle), vehicle.vehicle_class, vehicle.size_variant, vehicle.active), ("2019 Toyota RAV4, blue", self.crossover, self.two_rows, True))
        self.assertIsNotNone(vehicle.vehicle_model)
        self.assertEqual(urlsplit(response["Location"]).path, reverse("appointment-new", args=[customer.pk]))
        page = self.client.get(response["Location"])
        initial = page.context["form"].initial
        self.assertEqual((initial["vehicle"], initial["address"], initial["date"], initial["service"]), (vehicle, address, self.day, self.full_detail.pk))
        self.assertNotContains(page, "isn't on")

    def test_one_problem_saves_none(self):
        before = self.counts()
        for wrong, said in (
            ({"first_name": "", "last_name": ""}, "This field is required."),
            ({"mobile": "555-01"}, "10-digit"),
            ({"address-line1": "999 Nowhere Ln"}, "Address not found"),
            ({"address-city": ""}, "This field is required."),
            ({"vehicle-color": "x" * 41}, "at most 40 characters"),
        ):
            with self.subTest(wrong=wrong):
                page = self.client.post(self.url(), self.data(**wrong))
                self.assertContains(page, said)
                self.assertEqual(self.counts(), before)

    def test_a_failure_while_saving_the_last_one_saves_none(self):
        before = self.counts()
        with mock.patch("vehicles.models.Vehicle.save", side_effect=RuntimeError("made up")), self.assertRaises(RuntimeError):
            self.client.post(self.url(), self.data())
        self.assertEqual(self.counts(), before)

    def test_the_address_not_found_opens_the_location_by_hand(self):
        page = self.client.post(self.url(), self.data(**{"address-line1": "999 Nowhere Ln"}))
        self.assertRegex(page.content.decode(), r'<details class="fold" open>\s*<summary>More<span class="sub">Unit')
        self.client.post(self.url(), self.data(**{"address-line1": "999 Nowhere Ln", "address-by_hand": "on", "address-location": "35.18, -84.86"}))
        self.assertEqual(Address.objects.get(line1="999 Nowhere Ln").verification, "by_hand")

    def test_a_number_on_a_record_shows_that_customer_to_pick(self):
        SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="4235550190")
        before = self.counts()
        for mobile in ("423.555.0101", "(423) 555-0190"):
            page = self.client.post(self.url(), self.data(mobile=mobile))
            self.assertContains(page, "This number is on a record. Pick the customer.")
            link = unescape(re.search(r'<a class="row nav-row customer-row" href="([^"]+)"', page.content.decode()).group(1))
            self.assertEqual(urlsplit(link).path, reverse("appointment-new", args=[self.customer.pk]))
            self.assertEqual(parse_qs(urlsplit(link).query)["time"], ["08:00"])
        self.assertEqual(self.counts(), before)
        # No lookup was spent on it.
        self.assertEqual(self.fake.calls, [])

    def test_a_suggestion_picked_stays_verified_through_the_save(self):
        self.pick()
        page = self.client.get(self.url(street="100 Example St NW", zip="37311", place_id=PICKED))
        place = page.context["place"]
        self.assertEqual([place[name].value() for name in ("line1", "city", "state", "zip_code", "place_id")], ["100 Example St NW", "Cleveland", "TN", "37311", PICKED])
        self.client.post(self.url(), self.data(**{"address-place_id": PICKED}))
        address = Address.objects.get(line1="100 Example St NW")
        self.assertEqual((address.verification, address.google_place_id, address.tax_jurisdiction.name), ("google_place", PICKED, "Cleveland"))
        self.assertEqual(address.history.first().history_change_reason, "Picked from Google's address suggestions in the control app")
        self.assertEqual(ApiUsage.objects.get(api=ApiUsage.Api.PLACE_DETAILS, day=quota_day()).calls, 1)
        self.assertEqual(self.fake.urls("https://geocoding.geo.census.gov/"), [])

    def test_a_suggestion_picked_then_changed_is_checked_as_typed(self):
        self.pick()
        self.client.post(self.url(), self.data(**{"address-place_id": PICKED, "address-zip_code": "37312"}))
        self.assertEqual(Address.objects.get(line1="100 Example St NW").verification, "census")

    def test_google_down_or_the_cap_reached_leaves_typing(self):
        self.assertContains(self.client.get(self.url()), f'data-places-pick="{reverse("address-place-new")}"')
        self.fake.places = {}
        self.assertEqual(self.pick().status_code, 503)
        ApiUsage.objects.update_or_create(api=ApiUsage.Api.PLACE_DETAILS, day=quota_day(), defaults={"calls": LocationSettings.get().place_details_daily_cap})
        page = self.client.get(self.url())
        self.assertNotContains(page, "data-places-key")
        self.assertContains(page, "Type the address.")
        self.client.post(self.url(), self.data())
        self.assertEqual(Address.objects.get(line1="100 Example St NW").verification, "census")

    def test_a_vehicle_picked_by_class_is_typed_here(self):
        url = self.url(year="", make="", model="")
        page = self.client.get(url)
        self.assertContains(page, '<input id="id_make" name="make"')
        self.assertContains(page, f'<option value="{self.crossover.pk}" selected>')
        self.client.post(url, self.data(**NEW_VEHICLE, vehicle_class=self.crossover.pk, size_variant=self.two_rows.pk))
        vehicle = Customer.objects.get(first_name="Nora").vehicles.get()
        self.assertEqual((str(vehicle), vehicle.vehicle_class), ("1979 Ford Bronco, blue", self.crossover))

    def test_the_size_answered_on_the_way_is_kept(self):
        large = VehicleClass.objects.get(name="Large")
        size = large.size_variants.get(value=3)
        self.client.post(self.url(model="Highlander", vehicle_class=large.pk, size_variant=size.pk), self.data())
        vehicle = Customer.objects.get(first_name="Nora").vehicles.get()
        self.assertEqual((vehicle.vehicle_class, vehicle.size_variant), (large, size))

    # From the Customers tab.

    LISTED = {"year": "2019", "make": "Toyota", "model": "RAV4"}

    def test_from_customers_all_three_are_saved_then_the_customer_opens(self):
        url = reverse("customer-new")
        page = self.client.get(url)
        self.assertEqual(page.context["current_tab"], "customers")
        self.assertContains(page, ">Save</button>")
        self.assertContains(page, "data-places-key")
        self.assertContains(page, "Not listed?")
        self.assertRegex(page.content.decode(), r'(?s)<summary>More<span class="sub">Company, source, notes</span>.*?name="notes".*?</details>')
        response = self.client.post(url, self.data(**self.LISTED, notes="Gate code needed", **{"address-notes": "Blue door", "vehicle-notes": "Dog hair"}))
        nora = Customer.objects.get(first_name="Nora")
        self.assertRedirects(response, reverse("customer", args=[nora.pk]))
        address, vehicle = nora.addresses.get(), nora.vehicles.get()
        self.assertEqual((nora.notes, address.notes, vehicle.notes), ("Gate code needed", "Blue door", "Dog hair"))
        self.assertEqual((address.verification, address.tax_jurisdiction.name), ("census", "Cleveland"))
        self.assertEqual((str(vehicle), vehicle.vehicle_class, vehicle.size_variant), ("2019 Toyota RAV4, blue", self.crossover, self.two_rows))

    def test_from_customers_each_part_is_required(self):
        before = self.counts()
        none = {"address-line1": "", "address-city": "", "address-zip_code": ""}
        for wrong, said in (
            ({**self.LISTED, "first_name": ""}, "This field is required."), ({**self.LISTED, **none}, "This field is required."),
            ({}, "Pick the year, make and model."), ({"year": "2019", "make": "Toyota"}, "Pick the year, make and model."),
            ({**self.LISTED, "address-line1": "999 Nowhere Ln"}, "Address not found"),
        ):
            with self.subTest(wrong=wrong):
                self.assertContains(self.client.post(reverse("customer-new"), self.data(**wrong)), said)
                self.assertEqual(self.counts(), before)

    def test_from_customers_a_number_on_a_record_opens_that_customer(self):
        page = self.client.post(reverse("customer-new"), self.data(**self.LISTED, mobile="423.555.0101"))
        self.assertContains(page, f'<a class="row nav-row customer-row" href="{reverse("customer", args=[self.customer.pk])}">')
        self.assertEqual(self.fake.calls, [])

    def test_from_customers_the_lists_draw_again_without_saving(self):
        before = self.counts()
        page = self.client.post(reverse("customer-new"), {"part": "1", **self.LISTED}, headers={"HX-Request": "true"})
        self.assertContains(page, "Vehicle class: Medium")
        self.assertNotContains(page, "<legend>")
        self.assertEqual(self.counts(), before)

    def test_edit_customer_keeps_the_short_form(self):
        page = self.client.get(reverse("customer-edit", args=[self.customer.pk]))
        self.assertNotContains(page, "<legend>Address</legend>")
        self.assertContains(page, 'name="notes"')


class BookingFormTests(AvailabilityTestCase):
    def new(self, **params):
        return self.client.get(reverse("appointment-new", args=[self.customer.pk]), params)

    def test_who_the_vehicle_and_the_service_on_top(self):
        html = self.new(service=self.full_detail.pk).content.decode()
        order = [html.index(part) for part in ('id="fact-car"', 'id="fact-service"', 'name="date"', 'id="rules-alert"', 'name="address"', 'name="notes"', 'id="price"', 'id="booking-sum"')]
        self.assertEqual(order, sorted(order))
        self.assertIn("(423) 555-0101", html)
        self.assertNotIn("<details open>", html)

    def test_a_blank_booking_opens_the_service(self):
        page = self.new()
        self.assertEqual(page.content.decode().count("<details open>"), 1)
        self.assertContains(page, "Pick the service")
        self.assertEqual(picked(page, "service"), [])

    def test_a_problem_in_a_fold_opens_it(self):
        page = self.client.post(reverse("appointment-new", args=[self.customer.pk]), self.booking_data(open_day(7), condition_level="3"))
        self.assertContains(page, "Custom price: enter the price before tax.")
        self.assertRegex(page.content.decode(), r'<details open>\s*<summary>(?:(?!</summary>).)*id="fact-service"')

    def test_the_custom_price_opens_with_its_boxes(self):
        page = self.new(service=self.full_detail.pk, condition_level=3)
        self.assertEqual(page.content.decode().count("<details open>"), 1)

    def test_the_live_price_keeps_the_total_and_the_folds_up_to_date(self):
        page = self.client.post(reverse("appointment-price-new", args=[self.customer.pk]), self.booking_data(open_day(7), crew_size="1", add_ons=[self.seats.pk]))
        self.assertRegex(page.content.decode(), r'id="booking-sum" hx-swap-oob="true"><span class="mid">\$[\d.]+</span><span class="sub">with tax')
        self.assertRegex(page.content.decode(), r"Level 1 · Seats · 1 person · [\w ]+ on site")
        self.assertContains(page, "2019 Toyota RAV4, blue")

    def test_repeat_is_for_the_maintenance_services(self):
        page = self.new()
        self.assertContains(page, '<fieldset data-shows-with="repeat"')
        marked = set(re.findall(r'name="service" value="(\d+)"[^>]* data-repeats="1"', page.content.decode()))
        self.assertIn(str(self.monthly.pk), marked)
        self.assertNotIn(str(self.full_detail.pk), marked)

    def test_the_rules_alert_is_under_the_date_with_its_reason(self):
        day = open_day(7)
        while day.weekday() != 6:
            day = day.fromordinal(day.toordinal() + 1)
        page = self.client.post(reverse("appointment-new", args=[self.customer.pk]), self.booking_data(day))
        self.assertContains(page, "Outside the rules. Reason needed.")
        self.assertContains(page, 'name="override_reason"')
        self.assertFalse(Appointment.objects.exists())

    def test_edit_can_leave_a_job_without_a_service(self):
        job = booking.book(self.customer, self.vehicle, local(open_day(7)), booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1), address=self.address)
        page = self.client.get(reverse("appointment-edit", args=[job.pk]))
        self.assertEqual(chips(page, "service")[-1], ("", "None", False))
        self.assertNotContains(page, 'name="repeat"')
