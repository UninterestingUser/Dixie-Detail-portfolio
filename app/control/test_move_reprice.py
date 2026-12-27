"""Move and Reprice (decision 0177), against Edit and the pricing functions
they stand on. Every name, address and amount is made up."""

import datetime
import re
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment
from billing import payments
from billing.methods import PaymentMethod
from billing.models import TaxJurisdiction, TaxRate
from calendars.events import job_event
from core import formats
from customers.models import Address
from messaging.models import Message
from pricebook.models import CustomerPriceRule, PricedLine, Service
from scheduling import availability
from scheduling.models import CONTROL_APP, AffectedJob, RuleOverride, SchedulingSettings, SettingsChange
from vehicles.models import Vehicle

from .fixtures import JobsTestCase, local, open_day
from .move_views import day_batch
from .service_names import SHORT_NAMES

D = Decimal
ADJUSTMENT = PricedLine.Kind.ADJUSTMENT


class ScreensTestCase(JobsTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        county = TaxJurisdiction.objects.create(state="TN", name="Bradley County", kind=TaxJurisdiction.Kind.COUNTY, county="Bradley", code="0600")
        TaxRate.objects.create(jurisdiction=county, state_rate=D("7"), local_rate=D("2.75"), effective_from=datetime.date(2020, 1, 1),
                               approved_at=timezone.now())
        Address.objects.filter(pk=cls.address.pk).update(county="Bradley")
        cls.address.refresh_from_db()

    def setUp(self):
        super().setUp()
        self.day, self.later = open_day(14), open_day(21)

    def book(self, day=None, hour=8, level=1, service=None, address="own", **inputs):
        return booking.book(
            self.customer, self.vehicle, local(day or self.day, hour),
            booking.JobInputs(service or self.full_detail, self.crossover, self.two_rows, level, crew_size=1, **inputs),
            address=self.address if address == "own" else address)

    def move(self, job, start, **data):
        return self.client.post(reverse("appointment-move", args=[job.pk]), {"start": start, "text_customer": "on", **data})

    def notices(self, job):
        return list(Message.objects.filter(appointment=job, kind=Message.Kind.CHANGE_NOTICE).values_list("body", "trigger", "status"))

    def last_change(self, job):
        return job.history.order_by("-history_date").values_list("history_change_reason", flat=True).first()

    def fields(self, job):
        """What a save leaves on the job, for comparing two jobs."""
        job.refresh_from_db()
        kept = {field.name: getattr(job, field.attname) for field in Appointment._meta.concrete_fields
                if field.name not in ("id", "calendar_key", "quote", "created_at", "confirmed_at")}
        return kept, list(job.lines.values_list("position", "kind", "description", "amount", "reason"))

    # Reprice, as the screen sends it.

    def data(self, job, **changes):
        """What the screen sends as it opens, with changes."""
        inputs = booking.inputs_from_appointment(job)
        data = {"service": inputs.service.pk, "condition_level": inputs.condition_level or "", "add_ons": [a.pk for a in inputs.add_ons],
                "price": f"{job.total_before_tax:.2f}", "priced": f"{job.total_before_tax:.2f}", "price_is": "before", "price_in": "before",
                "reason": "Discount", "text_customer": "on"}
        return {**data, **changes}

    def typed(self, amount, way="before"):
        return {"price": amount, "priced": "", "price_is": way, "price_in": way}

    def save(self, job, **changes):
        return self.client.post(reverse("appointment-reprice", args=[job.pk]), self.data(job, **changes))

    def tap(self, job, tapped, **changes):
        return self.client.post(reverse("appointment-reprice-price", args=[job.pk]), self.data(job, **changes), headers={"HX-Request": "true", "HX-Trigger": tapped})

    def value(self, page, name):
        return re.search(rf'name="{name}"[^>]*value="([^"]*)"', page.content.decode())[1]


class MoveTests(ScreensTestCase):
    def test_a_move_saves_the_same_from_move_and_from_edit(self):
        by_edit, by_move = self.book(), self.book()
        found = []
        with mock.patch("control.job_changes.notify.appointment_changed", return_value=0) as told:
            for job, save in ((by_edit, self.from_edit), (by_move, self.from_move)):
                # One at a time on the day, so neither is in the other's way.
                Appointment.objects.exclude(pk=job.pk).update(status="canceled")
                Appointment.objects.filter(pk=job.pk).update(status="booked")
                self.assertEqual(save(job).status_code, 302)
                fields = self.fields(job)
                event = job_event(job)
                event.pop("extendedProperties")
                (moved, before), told_by = told.call_args.args, told.call_args.kwargs
                found.append((fields, self.notices(job), event, self.last_change(job), before, told_by, moved == job))
        self.assertEqual(found[0], found[1])
        self.assertEqual(len(found[0][1]), 1)
        self.assertEqual(by_move.scheduled_start, local(self.later, 8, 30))

    def from_edit(self, job):
        return self.client.post(reverse("appointment-edit", args=[job.pk]), self.booking_data(self.later, time="08:30", crew_size="1"))

    def from_move(self, job):
        return self.move(job, f"{self.later}T08:30")

    def test_text_customer_on_sends_one_and_off_sends_none(self):
        on, off = self.book(), self.book(open_day(28))
        self.move(on, f"{self.later}T08:00")
        self.assertEqual(len(self.notices(on)), 1)
        self.client.post(reverse("appointment-move", args=[off.pk]), {"start": f"{open_day(35)}T08:00"})
        self.assertEqual(self.notices(off), [])
        self.assertIn('name="text_customer" value="on" checked', self.client.get(reverse("appointment-move", args=[on.pk])).content.decode())

    def test_text_customer_is_in_the_bar_over_the_time_and_move(self):
        html = self.client.get(reverse("appointment-move", args=[self.book().pk])).content.decode()
        self.assertEqual(html.count('name="text_customer"'), 1)
        bar = html.split('<ul class="list day-list">')[1].split('<div class="actions">')[1].split("</form>")[0]
        places = [bar.index(part) for part in ('name="text_customer"', "data-picked-time", ">Move</button>")]
        self.assertEqual(places, sorted(places))

    def test_what_move_does_not_show_stays(self):
        job = self.book()
        Appointment.objects.filter(pk=job.pk).update(notes="Gate code 1234")
        booking.set_final_price(job, D("230.00"), "A made-up discount")
        lines = list(job.lines.values_list("description", "amount"))
        self.move(job, f"{self.later}T08:00")
        job.refresh_from_db()
        self.assertEqual((job.notes, job.vehicle, job.service_address, list(job.lines.values_list("description", "amount"))),
                         ("Gate code 1234", self.vehicle, self.address, lines))

    def days(self, page):
        return {row[0]: row[1] for row in re.findall(r'<strong class="day-name">([^<]+)</strong>(.*?)</li>', page.content.decode(), re.S)}

    def test_the_job_never_blocks_its_own_day(self):
        job = self.book()
        self.assertEqual(self.starts(job, self.day), self.starts(job, self.later))
        self.assertIn(f"{self.day}T08:30", self.starts(job, self.day))
        self.assertEqual(self.move(job, f"{self.day}T08:30").status_code, 302)

    def starts(self, job, day):
        rows, _ = day_batch(availability.job_from(job), day, exclude=job.pk)
        times = [time["value"] for time in rows[0]["times"]]
        return times if day == self.day else [value.replace(str(day), str(self.day)) for value in times]

    def test_a_second_job_that_day_still_does(self):
        job = self.book()
        self.book(self.later)
        self.assertNotIn(f"{self.later}T08:30", self.client.get(reverse("appointment-move", args=[job.pk]), {"after": str(self.later)}, headers={"HX-Request": "true"}).content.decode())
        page = self.move(job, f"{self.later}T08:30")
        self.assertContains(page, "Outside the rules. Reason needed.", status_code=400)
        job.refresh_from_db()
        self.assertEqual(job.scheduled_start, local(self.day))

    def test_the_batches_equal_the_full_list(self):
        job = self.book()
        self.book(self.later)
        length = availability.job_from(job)
        today = timezone.localdate()
        end = SchedulingSettings.get().last_bookable_date(today, CONTROL_APP)
        batches, first = [], today
        with mock.patch("control.move_views.availability.open_times", side_effect=availability.open_times) as asked:
            while first:
                rows, first = day_batch(length, first, exclude=job.pk)
                batches += rows
        self.assertTrue(all((call.args[2] - call.args[1]).days <= 13 for call in asked.call_args_list))
        whole = [(day.date, [f"{slot.local_time:%H:%M}" for slot in day.open_slots])
                 for day in availability.open_times(length, today, end, channel=CONTROL_APP, exclude=job.pk)]
        self.assertEqual([(row["date"], [time["value"][-5:] for time in row["times"]]) for row in batches], whole)

    def test_the_list_loads_more_then_says_it_is_the_end(self):
        job = self.book()
        url = reverse("appointment-move", args=[job.pk])
        page = self.client.get(url)
        self.assertEqual(len(self.days(page)), 14)
        self.assertNotContains(page, "the last day to book")
        loads = 0
        while found := re.search(r'class="day-more" hx-get="([^"]+)"', page.content.decode()):
            page = self.client.get(found[1], headers={"HX-Request": "true"})
            loads += 1
            self.assertLess(loads, 30)
        self.assertGreater(loads, 1)
        self.assertContains(page, "the last day to book")
        self.assertNotContains(page, "<main")

    def test_a_day_with_more_than_three_times_scrolls_with_override_after_it(self):
        job = self.book(service=Service.objects.get(name="Exterior Only"), level=None)
        rows = re.findall(r'<li class="day-row.*?</li>', self.client.get(reverse("appointment-move", args=[job.pk])).content.decode(), re.S)
        many = [row for row in rows if row.count('type="radio" name="start"') > 3]
        for row in rows:
            self.assertEqual("slot-scroll" in row, row in many)
        for row in many:
            self.assertGreater(row.index("slot override"), row.index("</div>", row.index("slot-scroll")))

    def test_override_without_and_with_a_reason(self):
        job = self.book()
        panel = self.client.get(reverse("appointment-move", args=[job.pk]), {"override": str(self.later)}, headers={"HX-Request": "true"})
        self.assertContains(panel, f'value="override-{self.later}"')
        picked = {f"time-{self.later}": "09:20"}
        check = self.client.post(reverse("appointment-move-check", args=[job.pk]), {"start": f"override-{self.later}", **picked})
        self.assertContains(check, "9:20 AM is not a start time")
        self.assertContains(check, "Outside the rules. Reason needed.")
        page = self.move(job, f"override-{self.later}", **picked)
        self.assertContains(page, "9:20 AM is not a start time", status_code=400)
        job.refresh_from_db()
        self.assertEqual(job.scheduled_start, local(self.day))
        self.assertEqual(self.move(job, f"override-{self.later}", **picked, **{f"reason-{self.later}": "The gate opens then"}).status_code, 302)
        job.refresh_from_db()
        override = RuleOverride.objects.get(appointment=job)
        self.assertEqual((job.scheduled_start, override.reason, override.action, override.start, override.made_by),
                         (local(self.later, 9, 20), "The gate opens then", "moved", job.scheduled_start, self.owner_user))

    def test_an_override_that_breaks_nothing_needs_no_reason(self):
        job = self.book()
        self.assertEqual(self.move(job, f"override-{self.later}", **{f"time-{self.later}": "08:00"}).status_code, 302)
        self.assertFalse(RuleOverride.objects.exists())

    def test_staff_can_move_but_not_override(self):
        job = self.book()
        self.client.force_login(self.helper_user)
        page = self.client.get(reverse("appointment-move", args=[job.pk]), {"override": str(self.later)})
        self.assertNotContains(page, "Override")
        page = self.move(job, f"override-{self.later}", **{f"time-{self.later}": "09:20", f"reason-{self.later}": "Trying anyway"})
        self.assertContains(page, "Only a manager can book off hours. Pick another time.", status_code=400)
        job.refresh_from_db()
        self.assertEqual(job.scheduled_start, local(self.day))
        self.assertEqual(self.move(job, f"{self.later}T08:00").status_code, 302)

    def test_one_visit_of_a_series_moves_alone(self):
        series = booking.book_series(self.customer, self.vehicle, local(self.day), booking.JobInputs(self.monthly, self.crossover, self.two_rows), "monthly", 3)
        first, second, third = series.appointments.order_by("scheduled_start")
        self.move(first, f"{self.later}T08:00")
        starts = {job.pk: job.scheduled_start for job in series.appointments.all()}
        self.assertEqual(starts, {first.pk: local(self.later), second.pk: second.scheduled_start, third.pk: third.scheduled_start})

    def test_a_customer_price_rule_on_the_new_day_reprices_as_on_edit(self):
        CustomerPriceRule.objects.create(customer=self.customer, name="Invented", kind=CustomerPriceRule.Kind.PERCENT_OFF, value=D("10"),
                                         all_vehicles=True, starts_on=self.later).services.set([self.full_detail])
        job = self.book()
        page = self.client.post(reverse("appointment-move", args=[job.pk]), {"start": f"{self.later}T08:00"}, follow=True)
        self.assertContains(page, "The job was re-priced.")
        self.assertEqual(job.total_before_tax, D("225.00"))

    def test_only_a_booked_job_moves(self):
        for status in ("completed", "canceled"):
            job = self.book()
            Appointment.objects.filter(pk=job.pk).update(status=status)
            self.assertRedirects(self.client.get(reverse("appointment-move", args=[job.pk])), reverse("appointment", args=[job.pk]))
            self.move(job, f"{self.later}T08:00")
            job.refresh_from_db()
            self.assertEqual(job.scheduled_start, local(self.day))
            self.assertNotContains(self.client.get(reverse("appointment", args=[job.pk])), reverse("appointment-move", args=[job.pk]))

    def test_an_imported_job_with_nothing_from_the_price_book_moves(self):
        job = Appointment.objects.create(customer=self.customer, status="booked", source="import", scheduled_start=local(self.day))
        job.lines.create(position=0, kind=PricedLine.Kind.CUSTOM, description="Custom job", amount=D("100.00"))
        self.assertEqual(self.client.get(reverse("appointment-move", args=[job.pk])).status_code, 200)
        self.assertEqual(self.move(job, f"{self.later}T08:00").status_code, 302)
        job.refresh_from_db()
        self.assertEqual((job.scheduled_start, job.total_before_tax), (local(self.later), D("100.00")))

    def test_it_goes_back_to_the_screen_it_came_from_in_this_app_only(self):
        job = self.book()
        back = reverse("schedule") + "?view=list"
        page = self.client.post(reverse("appointment-move", args=[job.pk]), {"start": f"{self.later}T08:30", "next": back}, follow=True)
        self.assertEqual(page.redirect_chain[0][0], back)
        self.assertContains(page, f"Moved to {formats.short_date(self.later)}, 8:30 AM.")
        for elsewhere in ("https://example.com/", "//example.com/", "javascript:alert(1)"):
            response = self.client.post(reverse("appointment-move", args=[job.pk]), {"start": f"{self.day}T08:30", "next": elsewhere})
            self.assertRedirects(response, reverse("appointment", args=[job.pk]))
            self.client.post(reverse("appointment-move", args=[job.pk]), {"start": f"{self.later}T08:30"})

    def test_picking_nothing_or_the_same_time_is_said(self):
        job = self.book()
        self.assertContains(self.move(job, ""), "Pick a time first.", status_code=400)
        self.assertContains(self.move(job, f"{self.day}T08:00"), "already at that time", status_code=400)

    def test_reschedule_on_an_affected_job_opens_move_and_records_the_choice(self):
        job = self.book()
        change = SettingsChange.objects.create(summary="Invented change")
        affected = AffectedJob.objects.create(change=change, appointment=job, rules_broken=["Invented rule"])
        page = self.client.get(reverse("scheduling-change", args=[change.pk]))
        self.assertContains(page, reverse("appointment-move", args=[job.pk]) + "?next=")
        self.move(job, f"{self.later}T08:00")
        affected.refresh_from_db()
        self.assertEqual(affected.choice, AffectedJob.Choice.RESCHEDULED)


class RepriceTests(ScreensTestCase):
    def priced_as(self, job, other):
        """job and other come to the same lines, times and price."""
        job.refresh_from_db()
        other.refresh_from_db()
        for one in ("total_before_tax", "service_minutes", "setup_minutes", "breakdown_minutes", "crew_size", "typed_total"):
            self.assertEqual(getattr(job, one), getattr(other, one), one)
        self.assertEqual(*(list(each.lines.values_list("position", "kind", "description", "amount", "reason")) for each in (job, other)))

    def pair(self, **booked):
        """Two jobs alike, on days of their own."""
        return self.book(self.day, **booked), self.book(self.later, **booked)

    def test_changed_services_reprice_as_booking_reprice(self):
        for name, changes, inputs in (
            ("condition", {"condition_level": 2}, {"condition_level": 2}),
            ("add-on", {"add_ons": [self.seats.pk, self.carpet.pk]}, {"add_ons": [self.carpet, self.seats]}),
            ("service", {"service": Service.objects.get(name="Exterior Only").pk, "condition_level": "1"},
             {"service": Service.objects.get(name="Exterior Only"), "condition_level": None}),
        ):
            with self.subTest(name):
                job, other = self.pair()
                self.assertEqual(self.save(job, **changes, override_reason="Invented").status_code, 302)
                new = booking.JobInputs(**{"service": self.full_detail, "vehicle_class": self.crossover, "size_variant": self.two_rows,
                                           "condition_level": 1, "crew_size": 1, **inputs})
                booking.reprice(other, new, "Discount")
                self.priced_as(job, other)
                self.assertTrue(self.last_change(job).endswith("\nReason: Discount"), self.last_change(job))
                self.assertEqual(len(self.notices(job)), 1)
                Appointment.objects.all().update(status="canceled")

    def test_a_typed_price_is_set_as_the_final_price(self):
        job, other = self.pair()
        page = self.client.post(reverse("appointment-reprice", args=[job.pk]), self.data(job, **self.typed("230.00"), reason="Discount"), follow=True)
        self.assertContains(page, "Repriced: $230.00.")
        booking.set_final_price(other, D("230.00"), "Discount")
        self.priced_as(job, other)
        # No text: the services are the same.
        self.assertEqual(self.notices(job), [])

    def test_services_and_a_typed_price_at_once(self):
        job, other = self.pair()
        self.save(job, condition_level=2, **self.typed("300.00"), reason="Other", reason_text="Heavy pet hair")
        booking.reprice(other, booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 2, crew_size=1), "Heavy pet hair")
        booking.set_final_price(other, D("300.00"), "Heavy pet hair")
        self.priced_as(job, other)
        self.assertEqual(job.lines.get(kind=ADJUSTMENT).reason, "Heavy pet hair")

    def test_both_are_saved_or_neither(self):
        job = self.book()
        before = self.fields(job)
        with mock.patch("appointments.booking.set_final_price", side_effect=booking.BookingError("An invented refusal")):
            page = self.save(job, condition_level=2, **self.typed("300.00"))
        self.assertContains(page, "An invented refusal", status_code=400)
        self.assertEqual(self.fields(job), before)

    def test_custom_asks_for_a_price_and_a_time(self):
        job, other = self.pair()
        page = self.tap(job, "reprice-options", condition_level=3)
        self.assertContains(page, '<label for="hand-minutes">On site</label>')
        self.assertEqual(self.value(page, "price"), "")
        page = self.save(job, condition_level=3, price="", priced="", hand_minutes="")
        self.assertContains(page, "Enter the price.", status_code=400)
        self.assertContains(page, "Enter the time on site", status_code=400)
        self.assertEqual(self.save(job, condition_level=3, **self.typed("420.00"), hand_minutes="480").status_code, 302)
        booking.reprice(other, booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 3, crew_size=1, hand_amount=D("420.00"), hand_minutes=480), "Discount")
        self.priced_as(job, other)
        self.assertEqual((job.total_before_tax, job.time_on_site_minutes), (D("420.00"), 480))

    def test_custom_after_tax_comes_to_the_total_typed(self):
        job = self.book()
        self.save(job, condition_level=3, **self.typed("152", "after"), hand_minutes="240")
        job.refresh_from_db()
        self.assertEqual((job.total_before_tax, payments.bill(job).total), (D("138.49"), D("152.00")))
        self.assertFalse(job.lines.filter(kind=ADJUSTMENT).exists())

    def test_after_tax_comes_to_the_total_typed(self):
        for total, price in (("152", "138.49"), ("400", "364.47")):
            job = self.book()
            page = self.client.post(reverse("appointment-reprice", args=[job.pk]), self.data(job, **self.typed(total, "after")), follow=True)
            self.assertContains(page, f"Repriced: ${total}.00 with tax.")
            job.refresh_from_db()
            bill = payments.bill(job)
            self.assertEqual((bill.before_tax, bill.total), (D(price), D(total)))
            # Opened again, after tax, the same total shows and there is nothing to save.
            self.assertContains(self.save(job, **self.typed(total, "after")), "Nothing has changed yet.", status_code=400)
            Appointment.objects.filter(pk=job.pk).update(status="canceled")

    def test_switching_converts_the_number_and_back(self):
        job = self.book()
        after = self.tap(job, "price-is", price_is="after")
        self.assertEqual((self.value(after, "price"), self.value(after, "priced"), self.value(after, "price_in")), ("274.38", "274.38", "after"))
        before = self.tap(job, "price-is", price="152", priced="", price_is="before", price_in="after")
        self.assertEqual((self.value(before, "price"), self.value(before, "priced"), self.value(before, "kept_total")), ("138.49", "", "152.00"))
        again = self.tap(job, "price-is", price="138.49", priced="", kept_total="152.00", price_is="after", price_in="before")
        self.assertEqual(self.value(again, "price"), "152.00")
        # A switch whose answer never came still saves the number as it was shown.
        self.save(job, price="200.00", priced="", price_is="after", price_in="before")
        self.assertEqual(job.total_before_tax, D("200.00"))

    def test_no_address_no_tax_no_switch(self):
        job = self.book(address=None)
        page = self.client.get(reverse("appointment-reprice", args=[job.pk]))
        self.assertNotContains(page, "After tax")
        self.assertNotContains(page, "With tax")
        self.save(job, **self.typed("200", "after"))
        self.assertEqual((job.total_before_tax, Appointment.objects.get(pk=job.pk).typed_total), (D("200.00"), None))

    def test_was_and_now_as_the_chips_are_tapped(self):
        job = self.book()
        page = self.tap(job, "reprice-options", condition_level=2, reason="")
        self.assertContains(page, "<strong>$275.00</strong>")
        self.assertContains(page, "was $250.00")
        # Only the condition changed, so the reason picked itself.
        self.assertRegex(page.content.decode(), r'value="Condition" checked')
        self.assertContains(page, 'id="reprice-text" hx-swap-oob="true">')
        page = self.tap(job, "reprice-options", condition_level=2, add_ons=[self.seats.pk], reason="Condition", reason_auto="1")
        self.assertNotRegex(page.content.decode(), r'value="Condition" checked')
        page = self.tap(job, "price", **self.typed("240"))
        self.assertContains(page, "<strong>$240.00</strong>")
        self.assertContains(page, 'id="reprice-text" hx-swap-oob="true" hidden>')
        self.assertNotContains(page, 'id="reprice-price"')
        job.refresh_from_db()
        self.assertEqual(job.total_before_tax, D("250.00"))

    def test_conditions_read_as_chips(self):
        page = self.client.get(reverse("appointment-reprice", args=[self.book().pk]))
        for words in ("1: Regular", "2: +10%", "3: Custom", ">Interior<", ">Seats<"):
            self.assertContains(page, words)
        self.assertNotContains(page, "y hand")

    def test_an_adjustment_stays_as_its_own_line(self):
        job, other = self.pair()
        for each in (job, other):
            booking.set_final_price(each, D("230.00"), "A made-up discount")
        self.assertContains(self.tap(job, "reprice-options", condition_level=2), "<strong>$255.00</strong>")
        self.save(job, condition_level=2)
        booking.reprice(other, booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 2, crew_size=1), "Discount")
        self.priced_as(job, other)
        self.assertEqual(job.lines.get(kind=ADJUSTMENT).amount, D("-20.00"))

    def test_text_customer_off_sends_none(self):
        job = self.book()
        data = self.data(job, condition_level=2)
        del data["text_customer"]
        self.client.post(reverse("appointment-reprice", args=[job.pk]), data)
        self.assertEqual(job.total_before_tax, D("275.00"))
        self.assertEqual(self.notices(job), [])

    def test_a_reason_is_needed(self):
        job = self.book()
        self.assertContains(self.save(job, **self.typed("200"), reason=""), "Pick a reason.", status_code=400)
        self.assertContains(self.save(job, **self.typed("200"), reason="Other", reason_text=" "), "Give the reason.", status_code=400)
        self.assertContains(self.save(job), "Nothing has changed yet.", status_code=400)
        self.assertContains(self.save(job, **self.typed("lots")), "Enter the price as a number", status_code=400)
        self.assertEqual(job.total_before_tax, D("250.00"))

    def test_each_reason_is_saved_and_other_alone_takes_its_words(self):
        job = self.book()
        html = self.client.get(reverse("appointment-reprice", args=[job.pk])).content.decode()
        self.assertEqual(re.findall(r'name="reason" id="reason-\d" value="([^"]*)"', html), ["Condition", "Discount", "Other"])
        for amount, reason, saved in (("201", "Condition", "Condition"), ("202", "Discount", "Discount"), ("203", "Other", "Heavy pet hair")):
            with self.subTest(reason):
                self.assertEqual(self.save(job, **self.typed(amount), reason=reason, reason_text="Heavy pet hair").status_code, 302)
                self.assertTrue(self.last_change(job).endswith(f"${amount}.00 before tax\nReason: {saved}"), self.last_change(job))
        # One no longer offered isn't taken.
        self.assertContains(self.save(job, **self.typed("204"), reason="Customer asked"), "Pick a reason.", status_code=400)

    def test_a_longer_job_that_no_longer_fits_needs_the_managers_reason(self):
        job = self.book()
        self.book(hour=14)
        longer = {"condition_level": 3, **self.typed("500"), "hand_minutes": "600"}
        page = self.tap(job, "hand-minutes", **longer)
        self.assertContains(page, "Outside the rules. Reason needed.")
        page = self.save(job, **longer)
        self.assertContains(page, "Give a reason, or pick another time.", status_code=400)
        self.assertEqual(job.total_before_tax, D("250.00"))
        self.client.force_login(self.helper_user)
        self.assertContains(self.save(job, **longer, override_reason="Trying anyway"), "Only a manager can book off hours.", status_code=400)
        self.client.force_login(self.owner_user)
        self.assertEqual(self.save(job, **longer, override_reason="The second job can wait").status_code, 302)
        self.assertEqual(RuleOverride.objects.get().reason, "The second job can wait")

    def test_staff_can_reprice_but_not_add_what_does_not_go(self):
        exterior = Service.objects.get(name="Exterior Only")
        job = self.book(service=exterior, level=None)
        self.client.force_login(self.helper_user)
        self.save(job, add_ons=[self.seats.pk])
        self.assertNotIn("Seat Extraction", list(job.lines.values_list("description", flat=True)))
        self.assertEqual(self.save(job, **self.typed("90")).status_code, 302)
        self.assertEqual(job.total_before_tax, D("90.00"))

    def test_an_add_on_booked_outside_the_rules_stays_only_with_its_job(self):
        exterior = Service.objects.get(name="Exterior Only")
        job = self.book(service=exterior, level=None, add_ons=[self.seats], add_on_override=True)
        self.assertEqual(self.save(job, **self.typed("150")).status_code, 302)
        headlights = Service.objects.get(name="Headlight Restoration")
        self.assertContains(self.save(job, add_ons=[self.seats.pk, headlights.pk]), "Take it off, or change the job with Edit.", status_code=400)

    def test_a_paid_job_splits_its_payment_again(self):
        job = self.book()
        payment = payments.record(job, PaymentMethod.CASH, received=payments.balance(job), user=self.owner_user)
        self.save(job, **self.typed("200", "after"))
        payment.refresh_from_db()
        self.assertEqual((payment.amount, payment.tip), (D("200.00"), D("74.38")))
        job.refresh_from_db()
        self.assertIsNotNone(job.paid_at)

    def test_a_completed_job_offers_only_the_price_and_reason(self):
        job = self.book()
        booking.set_status(job, "completed")
        Appointment.objects.filter(pk=job.pk).update(drive_minutes=17)
        page = self.client.get(reverse("appointment-reprice", args=[job.pk]))
        for name in ("service", "condition_level", "add_ons", "text_customer"):
            self.assertNotContains(page, f'name="{name}"')
        self.assertEqual(self.save(job, condition_level=2, **self.typed("240")).status_code, 302)
        job.refresh_from_db()
        self.assertEqual((job.total_before_tax, job.quote.condition_level, job.drive_minutes), (D("240.00"), 1, 17))

    def test_a_canceled_job_offers_neither(self):
        job = self.book()
        Appointment.objects.filter(pk=job.pk).update(status="canceled")
        self.assertRedirects(self.save(job, **self.typed("100")), reverse("appointment", args=[job.pk]))
        self.assertEqual(job.total_before_tax, D("250.00"))
        for name in ("appointment", "appointment-payments"):
            self.assertNotContains(self.client.get(reverse(name, args=[job.pk])), reverse("appointment-reprice", args=[job.pk]))

    def test_an_imported_custom_job_offers_only_the_price(self):
        job = Appointment.objects.create(customer=self.customer, status="booked", source="import", scheduled_start=local(self.day))
        job.lines.create(position=0, kind=PricedLine.Kind.CUSTOM, description="Custom job", amount=D("100.00"))
        url = reverse("appointment-reprice", args=[job.pk])
        self.assertNotContains(self.client.get(url), 'name="service"')
        self.client.post(url, {**self.typed("120"), "reason": "Condition"})
        self.assertEqual((job.total_before_tax, job.lines.get(kind=ADJUSTMENT).amount), (D("120.00"), D("20.00")))

    def test_reprice_from_payment_goes_back_there(self):
        job = self.book()
        back = reverse("appointment-payments", args=[job.pk])
        self.assertContains(self.client.get(back), f'{reverse("appointment-reprice", args=[job.pk])}?next={back}')
        self.assertRedirects(self.save(job, **self.typed("200"), next=back), back)

    def test_the_old_final_price_address_still_works(self):
        job = self.book()
        self.assertNotContains(self.client.get(reverse("appointment", args=[job.pk])), "final_price")
        self.client.post(reverse("appointment-final-price", args=[job.pk]), {"final_price": "230.00", "reason": "Invented"})
        self.assertEqual(job.total_before_tax, D("230.00"))

    def test_a_vehicle_is_not_needed(self):
        job = self.book()
        Appointment.objects.filter(pk=job.pk).update(vehicle=None)
        Vehicle.objects.filter(pk=self.vehicle.pk).update(active=False)
        self.assertEqual(self.save(job, condition_level=2).status_code, 302)


class ShortNameTests(SimpleTestCase):
    def test_every_priced_service_has_one(self):
        from pathlib import Path

        matrix = next(folder / "data/price-matrix.csv" for folder in Path(__file__).resolve().parents if (folder / "data/price-matrix.csv").exists())
        self.assertLessEqual({line.split(",")[0] for line in matrix.read_text().splitlines()[1:] if line}, set(SHORT_NAMES))
