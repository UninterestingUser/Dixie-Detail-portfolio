"""Closed days on the website's side (decision 0192): no open time and no
booking on any day of a range or a yearly repeat, and only the closures with
a customer note, never a private reason, in the site build's data."""

import datetime

from django.utils import timezone

from appointments.models import Appointment
from scheduling.models import DateException, add_months

from .testing import ApiTestCase, eastern, open_day

DAY = datetime.timedelta(days=1)


def closed(date, last=None, **values):
    return DateException.objects.create(date=date, last_date=last, kind=DateException.Kind.CLOSED, **values)


class ClosedDaysApiTests(ApiTestCase):
    def test_a_range_and_a_repeat_have_no_times_and_take_no_booking(self):
        first = open_day(5)
        closed(first, first + 2 * DAY, reason="Family wedding", customer_note="Closed for a few days")
        repeat = open_day(12)
        closed(add_months(repeat, -12), repeats_yearly=True, reason="Family wedding")
        quote = self.quote(place=self.place()["place"])
        for day in (first, first + DAY, first + 2 * DAY, repeat):
            with self.subTest(day=day):
                data = self.client.get_api("open-times", {"quote": quote["number"], "from": day.isoformat(), "days": 1})
                self.assertEqual(data.json()["days"], [{"date": day.isoformat(), "times": []}])
                response = self.client.post_json("bookings", self.booking_body(quote, eastern(day, 8)))
                self.assertEqual((response.status_code, response.json()["error"]), (409, "time_taken"))
                self.assertNotIn("wedding", (data.content + response.content).decode())
        self.assertFalse(Appointment.objects.exists())

    def test_the_site_build_gets_the_noted_closures_only(self):
        today = timezone.localdate()
        closed(today + 40 * DAY, reason="Family wedding")
        closed(today - 9 * DAY, today - 8 * DAY, customer_note="Over")
        closed(today - DAY, today + DAY, reason="Family wedding", customer_note="Closed this week")
        yearly = today + 30 * DAY
        closed(yearly, repeats_yearly=True, customer_note="Closed for a holiday")
        response = self.client.get_api("booking-options")
        self.assertEqual(response.json()["closed_days"], [
            {"first": (today - DAY).isoformat(), "last": (today + DAY).isoformat(), "note": "Closed this week"},
            {"first": yearly.isoformat(), "last": yearly.isoformat(), "note": "Closed for a holiday"},
            {"first": add_months(yearly, 12).isoformat(), "last": add_months(yearly, 12).isoformat(), "note": "Closed for a holiday"},
        ])
        self.assertNotIn("wedding", response.content.decode())
