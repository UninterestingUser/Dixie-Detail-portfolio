"""A customer's addresses and vehicles on the control app (decision 0168):
the Current and Previous (or Retired) switches and the booked-job notes,
Google's address suggestions on the address screens, and year, make and
model from the catalog on the vehicle screens, with the class and size it
gives, the size question, the class picked by hand and a manager's own
class."""

import datetime
import re

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment
from customers.models import Address
from geo.fixtures import FakeServices, with_google_key
from geo.google import quota_day
from geo.models import ApiUsage, LocationSettings
from publicapi.testing import add_model
from vehicles.models import ModelYearClassification, Vehicle, VehicleClass, VehicleModel

from .fixtures import local, open_day
from .test_locations import LocationScreensTestCase

HX = {"HX-Request": "true"}
BROWSER_KEY = "made-up-browser-key-for-tests"
PICKED = "ChIJmadeUpCleveland0001"


class RecordsTestCase(LocationScreensTestCase):
    def book(self, vehicle=None, address=None, days=7):
        inputs = booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1)
        return booking.book(self.customer, vehicle or self.vehicle, local(open_day(days)), inputs, address=address or self.address)

    def cards(self, html, section):
        """The text of each card in a section, in order."""
        part = re.search(rf'<section aria-labelledby="{section}".*?</section>', html, re.S).group(0)
        return [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", card)).strip() for card in re.findall(r'<li class="card.*?</li>\s*(?=<li class="card|</ul>)', part, re.S)]


class AddressSwitchTests(RecordsTestCase):
    def flip(self, address, on, **headers):
        return self.client.post(reverse("address-active", args=[address.pk]), {"active": "on"} if on else {}, headers=headers or HX)

    def test_switching_an_address_to_previous_saves_it_and_draws_the_section_again(self):
        second = Address.objects.create(customer=self.customer, line1="200 Another Rd", city="Calhoun", state="TN", zip_code="37309")
        response = self.flip(self.address, on=False)
        self.address.refresh_from_db()
        self.assertFalse(self.address.active)
        self.assertEqual(self.address.history.first().history_change_reason, "Marked Previous in the control app")
        self.assertEqual(self.address.history.first().history_user, self.owner_user)
        html = response.content.decode()
        self.assertTrue(html.lstrip().startswith("<section"), "only the section is sent back")
        cards = self.cards(html, "addresses")
        # The current address first, the Previous one after it, grayed out.
        self.assertTrue(cards[0].startswith("200 Another Rd") and cards[1].startswith("100 Sample Rd"))
        self.assertIn('<li class="card is-off">', html)
        self.assertIn(f'<span data-switch-state data-on="Current" data-off="Previous">Previous</span>', html)
        self.assertNotIn("No longer used", html)
        self.assertTrue(second.active)
        self.flip(self.address, on=True)
        self.address.refresh_from_db()
        self.assertTrue(self.address.active)
        self.assertEqual(self.address.history.first().history_change_reason, "Marked Current in the control app")

    def test_the_customer_page_has_a_switch_on_each_card(self):
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, f'hx-post="{reverse("address-active", args=[self.address.pk])}" hx-target="#addresses-section"')
        self.assertContains(page, f'hx-post="{reverse("vehicle-active", args=[self.vehicle.pk])}" hx-target="#vehicles-section"')
        self.assertContains(page, 'role="switch"', count=4)  # the two switches, Keep out of Quo and Request Google review

    def test_a_previous_address_with_booked_jobs_is_saved_with_a_note_listing_them(self):
        job = self.book()
        response = self.flip(self.address, on=False)
        self.address.refresh_from_db()
        self.assertFalse(self.address.active)
        self.assertContains(response, "A booked job is still at this address. It is not changed:")
        self.assertContains(response, f'<a href="{reverse("appointment", args=[job.pk])}">')
        self.assertContains(response, "Full Detail")
        job.refresh_from_db()
        self.assertEqual((job.service_address, job.status), (self.address, Appointment.Status.BOOKED))
        # A completed or canceled job doesn't count.
        Appointment.objects.filter(pk=job.pk).update(status=Appointment.Status.COMPLETED)
        self.assertNotContains(self.flip(self.address, on=False), "booked job")

    def test_without_htmx_it_goes_back_to_the_customer(self):
        response = self.client.post(reverse("address-active", args=[self.address.pk]), {})
        self.assertRedirects(response, reverse("customer", args=[self.customer.pk]))

    def test_the_edit_screen_has_the_switch_and_every_other_field_stays_editable(self):
        page = self.client.get(reverse("address-edit", args=[self.address.pk]))
        self.assertContains(page, '<input type="checkbox" role="switch" name="active" id="id_active" checked data-switch>', html=False)
        self.assertNotContains(page, '<label for="id_active">Active</label>')
        data = self.address_data(notes="Gate on the left")
        del data["active"]
        fake = FakeServices(census={"100 Example St NW": "census_cleveland.json"})
        with fake.patch():
            self.client.post(reverse("address-edit", args=[self.address.pk]), data)
        self.address.refresh_from_db()
        self.assertEqual((self.address.active, self.address.notes, self.address.line1), (False, "Gate on the left", "100 Example St NW"))


class VehicleSwitchTests(RecordsTestCase):
    def test_retiring_a_vehicle_saves_it_with_a_note_of_its_booked_jobs(self):
        job = self.book()
        response = self.client.post(reverse("vehicle-active", args=[self.vehicle.pk]), {}, headers=HX)
        self.vehicle.refresh_from_db()
        self.assertFalse(self.vehicle.active)
        self.assertEqual(self.vehicle.history.first().history_change_reason, "Marked Retired in the control app")
        self.assertContains(response, '<span data-switch-state data-on="Current" data-off="Retired">Retired</span>', html=False)
        self.assertContains(response, "A booked job is still on this vehicle. It is not changed:")
        self.assertContains(response, f'<a href="{reverse("appointment", args=[job.pk])}">')
        self.assertNotContains(response, "No longer on the record")
        job.refresh_from_db()
        self.assertEqual(job.vehicle, self.vehicle)
        response = self.client.post(reverse("vehicle-active", args=[self.vehicle.pk]), {"active": "on"}, headers=HX)
        self.vehicle.refresh_from_db()
        self.assertTrue(self.vehicle.active)
        self.assertNotContains(response, "booked job")

    def test_current_vehicles_come_first(self):
        old = Vehicle.objects.create(customer=self.customer, year=2005, make="Acura", model="TL", active=False)
        page = self.client.get(reverse("customer", args=[self.customer.pk])).content.decode()
        cards = self.cards(page, "vehicles")
        self.assertTrue(cards[0].startswith("2019 Toyota RAV4") and cards[1].startswith(str(old)))

    def test_the_edit_screen_has_the_switch(self):
        page = self.client.get(reverse("vehicle-edit", args=[self.vehicle.pk]))
        self.assertContains(page, '<span data-switch-state data-on="Current" data-off="Retired">Current</span>', html=False)
        self.assertNotContains(page, "Still the customer")


@override_settings(GOOGLE_MAPS_CONTROL_KEY=BROWSER_KEY)
class AddressSuggestionTests(RecordsTestCase):
    def setUp(self):
        super().setUp()
        self.fake = FakeServices(places={PICKED: "place_cleveland.json"}, census={"100 Example St NW": "census_cleveland.json"})
        patcher = self.fake.patch()
        patcher.start()
        self.addCleanup(patcher.stop)

    def pick(self, place_id=PICKED, token="a-made-up-session-token"):
        return self.client.post(reverse("address-place", args=[self.customer.pk]), {"place_id": place_id, "session_token": token})

    def usage(self):
        return ApiUsage.objects.filter(api=ApiUsage.Api.PLACE_DETAILS, day=quota_day()).first()

    @with_google_key
    def test_the_screen_offers_suggestions_with_the_control_apps_browser_key(self):
        page = self.client.get(reverse("address-new", args=[self.customer.pk]))
        self.assertContains(page, f'data-places-key="{BROWSER_KEY}"')
        self.assertContains(page, f'data-places-pick="{reverse("address-place", args=[self.customer.pk])}"')
        self.assertContains(page, "control/places.js")
        self.assertNotContains(page, "Address suggestions are unavailable")

    @with_google_key
    def test_a_picked_suggestion_saves_verified_as_a_google_place_against_the_control_apps_share(self):
        answer = self.pick().json()
        self.assertEqual((answer["line1"], answer["city"], answer["state"], answer["zip_code"]), ("100 Example St NW", "Cleveland", "TN", "37311"))
        self.assertIn("Verified (Google place), Bradley County, tax: Cleveland", answer["summary"])
        self.assertEqual((self.usage().calls, self.usage().public_calls), (1, 0))
        # The session token went to Google with the lookup.
        self.assertEqual(self.fake.urls("https://places.googleapis.com/")[0][1]["params"]["sessionToken"], "a-made-up-session-token")
        data = self.address_data(line1=answer["line1"], city=answer["city"], state=answer["state"], zip_code=answer["zip_code"], line2="Apt 2", place_id=PICKED)
        self.client.post(reverse("address-new", args=[self.customer.pk]), data)
        address = self.customer.addresses.get(line1="100 Example St NW")
        self.assertEqual((address.verification, address.google_place_id, address.line2, address.county), ("google_place", PICKED, "Apt 2", "Bradley"))
        self.assertEqual(address.tax_jurisdiction.name, "Cleveland")
        self.assertEqual(address.history.first().history_change_reason, "Picked from Google's address suggestions in the control app")
        # Saving needed no second lookup, and no Census call.
        self.assertEqual(self.usage().calls, 1)
        self.assertEqual(self.fake.urls("https://geocoding.geo.census.gov/"), [])

    @with_google_key
    def test_the_website_using_its_share_does_not_stop_the_control_app(self):
        settings = LocationSettings.get()
        ApiUsage.objects.create(api=ApiUsage.Api.PLACE_DETAILS, day=quota_day(), calls=settings.place_details_public_daily_cap,
                                public_calls=settings.place_details_public_daily_cap)
        self.assertEqual(self.pick().status_code, 200)

    @with_google_key
    def test_a_picked_address_changed_before_saving_is_checked_as_typed(self):
        self.pick()
        data = self.address_data(line1="100 Example St NW", city="Cleveland", zip_code="37312", place_id=PICKED)
        self.client.post(reverse("address-new", args=[self.customer.pk]), data)
        self.assertEqual(self.customer.addresses.get(line1="100 Example St NW").verification, "census")

    @with_google_key
    def test_a_place_id_never_picked_here_is_not_trusted(self):
        data = self.address_data(city="Cleveland", zip_code="37311", place_id=PICKED)
        self.client.post(reverse("address-new", args=[self.customer.pk]), data)
        self.assertEqual(self.customer.addresses.get(line1="100 Example St NW").verification, "census")

    @with_google_key
    def test_once_the_cap_is_reached_typing_works_as_before(self):
        settings = LocationSettings.get()
        ApiUsage.objects.create(api=ApiUsage.Api.PLACE_DETAILS, day=quota_day(), calls=settings.place_details_daily_cap)
        page = self.client.get(reverse("address-new", args=[self.customer.pk]))
        self.assertContains(page, "Address suggestions are unavailable. Type the address.")
        self.assertNotContains(page, "data-places-key")
        response = self.pick()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"], "Address suggestions are unavailable right now. Type the address.")

    @override_settings(GOOGLE_MAPS_CONTROL_KEY="")
    def test_without_a_key_the_address_is_typed_as_before(self):
        page = self.client.get(reverse("address-new", args=[self.customer.pk]))
        self.assertContains(page, "Address suggestions are unavailable. Type the address.")
        self.assertNotContains(page, "control/places.js")
        self.assertContains(page, "Set the location by hand")
        self.client.post(reverse("address-new", args=[self.customer.pk]), self.address_data())
        self.assertEqual(self.customer.addresses.get(line1="100 Example St NW").verification, "census")

    def test_without_the_server_key_a_pick_says_suggestions_are_unavailable(self):
        page = self.client.get(reverse("address-new", args=[self.customer.pk]))
        self.assertContains(page, "Address suggestions are unavailable. Type the address.")
        self.assertEqual(self.pick().status_code, 503)

    @with_google_key
    def test_a_town_is_not_an_address(self):
        self.fake.places["ChIJmadeUpTownOnly00001"] = "place_town_only.json"
        response = self.pick("ChIJmadeUpTownOnly00001")
        self.assertEqual(response.status_code, 422)
        self.assertIn("house number", response.json()["error"])

    def test_editing_an_address_with_past_jobs_says_what_saving_does(self):
        url = reverse("address-edit", args=[self.address.pk])
        warning = "Jobs at this address show whatever you save here. If the customer moved, mark this address Previous and add a new one."
        self.assertNotContains(self.client.get(url), warning)
        self.book()  # A booked job ahead is not a past job.
        self.assertNotContains(self.client.get(url), warning)
        Appointment.objects.create(customer=self.customer, vehicle=self.vehicle, service_address=self.address, source=Appointment.Source.OWNER,
                                   scheduled_start=timezone.now() - datetime.timedelta(days=30), status=Appointment.Status.COMPLETED)
        self.assertContains(self.client.get(url), warning)


class VehicleCatalogTests(RecordsTestCase):
    """The catalog: a two-row model, a model with an optional third row, a
    pickup asked its cab, a motorcycle and a model year in the review queue."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.large = VehicleClass.objects.get(name="Large")
        cls.pickups = VehicleClass.objects.get(name="Light Pickups")
        cls.motorcycles = VehicleClass.objects.get(name="Motorcycles")
        cls.rav4 = add_model("Toyota", "RAV4", cls.crossover, 2)
        cls.highlander = add_model("Toyota", "Highlander", cls.large, None, ask_size=True)
        cls.tacoma = add_model("Toyota", "Tacoma", cls.pickups, None, ask_size=True)
        cls.rebel = add_model("Honda", "Rebel", cls.motorcycles, None, vehicle_type=VehicleModel.VehicleType.MOTORCYCLE)
        queued = VehicleModel.objects.create(make="Honda", model="Element", year_from=2019, year_to=2019, source=VehicleModel.Source.EPA)
        ModelYearClassification.objects.create(vehicle_model=queued, year=2019, method=ModelYearClassification.Method.REVIEW,
                                               in_review=True, review_reasons=["No rule matches"])

    def new(self, **data):
        data = {"year": 2019, "color": "white", "active": "on", **data}
        return self.client.post(reverse("vehicle-new", args=[self.customer.pk]), data)

    def part(self, url=None, **data):
        """The year, make, model and class part drawn again, as htmx asks."""
        return self.client.post(url or reverse("vehicle-new", args=[self.customer.pk]), {"part": "1", "color": "", **data}, headers=HX)

    def added(self, model):
        return self.customer.vehicles.get(model=model, color="white")

    def test_a_two_row_model_gets_its_class_and_size_and_is_linked(self):
        page = self.part(year=2019, make="Toyota", model="RAV4")
        self.assertContains(page, "Vehicle class: Medium, two rows</strong> (from the catalog)")
        self.new(make="Toyota", model="RAV4")
        rav4 = self.added("RAV4")
        self.assertEqual((rav4.vehicle_class, rav4.size_variant, rav4.vehicle_model), (self.crossover, self.two_rows, self.rav4))

    def test_an_optional_third_row_is_asked_and_the_answer_sets_the_size(self):
        page = self.part(year=2019, make="Toyota", model="Highlander")
        self.assertContains(page, '<label for="id_size_answer">Does it have a third row of seats?</label>', html=True)
        answered = self.part(year=2019, make="Toyota", model="Highlander", size_answer="3", shown_for="listed|2019|Toyota|Highlander")
        self.assertContains(answered, "Vehicle class: Large, three rows</strong>")
        self.new(make="Toyota", model="Highlander", size_answer="3")
        highlander = self.added("Highlander")
        self.assertEqual((highlander.vehicle_class, highlander.size_variant.label, highlander.vehicle_model), (self.large, "three rows", self.highlander))
        # Unanswered, the size is left to fill in.
        highlander.delete()
        self.new(make="Toyota", model="Highlander")
        self.assertIn("size variant", self.added("Highlander").missing_details)

    def test_a_pickup_is_asked_its_cab(self):
        page = self.part(year=2019, make="Toyota", model="Tacoma")
        self.assertContains(page, "Regular cab, or extended or crew cab?")
        self.new(make="Toyota", model="Tacoma", size_answer="1")
        tacoma = self.added("Tacoma")
        self.assertEqual((tacoma.vehicle_class, tacoma.size_variant.label), (self.pickups, "regular cab"))

    def test_a_motorcycle_takes_its_class_with_no_size(self):
        page = self.part(year=2019, make="Honda", model="Rebel")
        self.assertContains(page, "Vehicle class: Motorcycles</strong>")
        self.assertNotContains(page, "id_size_answer")
        self.new(make="Honda", model="Rebel")
        rebel = self.added("Rebel")
        self.assertEqual((rebel.vehicle_class, rebel.size_variant, rebel.vehicle_model), (self.motorcycles, None, self.rebel))
        self.assertEqual(rebel.missing_details, [])

    def test_a_model_year_in_the_review_queue_leaves_the_class_to_pick(self):
        page = self.part(year=2019, make="Honda", model="Element")
        self.assertContains(page, "This model year waits in the catalog&#x27;s review queue, so pick the class and size by hand.")
        self.assertContains(page, '<option value="" selected>---------</option>', count=2)
        self.new(make="Honda", model="Element")
        element = self.added("Element")
        self.assertEqual((element.vehicle_class, element.vehicle_model.model), (None, "Element"))
        element.delete()
        self.new(make="Honda", model="Element", vehicle_class=self.large.pk, size_variant=self.large.size_variants.get(value=2).pk)
        self.assertEqual(self.added("Element").vehicle_class, self.large)

    def test_a_year_before_the_catalog_is_typed_and_its_class_picked_by_hand(self):
        page = self.part(year=1979, make="Ford", model="Bronco", typed="1")
        self.assertContains(page, "The catalog starts with 1984 models, so pick the class and size by hand.")
        self.new(year=1979, make="Ford", model="Bronco", typed="1", vehicle_class=self.large.pk)
        bronco = self.added("Bronco")
        self.assertEqual((bronco.year, bronco.vehicle_class, bronco.vehicle_model), (1979, self.large, None))

    def test_a_vehicle_not_in_the_list_is_typed(self):
        page = self.part(year=2019, make="Toyota", model="RAV4", typed="1")
        self.assertContains(page, "Not in the catalog&#x27;s lists, so pick the class and size by hand.")
        self.assertContains(page, '<input id="id_model" name="model" value="RAV4"', html=False)
        self.assertContains(page, "Pick from the lists instead")
        # Typing doesn't draw the part again, so a save after typing is not refused.
        self.new(year=2018, make="Toyota", model="Rav 4", typed="1", shown_for="typed", vehicle_class=self.crossover.pk)
        self.assertEqual(self.added("Rav 4").vehicle_class, self.crossover)

    def test_a_manager_gives_another_class_as_the_vehicles_own_with_a_note(self):
        three_rows = self.crossover.size_variants.get(value=3)
        page = self.part(year=2019, make="Toyota", model="RAV4", own_class="on")
        self.assertContains(page, "Why it has its own class")
        response = self.new(make="Toyota", model="RAV4", own_class="on", vehicle_class=self.large.pk, size_variant=self.large.size_variants.get(value=3).pk)
        self.assertContains(response, "Say why it has its own class, such as lifted.")
        self.assertFalse(self.customer.vehicles.filter(model="RAV4", color="white").exists())
        self.new(make="Toyota", model="RAV4", own_class="on", vehicle_class=self.large.pk, size_variant=self.large.size_variants.get(value=3).pk, override_note="lifted")
        rav4 = self.customer.vehicles.get(model="RAV4", color="white")
        self.assertTrue(rav4.class_overridden)
        self.assertEqual((rav4.vehicle_class, rav4.size_variant.value, rav4.class_override_note, rav4.class_override_by), (self.large, 3, "lifted", self.owner_user))
        # Picking the catalog's own class and size is not an override.
        self.new(make="Toyota", model="RAV4", color="red", own_class="on", vehicle_class=self.crossover.pk, size_variant=self.two_rows.pk)
        self.assertFalse(self.customer.vehicles.get(color="red").class_overridden)
        self.assertNotEqual(three_rows, self.two_rows)

    def test_for_anyone_else_the_catalogs_class_is_read_only(self):
        self.client.force_login(self.helper_user)
        page = self.part(year=2019, make="Toyota", model="RAV4")
        self.assertContains(page, "Only a manager can give a vehicle another class than the catalog's.")
        self.assertNotContains(page, 'name="own_class"')
        self.assertNotContains(page, 'name="vehicle_class"')
        self.new(make="Toyota", model="RAV4", own_class="on", vehicle_class=self.large.pk, override_note="lifted")
        rav4 = self.customer.vehicles.get(model="RAV4", color="white")
        self.assertEqual((rav4.vehicle_class, rav4.class_overridden), (self.crossover, False))

    def test_changing_the_model_shows_the_old_class_beside_the_new_and_booked_jobs_keep_their_prices(self):
        job = self.book()
        prices = list(job.lines.values_list("description", "amount"))
        url = reverse("vehicle-edit", args=[self.vehicle.pk])
        page = self.part(url, year=2019, make="Toyota", model="Highlander", shown_for="listed|2019|Toyota|RAV4")
        self.assertContains(page, "Saved now as Medium, two rows. Saving changes it to Large. Booked jobs keep their quoted prices.")
        response = self.client.post(url, {"year": 2019, "make": "Toyota", "model": "Highlander", "size_answer": "2", "color": "blue", "active": "on",
                                          "shown_for": "listed|2019|Toyota|Highlander"}, follow=True)
        self.assertContains(response, "Its class is now Large, two rows; booked jobs keep their quoted prices.")
        self.vehicle.refresh_from_db()
        self.assertEqual((self.vehicle.vehicle_class, self.vehicle.size_variant.value, self.vehicle.vehicle_model), (self.large, 2, self.highlander))
        self.assertEqual(list(job.lines.values_list("description", "amount")), prices)

    def test_a_save_drawn_for_another_vehicle_is_shown_again_to_check(self):
        response = self.client.post(reverse("vehicle-edit", args=[self.vehicle.pk]), {
            "year": 2019, "make": "Toyota", "model": "Highlander", "color": "blue", "active": "on", "shown_for": "listed|2019|Toyota|RAV4",
        })
        self.assertContains(response, "The year, make or model changed. Check the vehicle class, then save again.")
        self.vehicle.refresh_from_db()
        self.assertEqual(self.vehicle.model, "RAV4")

    def test_an_unchanged_vehicle_keeps_its_own_class_until_the_differences_screen(self):
        Vehicle.objects.filter(pk=self.vehicle.pk).update(vehicle_class=self.large, size_variant=self.large.size_variants.get(value=2))
        url = reverse("vehicle-edit", args=[self.vehicle.pk])
        self.assertContains(self.client.get(url), "The catalog now gives Medium.")
        self.client.post(url, {"year": 2019, "make": "Toyota", "model": "RAV4", "color": "green", "active": "on"})
        self.vehicle.refresh_from_db()
        self.assertEqual((self.vehicle.color, self.vehicle.vehicle_class), ("green", self.large))

    def test_entering_a_year_clears_confirm_year(self):
        unknown = Vehicle.objects.create(customer=self.customer, make="Toyota", model="RAV4", color="gray",
                                         vehicle_class=self.crossover, size_variant=self.two_rows, confirm_year=True)
        self.client.post(reverse("vehicle-edit", args=[unknown.pk]), {"year": 2019, "make": "Toyota", "model": "RAV4", "color": "gray", "active": "on"})
        unknown.refresh_from_db()
        self.assertEqual((unknown.year, unknown.confirm_year, unknown.vehicle_model), (2019, False, self.rav4))
