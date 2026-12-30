"""Promotions on the website (decision 0189): the regular and the sale price,
a quote that keeps its promotion until it expires, and an offline request
priced as of when it was sent. Every name and amount is made up."""

import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone

from appointments.models import Appointment
from pricebook.models import Service
from promotions.models import Promotion

from . import decisions
from .models import TimeRequest
from .test_quote_requests import TimeRequestTests
from .testing import ApiTestCase, eastern, open_day

PERCENT, DOLLARS = Promotion.Kind.PERCENT_OFF, Promotion.Kind.AMOUNT_OFF


def sale(services, value="20", kind=PERCENT, starts=None, ends=None, name="Invented Sale"):
    today = timezone.localdate()
    promotion = Promotion.objects.create(name=name, kind=kind, value=Decimal(value), starts_on=starts or today, ends_on=ends or today)
    promotion.services.set(services)
    return promotion


class SalePriceTests(ApiTestCase):
    def cells(self):
        """{service name: (price, sale price)} for a two-row Medium, and its from price."""
        self.answer = self.client.get_api("services").json()
        return {service["name"]: next(((cell["price"], cell["sale_price"]) for cell in service["prices"]
                                       if cell["class_id"] == self.medium.pk and cell["size"] in (2, None)), None) for service in self.answer["services"]}

    def test_both_prices_are_sent_and_from_prices_stay_regular(self):
        self.cells()
        regular = [service["from_price"] for service in self.answer["services"]] + [item["from_price"] for item in self.answer["classes"]]
        sale([self.full_detail, self.seats])
        cells = self.cells()
        self.assertEqual((cells["Full Detail"], cells["Seat Extraction"], cells["Exterior Only"][1]), (("250.00", "200.00"), ("80.00", "64.00"), None))
        self.assertEqual([service["from_price"] for service in self.answer["services"]] + [item["from_price"] for item in self.answer["classes"]], regular)

    def test_dollars_show_on_an_add_on_only_when_nothing_else_can_take_them(self):
        promotion = sale([self.full_detail, self.seats], "15", DOLLARS)
        cells = self.cells()
        self.assertEqual((cells["Full Detail"][1], cells["Seat Extraction"][1]), ("235.00", None))
        promotion.services.set([self.seats])
        self.assertEqual(self.cells()["Seat Extraction"][1], "65.00")

    def test_each_sale_price_comes_with_the_name_of_the_sale_it_is_from(self):
        sale([self.full_detail, self.seats])
        sale([self.full_detail], "30", name="Better Sale")
        names = {service["name"]: {(cell["sale_price"] is None, cell["sale_name"]) for cell in service["prices"]}
                 for service in self.client.get_api("services").json()["services"]}
        self.assertEqual(names["Full Detail"], {(False, "Better Sale")})
        self.assertEqual(names["Seat Extraction"], {(False, "Invented Sale")})
        self.assertEqual({found for name, cells in names.items() if name not in ("Full Detail", "Seat Extraction") for found in cells}, {(True, None)})

    def test_a_sale_starts_and_ends_at_midnight_eastern(self):
        day = timezone.localdate() + datetime.timedelta(days=1)
        sale([self.full_detail], starts=day, ends=day)
        midnight = eastern(day, 0)
        for moment, price in ((midnight - datetime.timedelta(seconds=20), None), (midnight, "200.00"),
                              (eastern(day, 23, 59), "200.00"), (midnight + datetime.timedelta(days=1, hours=1), None)):
            with self.subTest(moment=moment), self.now(moment):
                response = self.client.get_api("services")
                self.assertEqual(self.cells()["Full Detail"][1], price)
                # Kept no longer than until midnight.
                left = datetime.datetime.fromisoformat(self.answer["sale_prices_until"]) - moment
                self.assertLessEqual(int(response["Cache-Control"].removeprefix("public, max-age=")), min(300, left.total_seconds()))


class QuoteTests(ApiTestCase):
    def test_the_quote_has_the_promotions_line_by_name(self):
        sale([self.full_detail])
        answer = self.quote(add_ons=[self.seats.pk], place=self.place()["place"])
        self.assertEqual(answer["lines"][-1], {"kind": "promotion", "description": "Invented Sale", "amount": "-50.00"})
        self.assertEqual((answer["total_before_tax"], answer["sales_tax"]["amount"]), ("280.00", "27.30"))

    @override_settings(QUOTE_LIFETIME_MINUTES=60)
    def test_a_quote_keeps_its_promotion_until_it_expires(self):
        today = timezone.localdate()
        promotion = sale([self.full_detail])
        place = self.place()["place"]
        with self.now(eastern(today, 23, 50)):
            kept, late = self.quote(place=place), self.quote(place=place)
        # The last open time: past midnight, the first may be too soon.
        times = self.client.get_api("open-times", {"quote": kept["number"], "days": 31}).json()
        start = [datetime.datetime.fromisoformat(slot["start"]) for day in times["days"] for slot in day["times"]][-1]
        # Ended and edited since, and past midnight: the quote still books.
        with self.now(eastern(today + datetime.timedelta(days=1), 0, 20)):
            promotion.value, promotion.active = Decimal("5"), False
            promotion.save()
            response = self.client.post_json("bookings", self.booking_body(kept, start))
            self.assertEqual(response.status_code, 201, response.content)
            self.assertEqual(response.json()["summary"]["total_before_tax"], "200.00")
            self.assertEqual(Appointment.objects.get().total_before_tax, Decimal("200.00"))
        with self.now(eastern(today + datetime.timedelta(days=1), 1, 0)):
            response = self.client.post_json("bookings", self.booking_body(late, start))
        self.assertEqual((response.status_code, response.json()["error"]), (409, "quote_expired"))
        self.assertEqual(response.json()["quote"]["total_before_tax"], "250.00")

    def test_a_fresh_quote_for_another_day_keeps_the_quoted_promotion(self):
        from publicapi import quotes

        promotion = sale([self.full_detail])
        web = quotes.find_quote(self.quote()["number"])
        promotion.value = Decimal("50")
        promotion.save()
        sale([self.full_detail], "60", name="Later Sale")
        self.assertEqual(quotes.reissue(web, on=open_day(9)).quote.total_before_tax, Decimal("200.00"))


class OfflineTests(ApiTestCase):
    body, send = TimeRequestTests.body, TimeRequestTests.send

    def request(self, sent, arrives):
        with self.now(arrives):
            self.send(self.body(submitted_at=sent.isoformat(), condition=1, add_ons=[]))
        return TimeRequest.objects.latest("pk")

    def test_it_gets_the_promotions_running_when_it_was_sent(self):
        today = timezone.localdate()
        promotion = sale([self.full_detail], ends=today)
        sent = eastern(today, 23, 55)
        Promotion.history.update(history_date=eastern(today, 9))
        tomorrow = today + datetime.timedelta(days=1)
        item = self.request(sent, eastern(tomorrow, 6))
        self.assertEqual(item.quote.total_before_tax, Decimal("200.00"))
        late = self.request(eastern(tomorrow, 0, 1), eastern(tomorrow, 6))
        self.assertEqual(late.quote.total_before_tax, Decimal("250.00"))
        # Booked later, after the sale was edited, for a day long past it.
        with self.now(eastern(tomorrow, 10)):
            promotion.value = Decimal("5")
            promotion.save()
            user = get_user_model().objects.create_user("owner", password="an-invented-password-1")
            job, _ = decisions.book_time_request(item, eastern(open_day(9), 8), user, may_override=True, override_reason="Invented")
        self.assertEqual(job.total_before_tax, Decimal("200.00"))

    def test_a_clock_ahead_of_the_servers_gets_no_sale_early(self):
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)
        sale([self.full_detail], starts=tomorrow, ends=tomorrow)
        self.assertEqual(self.request(eastern(tomorrow, 8), timezone.now()).quote.total_before_tax, Decimal("250.00"))


class MaintenanceTests(ApiTestCase):
    def test_a_plan_is_never_on_the_website(self):
        sale([Service.objects.get(name="Monthly Maintenance")])
        self.assertTrue(all(cell["sale_price"] is None for service in self.client.get_api("services").json()["services"] for cell in service["prices"]))
