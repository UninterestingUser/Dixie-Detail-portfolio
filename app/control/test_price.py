"""The Price tab (decision 0155): the quick price check matches the website's
quote for the same choices, hands off to Check availability, and the tab
links the catalog, the classification queue, gift cards and the pricebook."""

import re
from decimal import Decimal
from html import unescape
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.urls import reverse

from geo.fixtures import FakeServices
from publicapi.testing import CLEVELAND, ApiTestCase
from staff.models import StaffMember
from vehicles.models import ModelYearClassification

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
        return self.control.get(reverse("price"), {key: value for key, value in choices.items() if value is not None})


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
                self.assertContains(page, f'<td class="amount" data-price>{money(quote["total_before_tax"])}</td>', html=False)
                for line in quote["lines"]:
                    self.assertContains(page, f'<td>{line["description"]}</td><td class="amount">{money(line["amount"])}</td>')
                # The quote's time on site is for the service's default crew.
                search = page.context["search"]
                self.assertEqual(search.job.time_on_site.total_minutes, quote["time_on_site_minutes"])
                self.assertContains(page, f'<dd data-one-person>{duration(search.one_person)}</dd>')
                self.assertContains(page, f'<dd data-two-people>{duration(search.two_people)}</dd>')
                self.assertLess(search.two_people, search.one_person)

    def test_the_size_question_only_when_the_catalog_cant_settle_it(self):
        page = self.control.get(reverse("price"), {"year": 2019, "make": "Toyota", "model": "Highlander"})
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

    def test_check_availability_opens_with_the_same_choices(self):
        page = self.check(add_ons=self.seats.pk)
        link = unescape(re.search(r'<a class="button wide-button" href="([^"]+)">Check availability</a>', page.content.decode()).group(1))
        self.assertEqual(urlsplit(link).path, reverse("check-availability"))
        choices = parse_qs(urlsplit(link).query)
        self.assertEqual(choices["model"], ["RAV4"])
        self.assertEqual(choices["service"], [str(self.full_detail.pk)])
        self.assertEqual(choices["add_ons"], [str(self.seats.pk)])
        availability = self.control.get(link)
        search = availability.context["search"]
        self.assertEqual((search.service, search.level, search.chosen_add_ons), (self.full_detail, 1, [self.seats]))
        self.assertIsNotNone(search.days)

    def test_the_htmx_answer_is_just_the_check(self):
        page = self.control.get(reverse("price"), {"year": 2019}, headers={"HX-Request": "true"})
        self.assertNotContains(page, "<html")
        self.assertContains(page, "<option>Toyota</option>")


class PriceTabLinkTests(PriceTabTestCase):
    def test_each_link(self):
        page = self.control.get(reverse("price"))
        html = page.content.decode()
        self.assertIn(f'<form method="get" action="{reverse("catalog")}"', html)
        for name in ("review-queue", "rules", "vehicle-classes", "differences", "approvals", "gift-cards", "gift-card-sell"):
            self.assertIn(f'href="{reverse(name)}"', html, name)
        self.assertIn(f'<form method="post" action="{reverse("gift-card-find")}"', html)
        self.assertIn(f'<div class="actions"><a class="button primary" href="{reverse("pricebook")}">Pricebook</a></div>', html)
        for name in ("catalog", "review-queue", "rules", "vehicle-classes", "differences", "approvals", "gift-cards", "gift-card-sell"):
            with self.subTest(name=name):
                self.assertEqual(self.control.get(reverse(name)).status_code, 200)
        self.assertEqual(self.control.get(reverse("pricebook"), follow=True).status_code, 200)

    def test_the_catalog_search_opens_the_models_facts_and_class(self):
        page = self.control.get(reverse("catalog"), {"year": 2019, "make": "Toyota", "model": "RAV4"})
        self.assertContains(page, "2019 Toyota RAV4")
        self.assertContains(page, "<strong>Medium</strong>")

    def test_the_queue_line_counts_the_models_waiting(self):
        self.assertContains(self.control.get(reverse("price")), "No models waiting to be classified")
        ModelYearClassification.objects.filter(vehicle_model=self.rav4).update(in_review=True)
        self.assertContains(self.control.get(reverse("price")), "1 model waiting to be classified")

    def test_the_gift_card_line_shows_the_outstanding_total(self):
        self.assertContains(self.control.get(reverse("price")), "$0.00 outstanding")
