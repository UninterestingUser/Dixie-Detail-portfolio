"""The vehicle and address controls Price & book, the booking and Edit job
share (decision 0198): what they start on, switching, and a new vehicle or
address saved with the job. Every name, address and number is made up."""

import datetime
import re
from decimal import Decimal
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.test import override_settings
from django.urls import reverse

from appointments import booking
from appointments.models import Appointment, RecurringSeries
from customers.models import Address, Customer
from geo.fixtures import FakeServices, import_fixture_rates
from pricebook.models import CustomerPriceRule
from vehicles.models import Vehicle, VehicleClass

from .fixtures import local, open_day
from .test_availability import AvailabilityTestCase

LISTED = {"vehicle": "new", "year": "2019", "make": "Toyota", "model": "Highlander", "size_answer": "3", "vehicle-color": "red"}
TYPED_ADDRESS = {"address": "new", "address-line1": "100 Example St NW", "address-city": "Cleveland", "address-state": "TN", "address-zip_code": "37311"}


@override_settings(GOOGLE_MAPS_CONTROL_KEY="made-up-browser-key-for-tests", GOOGLE_MAPS_SERVER_KEY="made-up-google-key-for-tests")
class ChoiceTestCase(AvailabilityTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        import_fixture_rates()
        cls.large = VehicleClass.objects.get(name="Large")
        cls.three_rows = cls.large.size_variants.get(value=3)
        cls.truck = Vehicle.objects.create(customer=cls.customer, year=2019, make="Toyota", model="Highlander", color="white",
                                           vehicle_class=cls.large, size_variant=cls.three_rows)
        cls.second = Address.objects.create(customer=cls.customer, line1="7 Newer Way", city="Etowah", state="TN", zip_code="37331", county="McMinn",
                                            latitude=Decimal("35.32"), longitude=Decimal("-84.52"))

    def setUp(self):
        super().setUp()
        self.fake = FakeServices(census={"100 Example St NW": "census_cleveland.json"})
        patcher = self.fake.patch()
        patcher.start()
        self.addCleanup(patcher.stop)
        self.day = open_day(7)

    def job(self, vehicle, address, days_ago=None, status=Appointment.Status.COMPLETED):
        day = self.day if days_ago is None else self.day - datetime.timedelta(days=days_ago + 7)
        job = booking.book(self.customer, vehicle, local(day), booking.JobInputs(
            self.full_detail, vehicle.vehicle_class, vehicle.size_variant, 1), address=address)
        if days_ago is not None:
            Appointment.objects.filter(pk=job.pk).update(status=status)
        return job

    def check(self, **params):
        return self.client.get(reverse("check-availability"), {"customer": self.customer.pk, **params})

    def new(self, **params):
        return self.client.get(reverse("appointment-new", args=[self.customer.pk]), params)

    def book(self, **changes):
        return self.client.post(reverse("appointment-new", args=[self.customer.pk]), self.booking_data(self.day, **changes))

    def live(self, **changes):
        return self.client.post(reverse("appointment-price-new", args=[self.customer.pk]), self.booking_data(self.day, **changes))

    def counts(self):
        return Vehicle.objects.count(), Address.objects.count(), Appointment.objects.count()

    def starts(self):
        """What both screens start on."""
        search, form = self.check().context["search"], self.new().context["form"]
        self.assertEqual((search.own_vehicle, search.own_address), (form.vehicles.picked, form.addresses.picked))
        return search.own_vehicle, search.own_address


class StartTests(ChoiceTestCase):
    def test_the_most_completed_jobs_come_first(self):
        self.job(self.vehicle, self.address, 30)
        self.job(self.vehicle, self.address, 60)
        self.job(self.truck, self.second, 10)
        self.assertEqual(self.starts(), (self.vehicle, self.address))

    def test_a_tie_goes_to_the_latest_completed_job(self):
        self.job(self.vehicle, self.address, 10)
        self.job(self.truck, self.second, 30)
        self.assertEqual(self.starts(), (self.vehicle, self.address))

    def test_only_completed_jobs_count_and_then_the_newest_record(self):
        self.assertEqual(self.starts(), (self.truck, self.second))
        self.job(self.vehicle, self.address, 30, Appointment.Status.CANCELED)
        self.job(self.vehicle, self.address)
        self.assertEqual(self.starts(), (self.truck, self.second))

    def test_a_retired_vehicle_and_a_previous_address_are_left_out(self):
        self.job(self.truck, self.second, 10)
        Vehicle.objects.filter(pk=self.truck.pk).update(active=False)
        Address.objects.filter(pk=self.second.pk).update(active=False)
        self.assertEqual(self.starts(), (self.vehicle, self.address))
        for page in (self.check(vehicle=self.truck.pk, address=self.second.pk), self.new(vehicle=self.truck.pk, address=self.second.pk)):
            self.assertNotContains(page, "Highlander, white")
            self.assertNotContains(page, "7 Newer Way")

    def test_each_vehicle_shows_its_color_and_one_is_picked(self):
        for page in (self.check(), self.new()):
            self.assertContains(page, f'<option value="{self.truck.pk}" selected>2019 Toyota Highlander, white</option>', html=True)
            self.assertContains(page, f'<option value="{self.vehicle.pk}">2019 Toyota RAV4, blue</option>', html=True)
            self.assertContains(page, "Add new vehicle")
            self.assertContains(page, "Add new address")

    def test_with_nothing_current_the_boxes_are_open(self):
        lee = Customer.objects.create(first_name="Lee", last_name="Sample")
        page = self.client.get(reverse("check-availability"), {"customer": lee.pk})
        self.assertContains(page, '<select name="year"')
        self.assertContains(page, 'name="street"')
        self.assertNotContains(page, "Their vehicles")
        page = self.client.get(reverse("appointment-new", args=[lee.pk]))
        self.assertContains(page, '<select name="year"')
        self.assertContains(page, 'name="address-line1"')
        self.assertNotContains(page, "Their addresses")


class PriceAndBookTests(ChoiceTestCase):
    def test_another_vehicle_reprices_the_job_and_the_days(self):
        first = self.check(service=self.full_detail.pk).context["search"]
        page = self.check(service=self.full_detail.pk, vehicle=self.vehicle.pk, vehicle_for=self.truck.pk, size=3)
        search = page.context["search"]
        self.assertEqual((search.vehicle_class, search.size_variant), (self.crossover, self.two_rows))
        self.assertNotEqual(search.job.total_before_tax, first.job.total_before_tax)
        self.assertNotEqual(search.to_place.minutes, first.to_place.minutes)
        self.assertContains(page, "day-row")

    def test_a_new_vehicle_has_the_lists_and_a_way_back(self):
        page = self.check(vehicle="new", vehicle_for=self.truck.pk)
        self.assertContains(page, '<select name="year"')
        self.assertNotContains(page, 'id="id_vehicle"')
        self.assertContains(page, "Their vehicles")
        before = self.counts()
        page = self.check(vehicle="new", vehicle_for="new", year=2019, make="Toyota", model="RAV4", service=self.full_detail.pk)
        self.assertContains(page, "day-row")
        # It matches a current one, which is offered.
        self.assertContains(page, "On record: 2019 Toyota RAV4, blue")
        self.assertEqual(self.counts(), before)

    def test_the_service_is_kept_while_another_vehicle_is_picked(self):
        page = self.check(service=self.full_detail.pk, add_ons=self.carpet.pk, vehicle="new", vehicle_for=self.truck.pk)
        self.assertContains(page, f'<input type="hidden" name="service" value="{self.full_detail.pk}">')
        self.assertContains(page, f'<input type="hidden" name="add_ons" value="{self.carpet.pk}">')

    def test_the_size_on_record_isnt_asked_again(self):
        self.assertNotContains(self.check(vehicle=self.truck.pk), 'name="size"')
        self.assertContains(self.check(vehicle="new", year=2019, make="Toyota", model="Highlander"), 'name="size"')

    def test_a_new_address_has_the_street_and_a_way_back(self):
        page = self.check(service=self.full_detail.pk, address="new")
        self.assertContains(page, 'name="street"')
        self.assertContains(page, "Their addresses")
        self.assertIsNone(page.context["search"].tax)
        search = self.check(service=self.full_detail.pk, address="new", street="100 Example St NW", zip="37311").context["search"]
        self.assertEqual(search.tax.jurisdiction.name, "Cleveland")
        page = self.check(address="new", street="7 newer way", zip="37331")
        self.assertEqual(page.context["search"].address_matches, [])  # not found by the geocoder
        self.assertEqual(self.customer.addresses.count(), 2)

    def test_both_go_on_to_the_booking_marked_new(self):
        search = self.check(service=self.full_detail.pk, vehicle="new", year=2019, make="Toyota", model="RAV4", address="new",
                            street="100 Example St NW", zip="37311").context["search"]
        url = search.booking_url(date=self.day.isoformat(), time="08:00")
        self.assertEqual(parse_qs(urlsplit(url).query)["vehicle"], ["new"])
        page = self.client.get(url)
        self.assertRegex(page.content.decode(), r'<strong>2019 Toyota RAV4</strong> <span class="badge">New</span>')
        self.assertContains(page, 'Address <span class="badge">New</span>')
        self.assertContains(page, 'name="vehicle-color"')
        form = page.context["form"]
        self.assertEqual([form.addresses.said(name) for name in ("line1", "city", "state", "zip_code")], ["100 Example St NW", "Cleveland", "TN", "37311"])
        self.assertEqual((form.initial["vehicle_class"], form.initial["size_variant"]), (self.crossover.pk, self.two_rows.pk))

    def test_the_price_with_their_own_pricing_is_the_new_vehicles_booking(self):
        rule = CustomerPriceRule.objects.create(customer=self.customer, name="Friends", kind=CustomerPriceRule.Kind.PERCENT_OFF, value=Decimal("10"))
        rule.services.set([self.full_detail])
        checked = self.check(service=self.full_detail.pk, vehicle="new", year=2019, make="Toyota", model="Highlander", size=3).context["search"]
        self.book(**LISTED)
        self.assertEqual(checked.job.total_before_tax, Appointment.objects.get().total_before_tax)

    def test_a_vehicle_with_no_class_asks_for_one(self):
        odd = Vehicle.objects.create(customer=self.customer, make="Invented", model="Special")
        page = self.check(vehicle=odd.pk)
        self.assertContains(page, 'name="vehicle_class"')
        page = self.check(vehicle=odd.pk, vehicle_for=odd.pk, by_class=1, vehicle_class=self.crossover.pk, size=2, service=self.full_detail.pk)
        self.assertContains(page, "day-row")
        self.assertEqual(page.context["search"].own_vehicle, odd)


class BookingTests(ChoiceTestCase):
    def test_picking_another_vehicle_takes_its_class_and_price(self):
        page = self.live(vehicle=self.truck.pk, vehicle_for=self.vehicle.pk)
        large = page.context["job"].total_before_tax
        self.assertContains(page, 'id="vehicle-choice" hx-swap-oob="true"')
        self.assertContains(page, f'<option value="{self.large.pk}" selected>')
        # Drawn for it, the class picked on the form stands.
        page = self.live(vehicle=self.truck.pk, vehicle_for=self.truck.pk)
        self.assertNotContains(page, 'id="vehicle-choice"')
        self.assertLess(page.context["job"].total_before_tax, large)
        # Saved before the live price came back, it still takes the vehicle's own class.
        self.book(vehicle=self.truck.pk, vehicle_for=self.vehicle.pk)
        self.assertEqual(Appointment.objects.get().quote.vehicle_class, self.large)

    def test_the_boxes_open_and_close(self):
        page = self.live(vehicle="new", vehicle_for=self.vehicle.pk, address="new", address_for=self.address.pk)
        self.assertContains(page, '<select name="year"')
        self.assertContains(page, 'name="address-line1"')
        self.assertNotContains(page, "This field is required.")
        page = self.live(vehicle=self.vehicle.pk, vehicle_for="new|listed|||", address=self.address.pk, address_for="new")
        self.assertContains(page, 'id="id_vehicle"')
        self.assertContains(page, 'id="id_address"')

    def test_a_new_vehicle_prices_live_and_saves_nothing(self):
        before = self.counts()
        page = self.live(**LISTED, vehicle_for="new")
        self.assertContains(page, "Large")
        self.assertIsNotNone(page.context["job"])
        page = self.live(**TYPED_ADDRESS, address_for="new")
        self.assertEqual(page.context["tax"].jurisdiction.name, "Cleveland")
        self.assertEqual(self.counts(), before)

    def test_a_new_vehicle_is_saved_with_the_job(self):
        response = self.book(**LISTED)
        job = Appointment.objects.get()
        self.assertRedirects(response, reverse("appointment", args=[job.pk]))
        self.assertEqual((str(job.vehicle), job.vehicle.customer, job.vehicle.vehicle_class, job.vehicle.size_variant),
                         ("2019 Toyota Highlander, red", self.customer, self.large, self.three_rows))
        self.assertEqual((job.quote.vehicle_class, job.service_address), (self.large, self.address))
        self.assertIsNotNone(job.vehicle.vehicle_model)

    def test_a_new_address_is_saved_with_the_job_and_checked(self):
        page = self.client.post(reverse("appointment-new", args=[self.customer.pk]), self.booking_data(self.day, **TYPED_ADDRESS), follow=True)
        job = Appointment.objects.get()
        address = job.service_address
        self.assertEqual((address.customer, address.verification, address.county, address.tax_jurisdiction.name), (self.customer, "census", "Bradley", "Cleveland"))
        self.assertContains(page, "Bradley County")
        self.assertEqual(address.history.first().history_change_reason, "Saved in the control app")

    def test_both_are_saved_with_the_job(self):
        self.book(**LISTED, **TYPED_ADDRESS)
        job = Appointment.objects.get()
        self.assertEqual((job.vehicle.color, job.service_address.line1), ("red", "100 Example St NW"))

    def test_a_refused_booking_leaves_nothing_behind(self):
        before = self.counts()
        sunday = self.day + datetime.timedelta(days=(6 - self.day.weekday()) % 7)
        both = {**LISTED, **TYPED_ADDRESS}
        for wrong, said in (
            ({"date": sunday.isoformat()}, "Give a reason, or pick another time."),
            ({"address-line1": "999 Nowhere Ln"}, "Address not found"),
            ({"address-city": ""}, "Check the new address."),
            ({"model": ""}, "Pick the year, make and model."),
            ({"service": ""}, "This field is required."),
        ):
            with self.subTest(wrong=wrong):
                page = self.book(**{**both, **wrong})
                self.assertContains(page, said)
                # What was typed is still there.
                self.assertContains(page, 'value="red"')
                self.assertEqual(self.counts(), before)
        with mock.patch("appointments.booking.book", side_effect=booking.BookingError("Made-up refusal")):
            self.assertContains(self.book(**both), "Made-up refusal")
        self.assertEqual(self.counts(), before)

    def test_a_match_with_a_current_vehicle_is_offered(self):
        before = self.counts()
        rav4 = {**LISTED, "model": "RAV4", "size_answer": ""}
        for color in ("", "Blue"):
            page = self.book(**{**rav4, "vehicle-color": color})
            self.assertContains(page, "Already on record.")
            self.assertContains(page, "On record: 2019 Toyota RAV4, blue")
            self.assertContains(page, f'{{"vehicle": "{self.vehicle.pk}"}}')
        self.assertEqual(self.counts(), before)
        # Another color is another vehicle, and so is one said to be.
        self.book(**{**rav4, "vehicle-color": "green"})
        self.assertEqual(Appointment.objects.get().vehicle.color, "green")
        Appointment.objects.all().delete()
        self.book(**{**rav4, "vehicle-color": "blue"}, vehicle_another="on")
        self.assertEqual(self.customer.vehicles.filter(model="RAV4").count(), 3)

    def test_a_match_with_a_current_address_is_offered(self):
        before = self.counts()
        same = {**TYPED_ADDRESS, "address-line1": "7 newer way", "address-city": "Etowah", "address-zip_code": "37331"}
        page = self.book(**same)
        self.assertContains(page, "On record: 7 Newer Way")
        self.assertEqual((self.counts(), self.fake.calls), (before, []))
        # Another unit there is another address.
        self.book(**same, **{"address-line2": "Unit 4", "address-by_hand": "on", "address-location": "35.32, -84.52"})
        self.assertEqual(Appointment.objects.get().service_address.line2, "Unit 4")

    def test_two_identical_vehicles_are_told_apart_by_color(self):
        twin = Vehicle.objects.create(customer=self.customer, year=2019, make="Toyota", model="RAV4", color="gray",
                                      vehicle_class=self.crossover, size_variant=self.two_rows)
        page = self.new()
        self.assertContains(page, "2019 Toyota RAV4, gray</option>")
        self.assertContains(page, "2019 Toyota RAV4, blue</option>")
        self.job(self.vehicle, self.address, 30)
        # Priced before the customer was picked: the one they bring most.
        self.assertEqual(self.new(year=2019, make="Toyota", model="RAV4").context["form"].vehicles.picked, self.vehicle)
        self.book(vehicle=twin.pk)
        self.assertEqual(Appointment.objects.filter(status="booked").get().vehicle, twin)

    def test_a_series_shares_the_new_vehicle_and_address(self):
        self.book(**LISTED, **TYPED_ADDRESS, service=self.monthly.pk, condition_level="", repeat="quarterly", visits="2", override_reason="Made up")
        series = RecurringSeries.objects.get()
        jobs = list(series.appointments.all())
        self.assertEqual(len(jobs), 2)
        self.assertEqual(({job.vehicle for job in jobs}, len({job.service_address_id for job in jobs})), ({series.vehicle}, 1))
        self.assertEqual(self.customer.vehicles.count(), 3)

    def test_a_customer_with_no_address_can_still_be_booked_without_one(self):
        lee = Customer.objects.create(first_name="Lee", last_name="Sample")
        self.client.post(reverse("appointment-new", args=[lee.pk]), self.booking_data(self.day, **LISTED, address="new", **{"address-state": "TN"}))
        self.assertIsNone(lee.appointments.get().service_address)
        self.assertEqual(lee.addresses.count(), 0)

    def test_only_a_manager_gives_a_new_vehicle_its_own_class(self):
        own = {**LISTED, "own_class": "on", "vehicle_class": self.crossover.pk, "size_variant": self.two_rows.pk, "override_note": "Made up"}
        self.book(**own)
        job = Appointment.objects.get()
        self.assertEqual((job.vehicle.vehicle_class, job.vehicle.class_overridden, job.quote.vehicle_class), (self.crossover, True, self.crossover))
        Appointment.objects.all().delete()
        self.client.force_login(self.helper_user)
        self.book(**{**own, "vehicle-color": "black"})
        self.assertEqual(Appointment.objects.get().vehicle.vehicle_class, self.large)


class EditTests(ChoiceTestCase):
    def edit(self, job, **changes):
        return self.client.post(reverse("appointment-edit", args=[job.pk]), self.booking_data(self.day, reason="Made up", **changes))

    def test_it_starts_on_the_jobs_own_even_when_no_longer_current(self):
        job = self.job(self.truck, self.second)
        Vehicle.objects.filter(pk=self.truck.pk).update(active=False)
        Address.objects.filter(pk=self.second.pk).update(active=False)
        page = self.client.get(reverse("appointment-edit", args=[job.pk]))
        self.assertContains(page, f'<option value="{self.truck.pk}" selected>')
        self.assertContains(page, f'<option value="{self.second.pk}" selected>')
        self.edit(job, vehicle=self.truck.pk, vehicle_for=self.truck.pk, address=self.second.pk, address_for=self.second.pk,
                  vehicle_class=self.large.pk, size_variant=self.three_rows.pk, notes="Made-up note")
        job.refresh_from_db()
        self.assertEqual((job.notes, job.vehicle, job.service_address), ("Made-up note", self.truck, self.second))

    def test_a_new_vehicle_and_address_are_saved_with_the_change(self):
        job = self.job(self.vehicle, self.address)
        self.assertEqual(self.edit(job, **LISTED, **TYPED_ADDRESS).status_code, 302)
        job.refresh_from_db()
        self.assertEqual((job.vehicle.color, job.service_address.line1, job.quote.vehicle_class), ("red", "100 Example St NW", self.large))

    def test_a_refused_change_leaves_nothing_behind(self):
        job = self.job(self.vehicle, self.address)
        before = self.counts()
        with mock.patch("control.job_changes.booking.reprice", side_effect=booking.BookingError("Made-up refusal")):
            self.assertContains(self.edit(job, **LISTED, **TYPED_ADDRESS), "Made-up refusal")
        self.assertEqual(self.counts(), before)
        job.refresh_from_db()
        self.assertEqual((job.vehicle, job.service_address), (self.vehicle, self.address))


class ScreenTests(ChoiceTestCase):
    def test_every_id_is_on_the_screen_once(self):
        job = self.job(self.vehicle, self.address)
        pages = [self.new(), self.new(vehicle="new", address="new"), self.client.get(reverse("appointment-edit", args=[job.pk])),
                 self.check(), self.check(vehicle="new", address="new"), self.client.get(reverse("customer-new"))]
        for page in pages:
            html = page.content.decode()
            ids = re.findall(r'\sid="([^"]+)"', html)
            self.assertEqual(sorted(ids), sorted(set(ids)))
