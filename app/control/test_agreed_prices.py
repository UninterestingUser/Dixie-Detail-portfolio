"""Changing a booked job keeps its agreed price (decision 0188): what is on it
stays to the cent, and what is added gets the current price. Jobs here are
booked under the pricebook in data/, with a dearer one in effect on their
dates since. Every name, address and amount is made up."""

import datetime
import re
from decimal import Decimal
from unittest import mock

from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from appointments import booking, repricing
from appointments.models import Appointment
from billing import payments
from billing.methods import PaymentMethod
from calendars.events import job_event
from messaging.models import Message
from pricebook.customer_pricing import new_price, update_jobs
from pricebook.models import ConditionLevel, CustomerPriceRule, Price, PricebookVersion, PricedLine, Service
from pricebook.pricing import base_price, hand_description, issue_hand_quote
from pricebook.publishing import affected_jobs, publish
from scheduling.models import RuleOverride
from vehicles.models import SizeVariant, VehicleClass

from .fixtures import local
from .test_move_reprice import ScreensTestCase

D = Decimal
PERCENT, DOLLARS, SET = (CustomerPriceRule.Kind.PERCENT_OFF, CustomerPriceRule.Kind.AMOUNT_OFF, CustomerPriceRule.Kind.SET_PRICE)
RISE = D("30.00")


class AgreedPricesTestCase(ScreensTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.interior, cls.exterior = Service.objects.get(name="Interior Only"), Service.objects.get(name="Exterior Only")
        cls.old = PricebookVersion.current()

    def dearer(self):
        """A newer pricebook in effect from today: every price $30 more and
        half an hour longer, and condition 2 at 20%, not 10%."""
        draft = PricebookVersion.new_draft()
        Price.objects.filter(version=draft).update(price=F("price") + RISE, one_person_service_hours=F("one_person_service_hours") + D("0.5"))
        ConditionLevel.objects.filter(version=draft, level=2).update(adjustment_percent=D("20"))
        draft.publish(timezone.localdate())
        return draft

    def agreed(self, **booked):
        """A job booked before the newer pricebook came."""
        with mock.patch.object(PricebookVersion, "current", return_value=self.old):
            job = self.book(**{"customer": self.customer, "vehicle": self.vehicle, **booked})
        self.new = PricebookVersion.objects.filter(number__gt=self.old.number).first() or self.dearer()
        return job

    def rule(self, kind, value, services, **fields):
        rule = CustomerPriceRule.objects.create(customer=self.customer, name="Invented", kind=kind, value=D(value), all_vehicles=True, **fields)
        rule.services.set(services)
        return rule

    def standard(self, version, service, size=None):
        return base_price(version, service, (size or self.two_rows).vehicle_class, size or self.two_rows).price

    def lines(self, job):
        return [(line.kind, line.amount, line.pricebook_version_id) for line in job.lines.order_by("position")]

    def ok(self, response):
        self.assertEqual(response.status_code, 302, re.findall(r'class="(?:warn|error|errorlist)[^>]*>(.*?)</', response.content.decode(), re.S))

    def fresh(self, job):
        return Appointment.objects.get(pk=job.pk)

    def edit_data(self, job, **changes):
        job = self.fresh(job)
        inputs = booking.inputs_from_appointment(job)
        start = timezone.localtime(job.scheduled_start)
        data = self.booking_data(
            start.date(), time=f"{start:%H:%M}", service=inputs.service.pk, vehicle_class=inputs.vehicle_class.pk,
            size_variant=inputs.size_variant.pk if inputs.size_variant else "", condition_level=str(inputs.condition_level or 1),
            crew_size=str(job.crew_size), add_ons=[a.pk for a in inputs.add_ons], hand_price=inputs.hand_amount or "", hand_minutes=inputs.hand_minutes or "")
        return {**data, **changes}

    def edit(self, job, **changes):
        return self.client.post(reverse("appointment-edit", args=[job.pk]), self.edit_data(job, **changes))

    def live(self, job, **changes):
        return self.client.post(reverse("appointment-price", args=[job.pk]), self.edit_data(job, **changes), headers={"HX-Request": "true"})


class LineByLineTests(AgreedPricesTestCase):
    def test_an_added_add_on_gets_the_new_price_and_the_rest_stay(self):
        job = self.agreed(level=2, add_ons=[self.carpet])
        before = self.lines(job)
        self.ok(self.save(job, add_ons=[self.carpet.pk, self.seats.pk], reason=""))
        self.assertEqual(self.lines(job), before + [("add_on", self.standard(self.new, self.seats), self.new.pk)])
        self.assertEqual(self.standard(self.new, self.seats), self.standard(self.old, self.seats) + RISE)

    def test_the_condition_goes_up_and_back_at_the_versions_own_percentage(self):
        for service in (self.full_detail, self.interior):
            with self.subTest(service.name):
                job = self.agreed(service=service)
                before, minutes = self.lines(job), job.time_on_site_minutes
                price = self.standard(self.old, service)
                self.ok(self.save(job, condition_level=2))
                extra = (price / 10).quantize(D("1"), rounding="ROUND_HALF_UP")
                self.assertEqual(self.lines(job), [*before, ("condition", extra, self.old.pk)])
                self.assertGreater(self.fresh(job).time_on_site_minutes, minutes)
                self.ok(self.save(self.fresh(job), condition_level=1))
                self.assertEqual((self.lines(job), self.fresh(job).time_on_site_minutes), (before, minutes))
                Appointment.objects.update(status="canceled")

    def test_an_add_on_taken_off_takes_only_its_own_line(self):
        job = self.agreed(level=2, add_ons=[self.carpet, self.seats])
        before = self.lines(job)
        seats = self.standard(self.old, self.seats)
        self.ok(self.save(job, add_ons=[self.carpet.pk], reason=""))
        self.assertEqual(self.lines(job), [line for line in before if line != ("add_on", seats, self.old.pk)])

    def test_a_different_main_service_gets_the_days_price_and_the_add_on_stays(self):
        job = self.agreed(add_ons=[self.seats])
        self.ok(self.save(job, service=self.interior.pk, condition_level=2))
        price = self.standard(self.new, self.interior)
        self.assertEqual(self.lines(job), [
            ("service", price, self.new.pk), ("condition", (price / 5).quantize(D("1"), rounding="ROUND_HALF_UP"), self.new.pk),
            ("add_on", self.standard(self.old, self.seats), self.old.pk)])

    def test_a_different_vehicle_prices_each_line_from_its_own_version(self):
        job = self.agreed()
        self.ok(self.save(job, add_ons=[self.seats.pk], reason=""))
        large = SizeVariant.objects.filter(vehicle_class__name="Large").order_by("-value").first()
        self.ok(self.edit(job, vehicle_class=large.vehicle_class.pk, size_variant=large.pk, reason="A larger SUV"))
        self.assertEqual(self.lines(job), [("service", self.standard(self.old, self.full_detail, large), self.old.pk),
                                           ("add_on", self.standard(self.new, self.seats, large), self.new.pk)])

    def test_an_edit_of_the_notes_or_the_day_leaves_the_price(self):
        job = self.agreed(level=2, add_ons=[self.seats])
        before, quote = self.lines(job), job.quote_id
        self.ok(self.edit(job, notes="Gate code 1234"))
        self.ok(self.edit(job, date=self.later.isoformat()))
        self.assertEqual((self.lines(job), self.fresh(job).quote_id), (before, quote))

    def test_an_on_site_adjustment_stays(self):
        job = self.agreed()
        booking.set_final_price(job, D("230.00"), "Invented")
        self.ok(self.save(job, condition_level=2, add_ons=[self.seats.pk]))
        self.assertEqual(job.lines.get(kind=PricedLine.Kind.ADJUSTMENT).amount, D("-20.00"))
        self.assertEqual(self.fresh(job).total_before_tax, D("250") + D("25") + self.standard(self.new, self.seats) - D("20"))

    def test_a_total_typed_after_tax_is_figured_again_from_the_lines(self):
        job = self.agreed()
        self.ok(self.client.post(reverse("appointment-reprice", args=[job.pk]), self.data(job, **self.typed("152", "after"))))
        agreed = self.fresh(job).total_before_tax
        self.assertEqual(payments.bill(self.fresh(job)).total, D("152.00"))
        self.ok(self.save(self.fresh(job), add_ons=[self.seats.pk], reason=""))
        job = self.fresh(job)
        self.assertEqual((job.total_before_tax, job.typed_total), (agreed + self.standard(self.new, self.seats), None))

    def test_the_calendar_event_is_as_long_as_the_job(self):
        job = self.agreed()
        self.ok(self.save(job, add_ons=[self.seats.pk], reason=""))
        job = self.fresh(job)
        event = job_event(job)
        start, end = (datetime.datetime.fromisoformat(event[side]["dateTime"]) for side in ("start", "end"))
        self.assertEqual((end - start).total_seconds() / 60, job.time_on_site_minutes)

    def test_completed_and_canceled_jobs_stay_as_they_are(self):
        for status in ("completed", "canceled"):
            job = self.agreed()
            Appointment.objects.filter(pk=job.pk).update(status=status)
            before = self.lines(job)
            self.save(job, add_ons=[self.seats.pk])
            self.assertEqual(self.lines(job), before)

    def test_new_in_the_booked_jobs_review_moves_the_whole_job(self):
        job = self.book(level=2, add_ons=[self.seats])
        draft = PricebookVersion.new_draft()
        Price.objects.filter(version=draft).update(price=F("price") + RISE)
        self.assertIn(job.pk, [found.appointment.pk for found in affected_jobs(draft, timezone.localdate())])
        publish(draft, timezone.localdate(), {job.pk: ("use_new", None)})
        self.assertEqual({version for _, _, version in self.lines(job)}, {draft.pk})
        self.assertEqual(job.lines.first().amount, self.standard(self.old, self.full_detail) + RISE)

    def test_an_imported_job(self):
        self.agreed()
        Appointment.objects.update(status="canceled")
        job = Appointment.objects.create(customer=self.customer, vehicle=self.vehicle, service_address=self.address, status="booked",
                                         source="import", scheduled_start=local(self.day), crew_size=1)
        vehicle = {"vehicle_class": self.crossover, "vehicle_class_name": "Medium", "size_variant": self.two_rows, "size_variant_value": 2}
        job.lines.create(position=0, kind="service", description="Full Detail", amount=D("210.00"), service=self.full_detail, **vehicle)
        job.lines.create(position=1, kind="add_on", description="Carpet Extraction (price included in the first line)", amount=D("0.00"),
                         service=self.carpet, **vehicle)
        job.lines.create(position=2, kind="adjustment", description="Price adjustment", amount=D("-10.00"), reason="Imported")
        self.ok(self.save(job, add_ons=[self.carpet.pk, self.seats.pk], condition_level=1, reason=""))
        self.assertEqual(sorted(amount for _, amount, _ in self.lines(job)), sorted([D("210"), D("0"), D("-10"), self.standard(self.new, self.seats)]))
        # With no version on its line, the condition is the day's.
        self.ok(self.save(self.fresh(job), condition_level=2))
        self.assertEqual(job.lines.get(kind="condition").amount, D("42.00"))
        self.assertEqual(job.lines.get(service=self.full_detail, kind="service").amount, D("210.00"))


class CustomerPricingTests(AgreedPricesTestCase):
    def discounts(self, job):
        return [line.amount for line in job.lines.filter(kind=PricedLine.Kind.CUSTOMER_PRICE)]

    def test_a_rule_changed_or_ended_since_leaves_the_discount(self):
        for change in ({"value": D("50")}, {"ends_on": timezone.localdate() - datetime.timedelta(days=1)}):
            with self.subTest(str(change)):
                rule = self.rule(PERCENT, "10", [self.full_detail])
                job = self.agreed()
                self.assertEqual(self.discounts(job), [D("-25.00")])
                for name, value in change.items():
                    setattr(rule, name, value)
                rule.save()
                self.ok(self.save(job, add_ons=[self.seats.pk], reason=""))
                self.assertEqual(self.discounts(job), [D("-25.00")])
                # The condition moves the percentage as it was given.
                self.ok(self.save(self.fresh(job), condition_level=2))
                self.assertEqual(self.discounts(job), [D("-27.50")])
                Appointment.objects.update(status="canceled")
                CustomerPriceRule.objects.update(ends_on=timezone.localdate() - datetime.timedelta(days=1))

    def test_only_a_rule_that_names_the_add_on_comes_off_it(self):
        rule = self.rule(PERCENT, "10", [self.full_detail])
        job = self.agreed()
        self.ok(self.save(job, add_ons=[self.carpet.pk], reason=""))
        self.assertEqual(self.discounts(job), [D("-25.00")])
        rule.services.add(self.seats)
        self.ok(self.save(self.fresh(job), add_ons=[self.carpet.pk, self.seats.pk], reason=""))
        self.assertEqual(sum(self.discounts(job)), D("-25.00") - self.standard(self.new, self.seats) / 10)

    def test_dollars_off_are_given_once(self):
        self.rule(DOLLARS, "20", [self.full_detail, self.seats])
        job = self.agreed()
        self.ok(self.save(job, add_ons=[self.seats.pk], reason=""))
        self.assertEqual(self.discounts(job), [D("-20.00")])

    def test_taking_off_an_add_on_takes_its_part_of_the_discount(self):
        self.rule(PERCENT, "10", [self.full_detail, self.seats])
        job = self.agreed(add_ons=[self.seats])
        self.ok(self.save(job, add_ons=[], reason=""))
        self.assertEqual(self.discounts(job), [D("-25.00")])

    def test_updating_jobs_from_a_rule_changes_only_the_discount(self):
        job = self.agreed(add_ons=[self.seats])
        before = self.lines(job)
        self.rule(PERCENT, "10", [self.full_detail])
        self.assertEqual(new_price(job), (job.total_before_tax, job.total_before_tax - D("25.00")))
        self.assertEqual(update_jobs(self.customer, [job.pk], "Invented"), 1)
        self.assertEqual([line for line in self.lines(job) if line[0] != "customer_price"], before)
        self.assertEqual(self.discounts(job), [D("-25.00")])


class AddOnBoxTests(AgreedPricesTestCase):
    def box(self, add_on, price, minutes=None):
        found = {f"add_on_price_{add_on.pk}": price}
        return found if minutes is None else {**found, f"add_on_minutes_{add_on.pk}": minutes}

    def test_picking_one_shows_its_box_at_the_standard_price_on_both_screens(self):
        job = self.agreed()
        standard = f"{self.standard(self.new, self.seats):.2f}"
        for page in (self.tap(job, "reprice-options", add_ons=[self.seats.pk]), self.live(job, add_ons=[self.seats.pk])):
            self.assertContains(page, "Seats price")
            self.assertEqual(self.value(page, f"add_on_price_{self.seats.pk}"), standard)
            self.assertNotContains(page, "Seats time")
        page = self.client.get(reverse("appointment-reprice", args=[job.pk]))
        self.assertNotContains(page, "Seats price")

    def test_a_typed_price_is_the_lines_price_and_later_changes_keep_it(self):
        self.rule(PERCENT, "10", [self.full_detail, self.seats])
        for typed in ("0", "50.00"):
            with self.subTest(typed):
                job = self.agreed()
                price = {"add_ons": [self.seats.pk], **self.box(self.seats, typed)}
                self.assertContains(self.save(job, **price, reason=""), "Pick a reason.", status_code=400)
                self.ok(self.save(job, **price))
                self.assertEqual(job.lines.get(service=self.seats).amount, D(typed))
                self.assertIn(f"Seats added at ${D(typed):.2f}, standard ${self.standard(self.new, self.seats)}", self.last_change(job))
                self.ok(self.save(self.fresh(job), condition_level=2))
                self.assertEqual(job.lines.get(service=self.seats).amount, D(typed))
                self.assertEqual(self.fresh(job).total_before_tax, D("247.50") + D(typed))
                Appointment.objects.update(status="canceled")

    def test_a_price_that_is_no_number_is_said(self):
        job = self.agreed()
        page = self.save(job, add_ons=[self.seats.pk], **self.box(self.seats, "lots"))
        self.assertContains(page, "Enter the Seats price as a number.", status_code=400)


class CustomPriceTests(AgreedPricesTestCase):
    def custom(self):
        job = self.agreed(level=3, hand_amount=D("420.00"), hand_minutes=480)
        self.assertTrue(job.quote.priced_by_hand)
        return job

    def van_job(self):
        """A Full-size Van booked from a quote request: no level, no prices."""
        self.agreed()
        Appointment.objects.update(status="canceled")
        van = VehicleClass.objects.get(name="Full-size Vans")
        quote = issue_hand_quote(self.full_detail, van, D("500.00"), 480, address=self.address,
                                 description=hand_description(self.full_detail, reference="Q-1234"))
        return booking.book_request(quote, self.customer, self.vehicle, local(self.day), address=self.address, user=self.owner_user, may_override=True)

    def test_an_add_on_goes_on_top_of_the_agreed_price_and_time(self):
        for screen in ("reprice", "edit"):
            with self.subTest(screen):
                job = self.custom()
                send = self.save if screen == "reprice" else self.edit
                self.ok(send(job, add_ons=[self.seats.pk], reason=""))
                job, seats = self.fresh(job), self.standard(self.new, self.seats)
                self.assertEqual([line[1] for line in self.lines(job)], [D("420.00"), seats])
                self.assertGreater(job.time_on_site_minutes, 480)
                inputs = booking.inputs_from_appointment(job)
                self.assertEqual((inputs.hand_amount, inputs.hand_minutes), (D("420.00"), 480))
                self.ok(send(job, add_ons=[], reason=""))
                job = self.fresh(job)
                self.assertEqual((job.total_before_tax, job.time_on_site_minutes), (D("420.00"), 480))
                Appointment.objects.update(status="canceled")

    def test_typing_over_the_price_sets_the_whole_jobs(self):
        job = self.custom()
        self.ok(self.save(job, add_ons=[self.seats.pk], reason=""))
        self.ok(self.save(self.fresh(job), **self.typed("600.00")))
        seats = self.standard(self.new, self.seats)
        self.assertEqual([line[1] for line in self.lines(job)], [D("600.00") - seats, seats])

    def test_a_vans_add_on_needs_a_price_and_a_time(self):
        for screen in ("reprice", "edit"):
            with self.subTest(screen):
                job = self.van_job()
                send, tap = (self.save, lambda **data: self.tap(job, "reprice-options", **data)) if screen == "reprice" else (
                    self.edit, lambda **data: self.live(job, **data))
                picked = {"add_ons": [self.seats.pk], "condition_level": "3"}
                page = tap(**picked)
                self.assertEqual(self.value(page, f"add_on_price_{self.seats.pk}"), "")
                self.assertContains(page, "Seats time")
                if screen == "reprice":
                    # The class has no price at condition 1 or 2 to offer.
                    self.assertNotContains(self.client.get(reverse("appointment-reprice", args=[job.pk])), 'name="condition_level"')
                    self.assertNotContains(send(job, **picked), 'name="condition_level"', status_code=400)
                refused = send(job, **picked, reason="Discount")
                self.assertIn("Enter a price for Seats.", refused.content.decode())
                self.assertIn("Pick a time for Seats.", refused.content.decode())
                boxes = {f"add_on_price_{self.seats.pk}": "90", f"add_on_minutes_{self.seats.pk}": "60"}
                self.ok(send(job, **picked, **boxes, reason="Discount"))
                job = self.fresh(job)
                self.assertEqual(([line[1] for line in self.lines(job)], job.time_on_site_minutes), ([D("500.00"), D("90.00")], 540))
                self.assertIn("quote request Q-1234", job.lines.first().description)
                Appointment.objects.update(status="canceled")

    def test_changing_to_custom_shows_the_versions_prices_above_the_price(self):
        job = self.agreed()
        for page in (self.tap(job, "reprice-options", condition_level=3), self.live(job, condition_level=3, hand_price="400", hand_minutes="480")):
            # The service's own version: 10%, not 20%.
            self.assertContains(page, "$250.00")
            self.assertContains(page, "$275.00")
        page = self.tap(job, "reprice-options", condition_level=3).content.decode()
        self.assertIn('<option value="210">3:30</option>', page)

    def test_a_custom_job_goes_back_to_a_condition_at_its_own_version(self):
        job = self.custom()
        self.ok(self.save(job, condition_level=2))
        self.assertEqual(self.lines(job), [("service", D("250.00"), self.old.pk), ("condition", D("25.00"), self.old.pk)])


class RulesTests(AgreedPricesTestCase):
    def at(self, hour, day=None):
        return self.agreed(day=day or self.day, hour=hour)

    def test_a_job_today_needs_no_off_hours_reason(self):
        job = self.at(8, day=timezone.localdate())
        page = self.tap(job, "reprice-options", add_ons=[self.seats.pk])
        self.assertNotContains(page, "Outside the rules.")
        self.ok(self.save(job, add_ons=[self.seats.pk], reason=""))
        self.assertFalse(RuleOverride.objects.exists())

    def test_one_that_runs_past_closing_or_into_the_next_job_does(self):
        # Closing time is for the second of two jobs in a day.
        for name, hour, service, beside in (("closing", 14, self.interior, 8), ("next job", 8, self.full_detail, 14)):
            with self.subTest(name):
                job = self.agreed(hour=hour, service=service)
                self.book(hour=beside)
                data = {"add_ons": [self.seats.pk, self.carpet.pk], "condition_level": 2}
                page = self.save(job, **data)
                self.assertContains(page, "Outside the rules. Reason needed.", status_code=400)
                self.ok(self.save(job, **data, override_reason="The customer is fine with it"))
                logged = RuleOverride.objects.get(appointment=job)
                self.assertEqual((logged.reason, logged.action), ("The customer is fine with it", "changed"))
                Appointment.objects.update(status="canceled")

    def test_a_shorter_job_is_not_checked(self):
        job = self.agreed(hour=14, add_ons=[self.seats, self.carpet])
        self.ok(self.save(job, add_ons=[self.carpet.pk], reason=""))
        self.assertFalse(RuleOverride.objects.exists())


class ReasonAndTextTests(AgreedPricesTestCase):
    def test_only_an_add_on_at_its_standard_price_needs_no_reason(self):
        job = self.agreed(add_ons=[self.carpet])
        self.assertContains(self.save(job, condition_level=2, reason="Other"), "Give the reason.", status_code=400)
        self.assertContains(self.save(job, service=self.exterior.pk, add_ons=[], reason=""), "Pick a reason.", status_code=400)
        self.assertContains(self.edit(job, condition_level="2"), "Give a reason")
        self.ok(self.save(job, add_ons=[], reason=""))
        self.ok(self.edit(job, add_ons=[self.seats.pk]))

    def text_on(self, page):
        return bool(re.search(r'name="text_customer"[^>]*checked', page.content.decode()))

    def test_text_customer_is_off_for_the_condition_alone_until_tapped(self):
        job = self.agreed()
        page = self.tap(job, "reprice-options", condition_level=2, text_shown="on")
        self.assertFalse(self.text_on(page))
        off = self.data(job, condition_level=2, text_shown="off")
        del off["text_customer"]
        self.assertFalse(self.text_on(self.client.post(reverse("appointment-reprice-price", args=[job.pk]), off)))
        self.ok(self.client.post(reverse("appointment-reprice", args=[job.pk]), off))
        self.assertEqual(self.notices(job), [])
        # Tapped on, it stays on.
        tapped = self.data(self.fresh(job), condition_level=1, text_shown="off")
        self.assertTrue(self.text_on(self.client.post(reverse("appointment-reprice-price", args=[job.pk]), tapped)))
        self.ok(self.client.post(reverse("appointment-reprice", args=[job.pk]), tapped))
        self.assertEqual(len(self.notices(job)), 1)

    def test_text_customer_is_on_for_other_changes(self):
        job = self.agreed()
        off = self.data(job, add_ons=[self.seats.pk], text_shown="off")
        del off["text_customer"]
        self.assertTrue(self.text_on(self.client.post(reverse("appointment-reprice-price", args=[job.pk]), off)))
        self.ok(self.save(job, add_ons=[self.seats.pk], reason="", text_shown="on"))
        self.assertEqual(Message.objects.filter(appointment=job, kind=Message.Kind.CHANGE_NOTICE).count(), 1)

    def test_paid_ahead_says_what_becomes_a_tip(self):
        job = self.agreed(add_ons=[self.seats])
        total = payments.bill(job).total
        payments.record(job, PaymentMethod.CASH, received=total, user=self.owner_user)
        page = self.tap(job, "reprice-options", add_ons=[])
        over = total - payments.total_at(job, D("250.00"))
        self.assertContains(page, f"${over} paid over becomes a tip. Refund it if it isn’t.")
        self.ok(self.save(job, add_ons=[], reason=""))
        self.assertEqual(self.fresh(job).payments.get().tip, over)
        self.assertNotContains(self.tap(self.fresh(job), "reprice-options", add_ons=[self.seats.pk]), "becomes a tip")

    def test_the_log_says_what_changed_with_who_and_why(self):
        job = self.agreed()
        self.ok(self.save(job, condition_level=2, reason="Condition"))
        changed = job.history.first()
        self.assertEqual(changed.history_change_reason,
                         "Condition 1 to 2 · $250.00 to $275.00 before tax · 5 hours to 5 hours 30 min\nReason: Condition")
        self.assertEqual(changed.history_user, self.owner_user)
        self.assertEqual(job.history.filter(history_type="~").count(), 1)
        page = self.client.get(reverse("appointment", args=[job.pk]))
        self.assertContains(page, "Condition 1 to 2 · $250.00 to $275.00 before tax · 5 hours to 5 hours 30 min")
        self.assertContains(page, "Reason: Condition")
        self.ok(self.save(self.fresh(job), add_ons=[self.seats.pk], reason=""))
        self.assertTrue(self.last_change(job).startswith("Seats added · $275.00 to "))
        self.assertNotIn("Reason", self.last_change(job))


class SamePriceTests(AgreedPricesTestCase):
    def test_reprice_and_edit_come_to_the_same_price_and_save_what_they_show(self):
        seats = {f"add_on_price_{self.seats.pk}": "55.00"}
        for name, booked, changes in (
            ("condition", {"add_ons": [self.carpet]}, {"condition_level": "2"}),
            ("add-on", {"level": 2}, {"add_ons": [self.seats.pk]}),
            ("typed add-on", {}, {"add_ons": [self.seats.pk], **seats}),
            ("taken off", {"add_ons": [self.carpet, self.seats]}, {"add_ons": [self.carpet.pk]}),
            ("service", {"add_ons": [self.carpet]}, {"service": self.interior.pk}),
            ("custom", {"level": 3, "hand_amount": D("420.00"), "hand_minutes": 480}, {"add_ons": [self.seats.pk]}),
        ):
            with self.subTest(name):
                self.rule(PERCENT, "10", [self.full_detail])
                by_reprice, by_edit = self.agreed(day=self.day, **booked), self.agreed(day=self.later, **booked)
                shown = self.tap(by_reprice, "reprice-options", **changes), self.live(by_edit, **changes)
                extra = {"override_reason": "Invented"}
                self.ok(self.save(by_reprice, **changes, **extra))
                self.ok(self.edit(by_edit, **changes, **extra, reason="Discount"))
                self.priced_as(by_reprice, by_edit)
                price = f"${self.fresh(by_edit).total_before_tax:,.2f}"
                for page in shown:
                    self.assertContains(page, price)
                Appointment.objects.update(status="canceled")
                CustomerPriceRule.objects.update(ends_on=timezone.localdate() - datetime.timedelta(days=1))

    def priced_as(self, one, other):
        one, other = self.fresh(one), self.fresh(other)
        self.assertEqual(self.lines(one), self.lines(other))
        self.assertEqual(one.time_on_site_minutes, other.time_on_site_minutes)

    def test_work_out_saves_nothing(self):
        job = self.agreed()
        before = self.fields(job)
        inputs = booking.inputs_from_appointment(job)
        inputs.add_ons = [self.seats]
        repricing.work_out(job, inputs)
        self.assertEqual(self.fields(job), before)
