"""The open days on Price & book (decisions 0153 and 0180): the search over
the catalog and the pricing engine, one row a day with its open times or the
reason it's closed, the booking filled in from a time, and a manager's
Override. The price is tested in test_price.py, the customer step and New
customer in test_new_customer.py."""

import datetime
import re
from html import unescape

from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment
from pricebook.pricing import price_job
from publicapi.testing import add_model
from scheduling.models import CONTROL_APP, DateException, RuleOverride, SchedulingSettings, TimeOffEvent
from vehicles.models import VehicleClass

from core import formats

from .fixtures import JobsTestCase, chips, local, open_day
from .templatetags.control import duration


class AvailabilityTestCase(JobsTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        add_model("Toyota", "RAV4", cls.crossover, 2)
        add_model("Toyota", "Highlander", VehicleClass.objects.get(name="Large"), None, ask_size=True)

    def search(self, **changes):
        params = {"year": 2019, "make": "Toyota", "model": "RAV4", "service": self.full_detail.pk, "condition_level": 1}
        params.update(changes)
        return self.client.get(reverse("check-availability"), {key: value for key, value in params.items() if value is not None})

    def rows(self, page, until=None):
        """{date text: the row's HTML}, with the days that load as it
        scrolls, or only those until a day."""
        html = part = page.content.decode()
        while (until is None or f">{until}</strong>" not in html) and (more := re.search(r'class="day-more" hx-get="([^"]+)"', part)):
            part = self.client.get(unescape(more[1]), headers={"HX-Request": "true"}).content.decode()
            html += part
        found = {}
        for row in re.findall(r'<li class="day-row.*?</li>', html, re.S):
            found[unescape(re.search(r'<strong class="day-name">([^<]+)</strong>', row).group(1))] = row
        return found

    def row(self, page, day):
        return self.rows(page, formats.list_date(day))[formats.list_date(day)]


class SearchTests(AvailabilityTestCase):
    def test_the_schedule_opens_it_from_its_bottom_button(self):
        page = self.client.get(reverse("schedule"))
        self.assertContains(page, f'<a class="button primary" href="{reverse("check-availability")}">Check availability</a>')
        self.assertNotContains(page, "Book a job</a>")

    def test_the_old_open_times_address_redirects_here(self):
        self.assertRedirects(self.client.get("/open-times/"), reverse("check-availability"), fetch_redirect_response=False)
        self.assertEqual(self.client.get("/open-times/", follow=True).status_code, 200)

    def test_each_choice_filters_the_next(self):
        page = self.client.get(reverse("check-availability"))
        self.assertContains(page, "<option>Toyota</option>", count=0)
        self.assertContains(page, "Pick the vehicle and service.")
        page = self.client.get(reverse("check-availability"), {"year": 2019})
        self.assertContains(page, "<option>Toyota</option>")
        page = self.client.get(reverse("check-availability"), {"year": 2019, "make": "Toyota"})
        self.assertContains(page, "<option>RAV4</option>")
        self.assertNotContains(page, 'name="service"')
        page = self.client.get(reverse("check-availability"), {"year": 2019, "make": "Toyota", "model": "RAV4"})
        self.assertContains(page, "Full Detail")
        self.assertNotContains(page, 'name="condition_level"')
        # Full Detail takes a condition level, preselected to 1, so the days show at once.
        page = self.search(condition_level=None)
        self.assertEqual(chips(page, "condition_level")[0], ("1", "1: Regular", True))
        self.assertContains(page, "day-row")

    def test_the_size_question_only_when_the_catalog_cant_settle_it(self):
        page = self.client.get(reverse("check-availability"), {"year": 2019, "make": "Toyota", "model": "RAV4"})
        self.assertNotContains(page, 'name="size"')
        page = self.client.get(reverse("check-availability"), {"year": 2019, "make": "Toyota", "model": "Highlander"})
        self.assertContains(page, 'name="size"')
        self.assertNotContains(page, 'name="service"')
        page = self.client.get(reverse("check-availability"), {"year": 2019, "make": "Toyota", "model": "Highlander", "size": 3})
        self.assertContains(page, 'name="service"')

    def test_a_class_can_be_picked_for_a_vehicle_not_listed(self):
        page = self.client.get(reverse("check-availability"), {"by_class": 1, "vehicle_class": self.crossover.pk, "size": 2,
                                                              "service": self.full_detail.pk, "condition_level": 1})
        self.assertContains(page, "day-row")

    def test_every_day_in_the_booking_window_date_first_with_the_engines_length(self):
        page = self.search()
        last = SchedulingSettings.get().last_bookable_date(timezone.localdate(), CONTROL_APP)
        rows = self.rows(page)
        self.assertEqual(len(rows), (last - timezone.localdate()).days + 1)
        self.assertEqual(next(iter(rows)), formats.list_date(timezone.localdate()))
        job = price_job(self.full_detail, self.crossover, size_variant=self.two_rows, condition_level=1)
        minutes = job.time_on_site.total_minutes
        self.assertEqual(page.context["search"].to_place.minutes, minutes)
        self.assertContains(page, f'data-one-person>{duration(minutes)}</td>')

    def test_open_days_show_their_start_times_as_green_buttons(self):
        day = open_day(7)
        row = self.row(self.search(), day)
        self.assertIn('class="slot available"', row)
        self.assertIn(f'aria-label="{formats.list_date(day)}, 8:00 AM">8:00</a>', row)
        self.assertNotIn("AM</a>", row)
        self.assertNotIn("unavailable", row)


class ReasonTests(AvailabilityTestCase):
    def reason(self, page, day):
        row = self.row(page, day)
        self.assertIn("unavailable", row)
        self.assertNotIn("slot available", row)
        return re.search(r'<span class="slot-reason">([^<]+)</span>', row).group(1)

    def test_the_reasons_on_gray_days(self):
        today = timezone.localdate()
        sunday = today + datetime.timedelta(days=(6 - today.weekday()) % 7 or 7)
        if sunday < SchedulingSettings.get().first_bookable_date(timezone.now()):
            sunday += datetime.timedelta(days=7)
        closed = open_day(10)
        while closed.weekday() == 6:
            closed += datetime.timedelta(days=1)
        DateException.objects.create(date=closed, kind=DateException.Kind.CLOSED, reason="Invented holiday")
        time_off = open_day(14)
        while time_off.weekday() == 6 or time_off == closed:
            time_off += datetime.timedelta(days=1)
        TimeOffEvent.objects.create(event_id="invented-off", summary="Away", all_day=True, first_date=time_off,
                                    last_date=time_off, copied_at=timezone.now())
        booked = open_day(20)
        while booked.weekday() == 6 or booked in (closed, time_off):
            booked += datetime.timedelta(days=1)
        self.client.post(reverse("appointment-new", args=[self.customer.pk]), self.booking_data(booked))
        self.assertTrue(Appointment.objects.filter(customer=self.customer).exists())
        # One Full Detail leaves too little of the day for a second one.
        page = self.search()
        self.assertEqual(unescape(self.reason(page, booked)), "Doesn't fit")
        # Two jobs fill the day (decision 0158).
        for hour in (12, 15):
            booking.book(self.customer, self.vehicle, local(booked, hour), booking.JobInputs(self.monthly, self.crossover, self.two_rows))
        page = self.search()
        self.assertEqual(self.reason(page, sunday), "Closed")
        self.assertEqual(self.reason(page, closed), "Closed")
        self.assertEqual(self.reason(page, time_off), "Time off")
        self.assertEqual(self.reason(page, booked), "Booked")
        if SchedulingSettings.get().lead_time and timezone.localdate().weekday() != 6:
            self.assertEqual(self.reason(page, timezone.localdate()), "Too soon")


class BookingTests(AvailabilityTestCase):
    def first_time_url(self, page, day):
        return unescape(re.search(r'<a class="slot available" href="([^"]+)" aria-label="[^"]+, 8:00 AM">8:00</a>', self.row(page, day)).group(1))

    def test_a_time_opens_the_booking_filled_in_once_the_customer_is_picked(self):
        day = open_day(7)
        url = self.first_time_url(self.search(add_ons=self.carpet.pk, crew_size=2), day)
        step = self.client.get(url)
        self.assertContains(step, "<h1>Customer</h1>", html=True)
        self.assertContains(step, f"{formats.list_date(day)}, 8:00 AM")
        results = self.client.get(url + "&q=Pat", headers={"HX-Request": "true"})
        link = unescape(re.search(r'href="([^"]*/appointments/new/[^"]*)"', results.content.decode()).group(1))
        form = self.client.get(link).context["form"]
        self.assertEqual(form.initial["date"], day)
        self.assertEqual(form.initial["time"], datetime.time(8, 0))
        self.assertEqual(form.initial["service"], self.full_detail.pk)
        self.assertEqual(form.initial["vehicle_class"], self.crossover.pk)
        self.assertEqual(form.initial["size_variant"], self.two_rows.pk)
        self.assertEqual(form.initial["condition_level"], 1)
        self.assertEqual(form.initial["add_ons"], [self.carpet.pk])
        self.assertEqual(form.initial["crew_size"], 2)
        self.assertEqual(form.initial["vehicle"], self.vehicle)
        page = self.client.get(link)
        self.assertNotContains(page, "isn't on")
        self.assertContains(page, 'value="08:00"')

    def test_a_vehicle_not_on_the_customers_record_is_added_on_the_way(self):
        query = self.first_time_url(self.search(model="Highlander", size=3), open_day(7)).split("?", 1)[1]
        page = self.client.get(f"{reverse('appointment-new', args=[self.customer.pk])}?{query}")
        self.assertContains(page, "The 2019 Toyota Highlander isn't on")
        add_url = unescape(re.search(r'href="([^"]*/vehicles/new/[^"]*)"', page.content.decode()).group(1))
        self.assertEqual(self.client.get(add_url).context["form"].initial["model"], "Highlander")
        saved = self.client.post(add_url, {"year": 2019, "make": "Toyota", "model": "Highlander", "size_answer": "3", "color": "red", "active": "on"})
        vehicle = self.customer.vehicles.get(model="Highlander")
        self.assertIn(f"vehicle={vehicle.pk}", saved["Location"])
        self.assertEqual(self.client.get(saved["Location"]).context["form"].initial["vehicle"], vehicle)


class OverrideTests(AvailabilityTestCase):
    def sunday(self):
        day = open_day(7)
        return day + datetime.timedelta(days=(6 - day.weekday()) % 7)

    def test_every_day_has_an_override_for_managers_only(self):
        page = self.search()
        rows = self.rows(page)
        self.assertTrue(all('class="slot override"' in row for row in rows.values()))
        self.client.force_login(self.helper_user)
        page = self.search()
        self.assertNotContains(page, "slot override")
        self.assertNotContains(page, "Override")

    def test_an_override_books_an_unavailable_day_with_a_reason_logged(self):
        sunday = self.sunday()
        row = self.row(self.search(), sunday)
        self.assertIn("unavailable", row)
        url = unescape(re.search(r'<a class="slot override" href="([^"]+)"', row).group(1))
        link = reverse("appointment-new", args=[self.customer.pk]) + "?" + url.split("?", 1)[1].split("&back=")[0]
        page = self.client.get(link)
        self.assertContains(page, "Override: pick the time.")
        self.assertEqual(page.context["form"].initial["date"], sunday)
        self.assertIsNone(page.context["form"].initial["time"])
        # Without a reason, nothing is booked.
        refused = self.client.post(link, self.booking_data(sunday))
        self.assertContains(refused, "Give the reason for booking off hours.")
        self.assertFalse(Appointment.objects.exists())
        self.client.post(link, self.booking_data(sunday, override_reason="Invented reason: a favor for a regular"))
        job = Appointment.objects.get()
        logged = RuleOverride.objects.get(appointment=job)
        self.assertEqual(logged.reason, "Invented reason: a favor for a regular")
        self.assertTrue(any("closed day" in rule for rule in logged.rules_broken))

    def test_a_helper_cant_book_outside_the_rules(self):
        sunday = self.sunday()
        self.client.force_login(self.helper_user)
        page = self.client.post(reverse("appointment-new", args=[self.customer.pk]),
                                self.booking_data(sunday, override_reason="Invented"))
        self.assertContains(page, "Only a manager can book off hours.")
        self.assertFalse(Appointment.objects.exists())
