"""A quote request's price and booking (decision 0186): the pricebook's
prices beside the price box, the saved price as a card, its open days, and
"Quoted, not booked" on Alerts until it is booked or declined. Every name
and number is made up."""

import datetime
import re
from unittest import mock

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from messaging.models import Message
from notifications import notify
from publicapi.models import QuoteRequest
from publicapi.testing import eastern, open_day
from scheduling.models import CONTROL_APP, RuleOverride, SchedulingSettings

from . import action_items
from . import test_website_bookings as bookings
from .fixtures import TailnetClient

SAVED = "Quote saved. Contact the customer and book a date below."


class QuotedTestCase(bookings.ControlTestCase):
    send, price, book = (getattr(bookings.QuoteRequestScreenTests, name) for name in ("send", "price", "book"))

    def quoted(self, **changes):
        item = self.send(photos=0, **changes)
        self.assertEqual(self.price(item).status_code, 302)
        item.refresh_from_db()
        return item

    def url(self, item, name="quote-request"):
        return reverse(name, args=[item.pk])

    def html(self, item, client=None):
        return (client or self.tailnet).get(self.url(item)).content.decode()

    def staff(self):
        client = TailnetClient()
        client.force_login(get_user_model().objects.create_user("helper", password="an-invented-password-1"))
        return client

    def pick(self, item, start, reason="", client=None):
        """What the screen posts for a time in the list, or an Override's with a reason."""
        local = timezone.localtime(start)
        day, clock = local.date().isoformat(), f"{local:%H:%M}"
        value = f"override-{day}" if reason is not None and reason != "" else f"{day}T{clock}"
        return (client or self.tailnet).post(self.url(item, "quote-request-book"), {
            "start": value, "book-date": day, "book-time": clock, "book-override_reason": reason})

    def kinds(self):
        return [item.kind for item in action_items.items(self.user)]


class LevelPriceTests(QuotedTestCase):
    def rows(self, item):
        html = self.html(item)
        table = re.search(r'<table class="lines level-prices".*?</table>', html, re.S)
        return re.findall(r"<tr><td>(.*?)</td><td>(.*?)</td><td class=\"amount\">(.*?)</td></tr>", table[0]) if table else []

    def request(self, add_ons=()):
        return self.send(photos=0, vehicle={"year": 2019, "make": "Toyota", "model": "RAV4"}, condition=3, add_ons=[add_on.pk for add_on in add_ons])

    def test_a_row_for_each_condition_with_a_price_lowest_first(self):
        from pricebook.models import Service
        from pricebook.pricing import price_job

        from .templatetags.control import duration, money

        for add_ons in ([], [Service.objects.get(name="Seat Extraction")]):
            with self.subTest(add_ons=add_ons):
                item = self.request(add_ons)
                expected = []
                for level, words in ((1, "1: Regular"), (2, "2: +10%")):
                    job = price_job(self.full_detail, item.vehicle_class, size_variant=item.size_variant, condition_level=level, add_ons=add_ons, allow_any_add_on=True)
                    expected.append((words, duration(job.time_on_site.total_minutes), money(job.total_before_tax)))
                self.assertEqual(self.rows(item), expected)
                html = self.html(item)
                self.assertLess(html.index("level-prices"), html.index('name="price-amount"'))
                self.assertEqual("add-ons included" in html, bool(add_ons))
                item.delete()

    def test_none_for_a_full_size_van(self):
        self.assertEqual(self.rows(self.send(photos=0)), [])

    def test_the_preferred_days_say_so(self):
        self.assertIn("Preferred days: Tue or Wed, mornings", self.html(self.send(photos=0, preferred_days="Tue or Wed, mornings")))
        self.assertNotIn("Preferred days", self.html(self.send(photos=0, preferred_days="", mobile="4235550161")))


class SavedPriceTests(QuotedTestCase):
    def test_saved_it_closes_to_a_card_with_its_buttons_and_the_days(self):
        item = self.send(photos=0)
        self.assertNotIn('id="book"', self.html(item))
        page = self.tailnet.post(self.url(item, "quote-request-price"), {
            "price-service": self.full_detail.pk, "price-vehicle_class": self.vans.pk, "price-amount": "425.00",
            "price-time_on_site_minutes": 360, "price-crew": [self.owner.pk]}, follow=True)
        self.assertContains(page, SAVED)
        item.refresh_from_db()
        html = page.content.decode()
        card = html.split('id="price"')[1].split("</section>")[0]
        for words in ("$425.00", f"${item.quote.total:,.2f}", "6 hours", self.owner.name):
            self.assertIn(words, card)
        places = [card.index(part) for part in ("</table>", ">Change price</a>", ">Decline</a>", "The customer isn’t contacted automatically.", 'id="change-price"')]
        self.assertEqual(places, sorted(places))
        self.assertIn('class="change-price"', card)
        self.assertLess(html.index('id="price"'), html.index('id="book"'))
        # The request's date and time boxes are gone; the days have the times.
        self.assertNotIn('type="date"', html)
        self.assertIn('name="start"', html)

    def test_changed_it_is_a_new_quote_and_a_mistake_opens_the_form(self):
        item = self.quoted()
        first = item.quote
        form = self.html(item).split('id="change-price"')[1]
        self.assertIn('value="425.00"', form)
        self.assertIn('<option value="360" selected>', form)
        self.assertRegex(form, rf'value="{self.owner.pk}" id="id_price-crew_\d" checked')
        page = self.price(item, amount="")
        self.assertEqual(page.status_code, 422)
        self.assertIn('class="change-price is-open"', page.content.decode())
        self.assertEqual(self.price(item, amount="450.00", minutes=420).status_code, 302)
        item.refresh_from_db()
        self.assertNotEqual(item.quote, first)
        self.assertEqual(self.pick(item, eastern(open_day(4), 8)).status_code, 302)
        item.refresh_from_db()
        self.assertEqual((item.appointment.quote, item.appointment.time_on_site_minutes), (item.quote, 420))

    def test_the_status_says_quoted(self):
        item = self.quoted()
        self.assertIn("<strong>Quoted</strong>", self.html(item))
        self.assertContains(self.tailnet.get(reverse("requests")), '<span class="badge">Quoted</span>')
        for url in (reverse("requests"), self.url(item)):
            self.assertNotContains(self.tailnet.get(url), "Price sent")


class DaysTests(QuotedTestCase):
    def test_the_times_are_for_the_saved_quote_at_its_address(self):
        from appointments.booking import job_from_quote

        item = self.quoted()
        with mock.patch("control.request_views.day_batch", return_value=([], None)) as batch:
            self.html(item)
        job = batch.call_args.args[0]
        self.assertEqual(job, job_from_quote(item.quote, item.service_address))
        self.assertEqual(job.minutes, 360)

    def test_later_days_load_up_to_the_control_apps_window(self):
        item = self.quoted()
        later = re.compile(r'hx-get="([^"]*\?after=[^"]*)"')
        html, days = self.html(item), []
        for _ in range(60):
            days += re.findall(r'id="override-([\d-]+)"', html)
            if not (more := later.search(html)):
                break
            html = self.tailnet.get(more[1], headers={"HX-Request": "true"}).content.decode()
            self.assertNotIn("<html", html)
        self.assertIn("the last day to book", html)
        last = SchedulingSettings.get().last_bookable_date(timezone.localdate(), CONTROL_APP)
        self.assertEqual((days[0], days[-1], len(days)), (timezone.localdate().isoformat(), last.isoformat(), len(set(days))))

    def test_booked_from_the_list(self):
        item = self.quoted()
        start = eastern(open_day(4), 8)
        self.assertIn(f'value="{open_day(4)}T08:00"', self.html(item))
        response = self.pick(item, start)
        item.refresh_from_db()
        self.assertRedirects(response, reverse("appointment", args=[item.appointment_id]), fetch_redirect_response=False)
        job = item.appointment
        self.assertEqual((job.scheduled_start, job.quote, [a.staff_member for a in job.assignments.all()]), (start, item.quote, [self.owner]))
        self.assertTrue(Message.objects.filter(appointment=job, kind=Message.Kind.BOOKING_CONFIRMATION).exists())
        self.assertFalse(RuleOverride.objects.exists())

    def test_booked_without_the_script(self):
        item = self.quoted()
        self.assertEqual(self.tailnet.post(self.url(item, "quote-request-book"), {"start": f"{open_day(4)}T08:00", "book-date": ""}).status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.appointment.scheduled_start, eastern(open_day(4), 8))

    def test_nothing_picked_is_said(self):
        self.assertContains(self.tailnet.post(self.url(self.quoted(), "quote-request-book"), {}), "Pick a time first.", status_code=422)

    def test_booked_with_an_override(self):
        item = self.quoted()
        sunday = open_day(7)
        sunday += datetime.timedelta(days=(6 - sunday.weekday()) % 7)
        panel = self.tailnet.get(self.url(item), {"override": sunday.isoformat()}, headers={"HX-Request": "true"})
        check = self.url(item, "quote-request-check")
        self.assertContains(panel, f'hx-post="{check}"')
        rules = self.tailnet.post(check, {"start": f"override-{sunday}", f"time-{sunday}": "13:00"})
        self.assertContains(rules, "Sunday is a closed day")
        self.assertContains(rules, "Outside the rules. Reason needed.")
        # With no reason, the day comes back open, saying what it breaks.
        response = self.tailnet.post(self.url(item, "quote-request-book"), {"start": f"override-{sunday}", "book-date": sunday.isoformat(), "book-time": "13:00"})
        self.assertContains(response, "Sunday is a closed day", status_code=422)
        self.assertContains(response, f'name="time-{sunday}" value="13:00"', status_code=422)
        self.assertEqual(self.pick(item, eastern(sunday, 13), "Their only free day").status_code, 302)
        item.refresh_from_db()
        override = RuleOverride.objects.get()
        self.assertEqual((override.appointment, override.reason, override.made_by), (item.appointment, "Their only free day", self.user))

    def test_staff_book_an_open_time_but_never_override(self):
        item, staff = self.quoted(), self.staff()
        html = self.html(item, staff)
        self.assertNotIn("Override", html)
        self.assertNotIn("Change price", html)
        sunday = open_day(7)
        sunday += datetime.timedelta(days=(6 - sunday.weekday()) % 7)
        self.assertNotIn("override-panel", staff.get(self.url(item), {"override": sunday.isoformat()}, headers={"HX-Request": "true"}).content.decode())
        self.assertContains(self.pick(item, eastern(sunday, 13), "Trying", client=staff), "Only a manager can book off hours.", status_code=422)
        self.assertEqual(self.pick(item, eastern(open_day(4), 8), client=staff).status_code, 302)

    def test_a_time_taken_meanwhile_is_said_and_the_days_are_read_again(self):
        item, other = self.quoted(), self.quoted(mobile="4235550161")
        start, value = eastern(open_day(4), 8), f'value="{open_day(4)}T08:00"'
        self.assertIn(value, self.html(item))
        self.assertEqual(self.pick(other, start).status_code, 302)
        response = self.pick(item, start)
        self.assertContains(response, "was just taken. Pick another time.", status_code=422)
        self.assertNotIn(value, response.content.decode())
        self.assertNotIn("override-panel", response.content.decode())
        item.refresh_from_db()
        self.assertIsNone(item.appointment)

    def test_a_request_with_no_price_has_no_days_to_ask_for(self):
        item = self.send(photos=0)
        self.assertNotIn("day-row", self.tailnet.get(self.url(item), {"after": timezone.localdate().isoformat()}, headers={"HX-Request": "true"}).content.decode())
        self.assertEqual(self.tailnet.post(self.url(item, "quote-request-check"), {}).status_code, 404)


class QuotedAlertTests(QuotedTestCase):
    def row(self, url):
        found = re.search(r'<li class="alert-row" data-kind="quoted">.*?</li>', self.tailnet.get(url).content.decode(), re.S)
        return found[0] if found else ""

    def badge(self):
        return self.tailnet.get(reverse("alerts-count")).json()["count"]

    def test_saving_a_price_puts_it_on_alerts_with_book(self):
        item = self.send(photos=0)
        self.assertEqual((self.kinds(), self.badge()), (["quote_request"], 1))
        self.price(item)
        item.refresh_from_db()
        self.assertEqual((self.kinds(), self.badge()), (["quoted"], 1))
        [alert] = action_items.items(self.user)
        self.assertEqual((alert.when, alert.group, alert.customer_id), (item.priced_at, "requests", item.customer_id))
        for url in (reverse("alerts"), reverse("today")):
            row = self.row(url)
            self.assertIn("<strong>Quoted, not booked</strong>", row)
            self.assertIn("Morgan · 2021 Ford Transit 250 · $425.00", row)
            self.assertIn(f'<a class="button alert-button" href="{self.url(item)}#book">Book</a>', row)

    def test_it_is_never_pushed(self):
        item = self.send(photos=0)
        now = timezone.now()
        self.assertIn(f"quote_request:{item.pk}", notify.events(now))
        self.price(item)
        self.assertEqual(notify.events(now), {})
        self.assertIn("quoted", action_items.NOT_PUSHED)

    def test_only_booking_or_declining_clears_it(self):
        booked, declined = self.quoted(), self.quoted(mobile="4235550161")
        self.html(booked), self.price(declined, amount="450.00")
        QuoteRequest.objects.update(priced_at=timezone.now() - datetime.timedelta(days=90))
        self.assertEqual(self.kinds(), ["quoted", "quoted"])
        self.pick(booked, eastern(open_day(4), 8))
        self.assertEqual([item.key for item in action_items.items(self.user)], [f"quoted:{declined.pk}"])
        page = self.tailnet.post(self.url(declined, "quote-request-decline"), {"decline-reason": "Too far away."}, follow=True)
        self.assertContains(page, "Declined.")
        self.assertEqual((self.kinds(), self.badge()), ([], 0))

    def test_it_comes_back_when_the_job_was_a_mistake(self):
        item = self.quoted()
        self.pick(item, eastern(open_day(4), 8))
        item.refresh_from_db()
        self.tailnet.post(reverse("appointment-cancel", args=[item.appointment_id]), {"remove": "yes"})
        self.assertEqual(self.kinds(), ["quoted"])
        self.assertIn("<strong>Quoted</strong>", self.html(item))
