"""The price on Price & book (decisions 0155 and 0180): it matches the
website's quote for the same choices, and the engine's own answers across
classes, conditions and add-ons, with the days the availability check gives;
a class or condition with no set price; an address looked up once; and a
suggestion picked from Google."""

import datetime
import re
from decimal import Decimal
from html import unescape
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from customers.models import Customer
from geo.fixtures import FakeServices
from geo.google import quota_day
from geo.models import ApiUsage, LocationSettings
from pricebook.models import PricebookVersion, Service
from pricebook.pricing import NotPriced, price_job
from publicapi.testing import CLEVELAND, ApiTestCase
from scheduling import availability
from scheduling.models import CONTROL_APP, SchedulingSettings
from staff.models import StaffMember
from vehicles.models import VehicleClass

from .fixtures import TailnetClient
from .templatetags.control import duration, money


class PriceTabTestCase(ApiTestCase):
    """The website's catalog and pricebook (ApiTestCase), with the owner
    signed in to the control app."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.owner_user = get_user_model().objects.create_user("owner", password="an-invented-password-1")
        StaffMember.objects.create(name="Owner Person", role=StaffMember.Role.OWNER, user=cls.owner_user)

    def setUp(self):
        super().setUp()
        self.control = TailnetClient()
        self.control.force_login(self.owner_user)

    def check(self, **params):
        choices = {"year": 2019, "make": "Toyota", "model": "RAV4", "service": self.full_detail.pk, "condition_level": 1}
        choices.update(params)
        return self.control.get(reverse("check-availability"), {key: value for key, value in choices.items() if value is not None})


class QuickPriceTests(PriceTabTestCase):
    def test_the_price_and_times_match_the_websites_quote(self):
        seats = self.seats
        for service, extra, api_extra in (
            (self.full_detail, {"condition_level": 1}, {"condition": 1}),
            (self.full_detail, {"condition_level": 2, "add_ons": seats.pk}, {"condition": 2, "add_ons": [seats.pk]}),
            (self.exterior, {"condition_level": None}, {}),
        ):
            with self.subTest(service=service.name, extra=extra):
                body = {"vehicle": {"year": 2019, "make": "Toyota", "model": "RAV4"}, "service": service.pk, **api_extra}
                quote = self.client.post_json("quotes", body).json()
                page = self.check(service=service.pk, **extra)
                self.assertEqual(page.context["search"].job.total_before_tax, Decimal(quote["total_before_tax"]))
                self.assertContains(page, f'<strong class="mid" data-price>{money(quote["total_before_tax"])}</strong>', html=False)
                for line in quote["lines"] if len(quote["lines"]) > 1 else []:
                    self.assertContains(page, f'<td>{line["description"]}</td><td class="amount">{money(line["amount"])}</td>')
                # The quote's time on site is for the service's default crew.
                search = page.context["search"]
                self.assertEqual(search.job.time_on_site.total_minutes, quote["time_on_site_minutes"])
                self.assertContains(page, f'<td class="amount" data-one-person>{duration(search.one_person)}</td>')
                self.assertContains(page, f'<td class="amount" data-two-people>{duration(search.two_people)}</td>')
                self.assertLess(search.two_people, search.one_person)

    def test_the_size_question_only_when_the_catalog_cant_settle_it(self):
        page = self.control.get(reverse("check-availability"), {"year": 2019, "make": "Toyota", "model": "Highlander"})
        self.assertContains(page, 'name="size"')
        self.assertNotContains(page, 'name="service"')
        quote = self.client.post_json("quotes", {"vehicle": {"year": 2019, "make": "Toyota", "model": "Highlander"},
                                                 "service": self.exterior.pk, "size": 3}).json()
        page = self.check(model="Highlander", size=3, service=self.exterior.pk, condition_level=None)
        self.assertEqual(page.context["search"].job.total_before_tax, Decimal(quote["total_before_tax"]))

    def test_the_price_with_tax_for_an_address_matches_the_website(self):
        place = self.place(CLEVELAND)
        quote = self.client.post_json("quotes", {"vehicle": {"year": 2019, "make": "Toyota", "model": "RAV4"},
                                                 "service": self.full_detail.pk, "condition": 1, "place": place["place"]}).json()
        with FakeServices(census={"100 Example St NW": "census_cleveland.json"}).patch():
            page = self.check(street="100 Example St NW", zip="37311")
        search = page.context["search"]
        self.assertEqual(search.tax.sales_tax, Decimal(quote["sales_tax"]["amount"]))
        self.assertEqual(search.total_with_tax, Decimal(quote["total"]))
        self.assertContains(page, f'<td class="amount" data-price-with-tax>{money(quote["total"])}</td>')

    def test_nothing_is_saved(self):
        from pricebook.models import Quote

        before = Quote.objects.count()
        self.check()
        self.assertEqual(Quote.objects.count(), before)

    def test_the_old_price_address_opens_it_with_the_same_choices(self):
        choices = {"year": 2019, "make": "Toyota", "model": "RAV4", "service": self.full_detail.pk, "condition_level": 1, "add_ons": self.seats.pk}
        search = self.control.get(reverse("price"), choices, follow=True).context["search"]
        self.assertEqual((search.service, search.level, search.chosen_add_ons), (self.full_detail, 1, [self.seats]))
        self.assertIsNotNone(search.job)
        self.assertIsNotNone(search.to_place)

    def test_the_htmx_answer_is_just_the_form(self):
        page = self.control.get(reverse("check-availability"), {"year": 2019}, headers={"HX-Request": "true"})
        self.assertNotContains(page, "<html")
        self.assertContains(page, "<option>Toyota</option>")
        self.assertIn("HX-Request", page["Vary"])

    def test_the_catalog_search_opens_the_models_facts_and_class(self):
        page = self.control.get(reverse("catalog"), {"year": 2019, "make": "Toyota", "model": "RAV4"})
        self.assertContains(page, "2019 Toyota RAV4")
        self.assertContains(page, "<strong>Medium</strong>")


class SameAsBeforeTests(PriceTabTestCase):
    """The price, the times and the days, against the functions the two old
    screens called, for a range of classes, conditions, add-ons and crews."""

    def test_the_price_and_the_times(self):
        checked = 0
        for vehicle_class in VehicleClass.objects.offered().exclude(booking=VehicleClass.Booking.QUOTE):
            sizes = list(vehicle_class.size_variants.filter(active=True)) or [None]
            for service in Service.objects.filter(name__in=("Full Detail", "Interior Only", "Exterior Only", "Monthly Maintenance")):
                for level, add_ons, crew in ((1, [], None), (2, [self.seats], 2)):
                    if service.name not in ("Full Detail", "Interior Only"):
                        level = None
                    if add_ons and not set(PricebookVersion.current().add_on_ids_for(service)) >= {self.seats.pk}:
                        add_ons = []
                    size = sizes[-1]
                    try:
                        prices = [price_job(service, vehicle_class, size_variant=size, condition_level=level, add_ons=add_ons, crew_size=people) for people in (None, 1, 2)]
                    except NotPriced:
                        continue
                    page = self.control.get(reverse("check-availability"), {
                        "by_class": 1, "vehicle_class": vehicle_class.pk, "size": size.value if size else "", "service": service.pk,
                        "condition_level": level or "", "add_ons": [add_on.pk for add_on in add_ons], "crew_size": crew or ""})
                    search = page.context["search"]
                    with self.subTest(vehicle_class=vehicle_class.name, service=service.name, level=level, crew=crew):
                        self.assertEqual(search.job.total_before_tax, prices[0].total_before_tax)
                        self.assertEqual([(line.description, line.amount) for line in search.job.lines], [(line.description, line.amount) for line in prices[0].lines])
                        self.assertEqual((search.one_person, search.two_people), tuple(price.time_on_site.total_minutes for price in prices[1:]))
                        placed = booking.job_to_place(booking.JobInputs(service, vehicle_class, size, level, add_ons, crew_size=crew), timezone.localdate())
                        self.assertEqual(search.to_place, placed)
                        checked += 1
        self.assertGreater(checked, 20)

    def test_the_days_in_batches_are_the_whole_list_and_end_at_the_window(self):
        settings = SchedulingSettings.get()
        settings.website_window, settings.control_app_window, settings.control_app_window_unit = 30, 45, "days"
        settings.save()
        with mock.patch("control.open_days.availability.open_times", side_effect=availability.open_times) as asked:
            page = self.check(add_ons=self.seats.pk, crew_size=2)
            found, loads = page.content.decode(), 0
            while more := re.search(r'class="day-more" hx-get="([^"]+)"', page.content.decode()):
                page = self.control.get(unescape(more[1]), headers={"HX-Request": "true"})
                self.assertNotContains(page, "<form")
                found += page.content.decode()
                loads += 1
        self.assertEqual(loads, 3)
        self.assertTrue(all((call.args[2] - call.args[1]).days <= 13 for call in asked.call_args_list))
        self.assertContains(page, "That's the last day to book.")
        # V1's call: every day at once.
        today = timezone.localdate()
        last = SchedulingSettings.get().last_bookable_date(today, CONTROL_APP)
        self.assertEqual(last, today + datetime.timedelta(days=45))
        job = booking.job_to_place(booking.JobInputs(self.full_detail, self.medium, self.medium.size_variants.get(value=2), 1, [self.seats], crew_size=2), today)
        whole = [(day.date.isoformat(), [f"{slot.local_time:%H:%M}" for slot in day.open_slots]) for day in availability.open_times(job, today, last, channel=CONTROL_APP)]
        shown = []
        for row in re.findall(r'<li class="day-row.*?</li>', found, re.S):
            links = [parse_qs(urlsplit(unescape(link)).query) for link in re.findall(r'<a class="slot available" href="([^"]+)"', row)]
            override = parse_qs(urlsplit(unescape(re.search(r'<a class="slot override" href="([^"]+)"', row).group(1))).query)
            self.assertTrue(all(link["date"] == override["date"] for link in links))
            shown.append((override["date"][0], [link["time"][0] for link in links]))
        self.assertEqual(shown, whole)


class CustomPriceTests(PriceTabTestCase):
    def test_a_condition_with_no_set_price_goes_to_the_booking(self):
        page = self.check(condition_level=3)
        self.assertContains(page, "Custom price")
        self.assertNotContains(page, "day-row")
        self.assertNotContains(page, "by hand")
        link = unescape(re.search(r'<a class="button primary wide-button" href="([^"]+)">Book</a>', page.content.decode()).group(1))
        step = self.control.get(link)
        self.assertContains(step, "Full Detail · 2019 Toyota RAV4 · Custom price")
        customer = Customer.objects.create(first_name="Lee", last_name="Sample", mobile="4235550177")
        form = self.control.get(f"{reverse('appointment-new', args=[customer.pk])}?{urlsplit(link).query}").context["form"]
        self.assertEqual((form.initial["service"], form.initial["condition_level"]), (self.full_detail.pk, 3))

    def test_a_class_with_no_set_price_does_too(self):
        page = self.control.get(reverse("check-availability"), {"year": 2021, "make": "Ford", "model": "Transit 250"})
        self.assertEqual(self.vans.booking, VehicleClass.Booking.QUOTE)
        self.assertContains(page, "Custom price")
        self.assertNotContains(page, 'name="service"')
        link = unescape(re.search(r'<a class="button primary wide-button" href="([^"]+)">Book</a>', page.content.decode()).group(1))
        customer = Customer.objects.create(first_name="Lee", last_name="Sample", mobile="4235550177")
        initial = self.control.get(f"{reverse('appointment-new', args=[customer.pk])}?{urlsplit(link).query}").context["form"].initial
        # The condition that has the boxes for the price and the time.
        self.assertEqual((initial["vehicle_class"], initial["condition_level"]), (self.vans.pk, 3))


@override_settings(GOOGLE_MAPS_CONTROL_KEY="made-up-browser-key-for-tests", GOOGLE_MAPS_SERVER_KEY="made-up-google-key-for-tests")
class AddressTests(PriceTabTestCase):
    def setUp(self):
        super().setUp()
        self.fake = FakeServices(places={CLEVELAND: "place_cleveland.json"}, census={"100 Example St NW": "census_cleveland.json"})
        patcher = self.fake.patch()
        patcher.start()
        self.addCleanup(patcher.stop)

    def census_calls(self):
        return len(self.fake.urls("https://geocoding.geo.census.gov/"))

    def pick(self):
        return self.control.post(reverse("address-place-new"), {"place_id": CLEVELAND, "session_token": "a-made-up-session-token"})

    def more(self, page):
        link = re.search(r'class="day-more" hx-get="([^"]+)"', page.content.decode()).group(1)
        return self.control.get(unescape(link), headers={"HX-Request": "true"})

    def test_a_typed_address_is_looked_up_once_for_the_tax_the_drive_and_every_batch(self):
        page = self.check(street="100 Example St NW", zip="37311")
        self.assertIsNotNone(page.context["search"].to_place.point)
        with mock.patch("control.open_days.availability.open_times", side_effect=availability.open_times) as asked:
            self.more(self.more(page))
            self.check(street="100 Example St NW", zip="37311", condition_level=2)
        self.assertEqual({call.args[0].point for call in asked.call_args_list}, {page.context["search"].to_place.point})
        self.assertEqual(self.census_calls(), 1)

    def test_an_address_not_found_says_so_and_is_not_asked_for_again_by_the_batches(self):
        page = self.check(street="999 Nowhere Ln", zip="37311")
        self.assertContains(page, "That address wasn&#x27;t found.")
        self.assertContains(page, "day-row")
        self.assertContains(page, '<details class="fold" open>')
        self.more(self.more(page))
        self.assertEqual(self.census_calls(), 1)
        # A new choice asks again.
        self.check(street="999 Nowhere Ln", zip="37311", condition_level=2)
        self.assertEqual(self.census_calls(), 2)

    def test_a_picked_suggestion_gives_the_tax_with_no_second_lookup(self):
        answer = self.pick().json()
        self.assertEqual((answer["line1"], answer["city"], answer["state"], answer["zip_code"]), ("100 Example St NW", "Cleveland", "TN", "37311"))
        self.assertIn("Bradley County, tax: Cleveland 9.75%", answer["summary"])
        page = self.check(street=answer["line1"], zip=answer["zip_code"], place_id=CLEVELAND)
        self.assertContains(page, "Bradley County · 9.75% tax")
        self.assertEqual(page.context["search"].tax.jurisdiction.name, "Cleveland")
        self.assertEqual(self.census_calls(), 0)
        usage = ApiUsage.objects.get(api=ApiUsage.Api.PLACE_DETAILS, day=quota_day())
        self.assertEqual((usage.calls, usage.public_calls), (1, 0))

    def test_a_pick_then_changed_is_a_typed_address_again(self):
        self.pick()
        self.check(street="100 Example St NW", zip="37312", place_id=CLEVELAND)
        self.assertEqual(self.census_calls(), 1)

    def test_with_the_cap_reached_or_google_down_the_address_is_typed(self):
        self.assertContains(self.check(), "data-places-key")
        self.fake.places = {}
        self.assertEqual(self.pick().status_code, 503)
        ApiUsage.objects.update_or_create(api=ApiUsage.Api.PLACE_DETAILS, day=quota_day(), defaults={"calls": LocationSettings.get().place_details_daily_cap})
        page = self.check(street="100 Example St NW", zip="37311")
        self.assertNotContains(page, "data-places-key")
        self.assertEqual(self.pick().status_code, 503)
        self.assertContains(page, "9.75% tax")

    def test_the_lookup_needs_a_sign_in(self):
        self.control.logout()
        self.assertEqual(self.pick().status_code, 302)
        self.assertEqual(self.fake.calls, [])
