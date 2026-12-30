"""Promotions priced into every booking made while they run (decision 0189):
which apply and when, on each screen of the control app, and on booked jobs.
Every name, address and amount is made up."""

import datetime
import io
from contextlib import contextmanager
from decimal import Decimal
from unittest import mock

from django.core.management import CommandError, call_command
from django.urls import reverse
from django.utils import timezone

from appointments import booking, repricing
from appointments.models import Appointment, AppointmentLine
from billing.tax import tax_line_for_appointment
from pricebook.customer_pricing import affected_jobs, update_jobs
from pricebook.models import CustomerPriceRule, PricedLine, PricebookVersion
from pricebook.publishing import affected_jobs as jobs_a_version_changes
from promotions import offers
from promotions.models import Promotion

from .fixtures import chips, local, picked
from .test_agreed_prices import AgreedPricesTestCase

D = Decimal
PERCENT, DOLLARS = Promotion.Kind.PERCENT_OFF, Promotion.Kind.AMOUNT_OFF
LINE = PricedLine.Kind.PROMOTION


def days(count):
    return datetime.timedelta(days=count)


class PromotionsTestCase(AgreedPricesTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def sale(self, value="20", services=None, name="Invented Sale", kind=PERCENT, starts=0, ends=5, **fields):
        promotion = Promotion.objects.create(name=name, kind=kind, value=D(value), starts_on=self.today + days(starts), ends_on=self.today + days(ends), **fields)
        promotion.services.set([self.full_detail] if services is None else services)
        return promotion

    @contextmanager
    def at(self, day, hour=12, minute=0):
        """As if it were that moment, Eastern."""
        with mock.patch("django.utils.timezone.now", return_value=local(day, hour, minute)):
            yield

    def off(self, job):
        """[(name, amount)] of the job's promotion lines."""
        return [(line.description, line.amount) for line in self.fresh(job).lines.filter(kind=LINE).order_by("position")]

    def total(self, job):
        return self.fresh(job).total_before_tax


class WhichApplyTests(PromotionsTestCase):
    def test_percent_and_dollars_come_off_the_booking(self):
        self.sale("20")
        job = self.book()
        self.assertEqual((self.off(job), self.total(job)), ([("Invented Sale", D("-50.00"))], D("200.00")))
        Promotion.objects.update(kind=DOLLARS, value=D("30"))
        self.assertEqual(self.off(self.book(day=self.later)), [("Invented Sale", D("-30.00"))])

    def test_the_first_and_the_last_day_up_to_midnight_eastern(self):
        self.sale(starts=2, ends=4)
        for day, hour, minute, applies in ((1, 23, 59, False), (2, 0, 0, True), (4, 23, 59, True), (5, 0, 0, False)):
            with self.subTest(day=day, hour=hour), self.at(self.today + days(day), hour, minute):
                self.assertEqual(bool(offers.active_at()), applies)
                self.assertEqual(bool(self.off(self.book(day=self.day + days(21)))), applies)
                Appointment.objects.update(status="canceled")

    def test_the_day_it_is_booked_counts_not_the_jobs_day(self):
        self.sale(ends=0)
        self.assertEqual(self.off(self.book()), [("Invented Sale", D("-50.00"))])
        Promotion.objects.update(starts_on=self.day, ends_on=self.day)
        Appointment.objects.update(status="canceled")
        self.assertEqual(self.off(self.book()), [])

    def test_an_add_on_is_covered_or_not(self):
        self.sale("10", [self.seats])
        job = self.book(add_ons=[self.carpet, self.seats])
        self.assertEqual(self.off(job), [("Invented Sale", -self.standard(self.old, self.seats) / 10)])
        self.assertEqual(self.off(self.book(day=self.later, add_ons=[self.carpet])), [])

    def test_a_maintenance_plan_only_when_picked(self):
        promotion = self.sale("20", [self.full_detail, self.seats])
        self.assertEqual(self.off(self.book(service=self.monthly, level=None)), [])
        promotion.services.add(self.monthly)
        self.assertEqual(len(self.off(self.book(day=self.later, service=self.monthly, level=None))), 1)

    def test_two_promotions_on_one_job_and_one_to_a_service(self):
        self.sale("20", [self.full_detail])
        self.sale("15", [self.seats], name="Seats Sale", kind=DOLLARS)
        self.sale("5", [self.full_detail, self.seats], name="Small Sale")
        self.assertEqual(self.off(self.book(add_ons=[self.seats])), [("Invented Sale", D("-50.00")), ("Seats Sale", D("-15.00"))])

    def test_dollars_come_off_once_a_job_and_never_below_zero(self):
        self.sale("30", [self.full_detail, self.seats], kind=DOLLARS)
        self.assertEqual(self.off(self.book(add_ons=[self.seats])), [("Invented Sale", D("-30.00"))])
        Promotion.objects.update(value=D("9999"))
        job = self.book(day=self.later, add_ons=[self.seats])
        self.assertEqual(self.total(job), D("0.00"))

    def test_the_better_of_a_customers_rule_and_a_promotion(self):
        self.sale("20")
        self.rule(CustomerPriceRule.Kind.PERCENT_OFF, "30", [self.full_detail])
        mine = {"customer": self.customer, "vehicle": self.vehicle}
        job = self.book(**mine)
        self.assertEqual((self.off(job), self.total(job)), ([], D("175.00")))
        CustomerPriceRule.objects.update(value=D("10"))
        job = self.book(day=self.later, **mine)
        self.assertEqual((self.off(job), self.total(job)), ([("Invented Sale", D("-50.00"))], D("200.00")))

    def test_the_tax_is_on_the_discounted_price_and_the_condition_is_discounted(self):
        self.sale("20")
        job = self.book(level=2)
        # 20% off $250 and its $25 condition line; then 9.75% of $220.
        self.assertEqual((self.off(job), self.total(job)), ([("Invented Sale", D("-55.00"))], D("220.00")))
        self.assertEqual(tax_line_for_appointment(self.fresh(job)).sales_tax, D("21.45"))

    def test_a_percent_rounds_to_the_cent_a_half_cent_up(self):
        self.sale("12.55", [self.seats])
        # 12.55% of $80 is $10.04; 12.33% of $250 is $30.825.
        self.assertEqual(self.off(self.book(add_ons=[self.seats])), [("Invented Sale", D("-10.04"))])
        Promotion.objects.get().services.set([self.full_detail])
        Promotion.objects.update(value=D("12.33"))
        self.assertEqual(self.off(self.book(day=self.later)), [("Invented Sale", D("-30.83"))])

    def test_a_typed_price_gets_none(self):
        self.sale()
        job = self.book(level=3, hand_amount=D("400"), hand_minutes=300)
        self.assertEqual((self.off(job), self.total(job)), ([], D("400.00")))

    def test_only_a_whole_sale_applies_by_itself(self):
        # As the import makes them, then each with one thing missing.
        Promotion.objects.create(name="Imported", kind=PERCENT, value=20, active=False)
        Promotion.objects.create(name="No dates", kind=PERCENT, value=20).services.set([self.full_detail])
        self.sale(name="No services", services=[])
        self.sale(name="Off", active=False)
        self.sale(name="Asks for a code", promo_code="INVENTED")
        self.sale(name="Free voucher", kind=Promotion.Kind.VOUCHER, promo_code="FREE1")
        self.sale(name="Fixed", kind=Promotion.Kind.FIXED_PRICE)
        self.assertEqual(offers.active_at(), [])
        self.assertEqual(self.off(self.book()), [])

    def test_only_the_first_visit_of_a_series(self):
        self.sale("20", [self.monthly])
        data = self.booking_data(self.day, service=self.monthly.pk, condition_level="", repeat="monthly", visits="3", override_reason="Invented")
        self.ok(self.client.post(reverse("appointment-new", args=[self.customer.pk]), data))
        visits = list(Appointment.objects.order_by("scheduled_start"))
        self.assertEqual([len(self.off(visit)) for visit in visits], [1, 0, 0])
        self.assertLess(self.total(visits[0]), self.total(visits[1]))


class ScreenTests(PromotionsTestCase):
    def data_for(self, **changes):
        data = {"name": "Christmas Sale 20%", "starts_on": self.today, "ends_on": self.today + days(3), "kind": PERCENT, "value": "20",
                "applies_to": "bookings", "services": [self.full_detail.pk, self.seats.pk]}
        return {**data, **changes}

    def add(self, **changes):
        return self.client.post(reverse("promotion-new"), self.data_for(**changes))

    def test_add_with_the_services_in_three_groups_and_none_picked(self):
        page = self.client.get(reverse("promotion-new"))
        text = page.content.decode()
        self.assertLess(text.index(">Main<"), text.index(">Add-ons<"))
        self.assertLess(text.index(">Add-ons<"), text.index(">Maintenance<"))
        self.assertEqual(picked(page, "services"), [])
        self.assertEqual({name for _, name, _ in chips(page, "services")} & {"Full Detail", "Seats", "Monthly"}, {"Full Detail", "Seats", "Monthly"})
        self.assertEqual([name for _, name, _ in chips(page, "kind")], ["Percent", "Dollars"])
        self.assertRedirects(self.add(), reverse("promotions"))
        promotion = Promotion.objects.get()
        self.assertTrue(promotion.applies_by_itself)
        self.assertEqual(set(promotion.services.all()), {self.full_detail, self.seats})

    def test_what_is_refused(self):
        for changes, words in (
            ({"services": []}, "Pick at least one."), ({"starts_on": ""}, "This field is required."), ({"ends_on": ""}, "This field is required."),
            ({"value": "0"}, "Enter more than zero."), ({"value": "101"}, "A percent is at most 100."),
            ({"ends_on": self.today - days(1)}, "The last day can&#x27;t be before the first."),
        ):
            with self.subTest(words=words):
                self.assertContains(self.add(**changes), words)
        self.assertFalse(Promotion.objects.exists())
        Promotion.objects.create(name="christmas sale 20%", kind=PERCENT, value=20, active=False)
        self.assertContains(self.add(), "A past import or code has that name.")

    def test_the_list_is_active_upcoming_and_ended_without_the_imported(self):
        self.sale(name="Now Sale")
        self.sale(name="Next Sale", starts=3)
        self.sale(name="Past Sale", starts=-9, ends=-1)
        Promotion.objects.create(name="Imported", kind=PERCENT, value=20, active=False)
        text = self.client.get(reverse("promotions")).content.decode()
        order = [text.index(words) for words in (">Active<", "Now Sale", ">Upcoming<", "Next Sale", ">Ended<", "Past Sale")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("Imported", text)
        self.assertContains(self.client.get(reverse("settings")), "1 active")

    def test_managers_only(self):
        promotion = self.sale()
        self.client.force_login(self.helper_user)
        for name, args in (("promotions", []), ("promotion-new", []), ("promotion", [promotion.pk])):
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 403)
        for name in ("promotion-end", "promotion-delete"):
            self.assertEqual(self.client.post(reverse(name, args=[promotion.pk])).status_code, 403)
        self.assertTrue(Promotion.objects.get().active)

    def test_end_now_stops_it_at_once_and_new_dates_start_it_again(self):
        promotion = self.sale()
        self.client.post(reverse("promotion-end", args=[promotion.pk]))
        self.assertEqual(offers.active_at(), [])
        edit = reverse("promotion", args=[promotion.pk])
        self.assertContains(self.client.get(edit), "Ended. New dates start it again.")
        promotion.refresh_from_db()
        self.client.post(edit, self.data_for(name="Other Name", ends_on=promotion.ends_on))
        self.assertEqual(offers.active_at(), [])
        self.client.post(edit, self.data_for())
        self.assertEqual(len(offers.active_at()), 1)

    def test_an_upcoming_one_can_be_ended(self):
        promotion = self.sale(starts=3)
        self.client.post(reverse("promotion-end", args=[promotion.pk]))
        self.assertIn("Invented Sale", self.client.get(reverse("promotions")).content.decode().split(">Ended<")[1])

    def test_one_that_has_been_used_is_not_deleted(self):
        used, unused = self.sale(), self.sale(name="Unused", services=[self.carpet])
        self.book()
        self.assertNotContains(self.client.get(reverse("promotion", args=[used.pk])), ">Delete<")
        for promotion in (used, unused):
            self.client.post(reverse("promotion-delete", args=[promotion.pk]))
        self.assertEqual(list(Promotion.objects.all()), [used])


class BookingScreenTests(PromotionsTestCase):
    def price(self, **changes):
        return self.client.post(reverse("appointment-price-new", args=[self.customer.pk]), self.booking_data(self.day, **changes), headers={"HX-Request": "true"})

    def book_it(self, **changes):
        self.ok(self.client.post(reverse("appointment-new", args=[self.customer.pk]), self.booking_data(self.day, **changes)))
        return Appointment.objects.latest("pk")

    def test_the_row_shows_only_when_one_applies(self):
        self.assertEqual(chips(self.price(), "promotion"), [])
        self.sale("20", [self.seats])
        self.assertEqual(chips(self.price(), "promotion"), [])
        self.assertEqual([(name, on) for _, name, on in chips(self.price(add_ons=[self.seats.pk]), "promotion")], [("Invented Sale", True), ("None", False)])

    def test_none_and_another_one(self):
        one, other = self.sale("20"), self.sale("10", name="Other Sale")
        page = self.price()
        self.assertEqual(picked(page, "promotion"), [str(one.pk)])
        self.assertContains(page, "$200.00")
        sent = {"promotion_auto": str(one.pk)}
        self.assertContains(self.price(promotion="none", **sent), "$250.00")
        self.assertContains(self.price(promotion=str(other.pk), **sent), "$225.00")
        self.assertEqual(self.total(self.book_it(promotion=str(other.pk), **sent)), D("225.00"))
        Appointment.objects.update(status="canceled")
        self.assertEqual(self.total(self.book_it(promotion="none", **sent)), D("250.00"))
        Appointment.objects.update(status="canceled")
        self.assertEqual(self.total(self.book_it()), D("200.00"))

    def test_the_row_picks_itself_again_as_the_services_change(self):
        one, seats = self.sale("20"), self.sale("10", [self.seats], name="Seats Sale")
        page = self.price(add_ons=[self.seats.pk], promotion=str(one.pk), promotion_auto=str(one.pk))
        self.assertEqual([name for _, name, on in chips(page, "promotion") if on], ["Invented Sale + Seats Sale"])
        # Picked by hand, it stays while it applies.
        page = self.price(add_ons=[self.seats.pk], promotion=str(seats.pk), promotion_auto=f"{one.pk}-{seats.pk}")
        self.assertEqual(picked(page, "promotion"), [str(seats.pk)])
        self.assertEqual(picked(self.price(promotion=str(seats.pk), promotion_auto=f"{one.pk}-{seats.pk}"), "promotion"), [str(one.pk)])

    def test_a_custom_price_needs_a_reason_and_gets_no_discount(self):
        self.sale()
        self.rule(CustomerPriceRule.Kind.PERCENT_OFF, "30", [self.full_detail])
        page = self.price(custom_price="190", custom_reason="Invented reason")
        self.assertContains(page, "$190.00")
        self.assertContains(page, "-$60.00")
        self.assertEqual(chips(page, "promotion"), [])
        refused = self.client.post(reverse("appointment-new", args=[self.customer.pk]), self.booking_data(self.day, custom_price="190"))
        self.assertContains(refused, "Give the reason for the price.")
        job = self.book_it(custom_price="190", custom_reason="Invented reason")
        self.assertEqual([(line.kind, line.amount, line.reason) for line in job.lines.all()],
                         [("service", D("250.00"), ""), ("adjustment", D("-60.00"), "Invented reason")])
        # The customer's rule never comes off it later.
        self.assertEqual(affected_jobs(self.customer), [])

    def test_edit_has_neither(self):
        self.sale()
        page = self.live(self.book())
        self.assertEqual(chips(page, "promotion"), [])
        self.assertNotContains(self.client.get(reverse("appointment-edit", args=[Appointment.objects.get().pk])), 'name="custom_price"')


class PriceAndBookTests(PromotionsTestCase):
    def search(self, **changes):
        return self.client.get(reverse("check-availability"), {
            "by_class": "1", "vehicle_class": self.crossover.pk, "size": "2", "service": self.full_detail.pk, **changes}, headers={"HX-Request": "true"})

    def test_it_shows_the_line_and_the_chips_and_the_pick_goes_to_the_booking(self):
        self.sale("20")
        other = self.sale("10", name="Other Sale")
        page = self.search()
        self.assertContains(page, '<strong class="mid" data-price>$200.00</strong>')
        self.assertContains(page, "<td>Invented Sale</td>")
        self.assertNotContains(page, "&amp;promotion=")
        auto = picked(page, "promotion")[0]
        page = self.search(promotion=str(other.pk), promotion_auto=auto)
        self.assertContains(page, "data-price>$225.00<")
        self.assertContains(page, f"promotion={other.pk}")
        self.assertContains(self.search(promotion="none", promotion_auto=auto), "data-price>$250.00<")
        # The booking opens with the pick, and the customer step says its price.
        form = self.client.get(reverse("appointment-new", args=[self.customer.pk]), {"promotion": str(other.pk)})
        self.assertContains(form, f'name="promotion" value="{other.pk}"')
        step = self.client.get(reverse("availability-book"), {
            "service": self.full_detail.pk, "vehicle_class": self.crossover.pk, "size_variant": self.two_rows.pk, "condition_level": "1", "promotion": "none"})
        self.assertContains(step, "$250.00")

    def test_no_promotion_no_row(self):
        self.assertEqual(chips(self.search(), "promotion"), [])


class BookedJobTests(PromotionsTestCase):
    def test_adding_editing_or_ending_one_leaves_booked_jobs_alone(self):
        before = self.book()
        sale = self.sale("20")
        during = self.book(day=self.later, add_ons=[self.seats])
        lines = [self.lines(before), self.lines(during)]
        sale.value, sale.name = D("50"), "Bigger Sale"
        sale.save()
        sale.services.set([self.full_detail, self.seats])
        self.assertEqual([self.lines(before), self.lines(during)], lines)
        self.client.post(reverse("promotion-end", args=[sale.pk]))
        self.assertEqual([self.lines(before), self.lines(during)], lines)
        # Nor does a change to the job: a condition is figured at 20%, as given.
        self.ok(self.save(during, condition_level=2, reason="Condition"))
        self.assertEqual(self.off(during), [("Invented Sale", D("-55.00"))])

    def test_a_service_added_on_reprice_or_edit_gets_the_one_running_that_day(self):
        sale = self.sale("10", [self.seats], starts=-3, ends=0)
        for change, day in ((self.save, self.day), (self.edit, self.later)):
            with self.subTest(change=change.__name__):
                with self.at(self.today - days(5)):
                    job = self.book(day=day)
                before = self.lines(job)
                self.ok(change(job, add_ons=[self.carpet.pk, self.seats.pk]))
                self.assertEqual(self.off(job), [("Invented Sale", D("-8.00"))])
                self.assertEqual(self.lines(job)[:1], before)
        with self.at(self.today - days(5)):
            late = self.book(day=self.day + days(14))
        Promotion.objects.filter(pk=sale.pk).update(ends_on=self.today - days(1))
        self.ok(self.save(late, add_ons=[self.seats.pk], reason=""))
        self.assertEqual((self.off(late), self.total(late)), ([], D("330.00")))

    def test_an_add_on_with_a_typed_price_gets_none(self):
        job = self.book()
        self.sale("10", [self.seats])
        self.ok(self.save(job, add_ons=[self.seats.pk], **{f"add_on_price_{self.seats.pk}": "50.00"}))
        self.assertEqual((self.off(job), self.total(job)), ([], D("300.00")))

    def test_an_add_on_beside_a_custom_price_gets_it_and_keeps_it(self):
        self.sale("10", [self.full_detail, self.seats])
        job = self.book(level=3, hand_amount=D("400"), hand_minutes=300)
        self.ok(self.save(job, condition_level=3, hand_minutes="300", add_ons=[self.seats.pk], reason=""))
        self.assertEqual((self.off(job), self.total(job)), ([("Invented Sale", D("-8.00"))], D("472.00")))
        Promotion.objects.update(active=False)
        self.ok(self.save(self.fresh(job), condition_level=3, hand_minutes="300", add_ons=[self.seats.pk, self.carpet.pk], reason=""))
        self.assertEqual(self.off(job), [("Invented Sale", D("-8.00"))])

    def test_dollars_already_off_the_job_do_not_come_off_again(self):
        self.sale("30", [self.full_detail, self.seats], kind=DOLLARS)
        job = self.book()
        self.ok(self.save(job, add_ons=[self.seats.pk], reason=""))
        self.assertEqual(self.off(job), [("Invented Sale", D("-30.00"))])

    def test_a_customers_new_rule_keeps_the_better_one_at_its_old_terms(self):
        sale = self.sale("20")
        job = self.book(customer=self.customer, vehicle=self.vehicle)
        Promotion.objects.filter(pk=sale.pk).update(value=D("1"), active=False)
        rule = self.rule(CustomerPriceRule.Kind.PERCENT_OFF, "10", [self.full_detail])
        self.assertEqual(affected_jobs(self.customer), [])
        CustomerPriceRule.objects.filter(pk=rule.pk).update(value=D("30"))
        update_jobs(self.customer, [job.pk], "Invented")
        self.assertEqual((self.off(job), self.total(job)), ([], D("175.00")))

    def test_new_in_the_pricebooks_review_keeps_the_promotion_as_given(self):
        sale = self.sale("20")
        job = self.book()
        sale.value = D("50")
        sale.save()
        self.client.post(reverse("promotion-end", args=[sale.pk]))
        found = next(row for row in jobs_a_version_changes(self.dearer(), self.today) if row.appointment == job)
        self.assertEqual(found.new_total, D("224.00"))
        booking.reprice(job, booking.inputs_from_appointment(job), "New price", version=PricebookVersion.current())
        self.assertEqual(self.total(job), D("224.00"))


class RepriceChipTests(PromotionsTestCase):
    def test_no_row_when_none_applies(self):
        self.assertEqual(chips(self.client.get(reverse("appointment-reprice", args=[self.book().pk])), "promotion"), [])

    def test_one_is_added_by_hand_and_discount_picks_itself(self):
        job = self.book(add_ons=[self.seats])
        sale = self.sale("20")
        page = self.client.get(reverse("appointment-reprice", args=[job.pk]))
        self.assertEqual([(name, on) for _, name, on in chips(page, "promotion")], [("Invented Sale", False), ("None", True)])
        self.assertEqual(self.off(job), [])
        sent = {"promotion": str(sale.pk), "promotion_auto": "none", "reason": ""}
        page = self.tap(job, "reprice-promotion", **sent)
        self.assertEqual(picked(page, "reason"), ["Discount"])
        self.assertContains(page, "$280.00")
        self.ok(self.save(job, reason="Discount", reason_auto="1", **{**self.typed_off(page), "promotion": str(sale.pk), "promotion_auto": "none"}))
        self.assertEqual((self.off(job), self.total(job)), ([("Invented Sale", D("-50.00"))], D("280.00")))
        self.assertIn("Invented Sale", self.last_change(job))

    def typed_off(self, page):
        """The price as the tap left it."""
        return {"price": self.value(page, "price"), "priced": self.value(page, "priced")}

    def test_one_is_taken_off_and_the_other_lines_keep_their_prices(self):
        sale = self.sale("20")
        seats = self.sale("10", [self.seats], name="Seats Sale")
        job = self.agreed(add_ons=[self.seats])
        auto = f"{sale.pk}-{seats.pk}"
        page = self.client.get(reverse("appointment-reprice", args=[job.pk]))
        self.assertEqual(picked(page, "promotion"), [auto])
        lines = [line for line in self.lines(job) if line[0] != "promotion"]
        self.ok(self.save(job, promotion=str(seats.pk), promotion_auto=auto))
        self.assertEqual(self.off(job), [("Seats Sale", D("-8.00"))])
        self.ok(self.save(self.fresh(job), promotion="none", promotion_auto=str(seats.pk)))
        self.assertEqual((self.off(job), self.lines(job)), ([], lines))

    def test_an_ended_one_stays_until_it_is_taken_off(self):
        sale = self.sale("20")
        job = self.book()
        self.client.post(reverse("promotion-end", args=[sale.pk]))
        page = self.client.get(reverse("appointment-reprice", args=[job.pk]))
        self.assertEqual([(name, on) for _, name, on in chips(page, "promotion")], [("Invented Sale", True), ("None", False)])
        self.ok(self.save(job, add_ons=[self.seats.pk], promotion=str(sale.pk), promotion_auto=str(sale.pk), reason=""))
        self.assertEqual(self.off(job), [("Invented Sale", D("-50.00"))])

    def test_a_customers_rule_on_the_job_stays_beside_a_picked_one(self):
        self.rule(CustomerPriceRule.Kind.AMOUNT_OFF, "20", [self.seats])
        job = self.book(add_ons=[self.seats], customer=self.customer, vehicle=self.vehicle)
        rule_line = self.lines(job)[-1]
        sale = self.sale("20")
        self.ok(self.save(job, promotion=str(sale.pk), promotion_auto="none"))
        self.assertEqual(self.off(job), [("Invented Sale", D("-50.00"))])
        self.assertIn(rule_line, self.lines(job))

    def test_the_screen_and_the_save_agree(self):
        sale = self.sale("20")
        job = self.book(level=2, add_ons=[self.seats])
        inputs = booking.inputs_from_appointment(job)
        self.assertEqual(repricing.work_out(job, inputs).job_total, self.total(job))
        inputs.picked_promotions = [sale]
        self.assertEqual(repricing.work_out(job, inputs).job_total, self.total(job))


class AdjustmentCommandTests(PromotionsTestCase):
    REASON = "Christmas Sale 20%"

    def priced_the_old_way(self, day, price, reason=None, **booked):
        job = self.book(day=day, **booked)
        booking.set_final_price(job, D(price), reason or self.REASON)
        return job

    def run_it(self, *args):
        out = io.StringIO()
        call_command("adjustments_to_promotion", self.REASON, *args, stdout=out)
        return out.getvalue()

    def test_only_exact_totals_change_and_a_dry_run_changes_nothing(self):
        exact = self.priced_the_old_way(self.day, "200.00", "christmas sale 20% off")
        completed = self.priced_the_old_way(self.later, "280.00", add_ons=[self.seats])
        a_cent_off = self.priced_the_old_way(self.day + days(14), "200.01")
        other = self.priced_the_old_way(self.day + days(21), "200.00", "Scratched door")
        canceled = self.priced_the_old_way(self.day + days(28), "200.00")
        Appointment.objects.filter(pk=completed.pk).update(status="completed")
        Appointment.objects.filter(pk=canceled.pk).update(status="canceled")
        jobs = [exact, completed, a_cent_off, other, canceled]
        was = [self.lines(job) for job in jobs]
        self.assertIn("3 jobs.", self.run_it())
        with self.assertRaises(CommandError):
            self.run_it("--apply")
        sale = self.sale("20", name="Christmas Sale 20%", starts=-9, ends=-1)
        said = self.run_it("--promotion", sale.name)
        self.assertIn("2 would change, 1 to check", said)
        self.assertEqual([self.lines(job) for job in jobs], was)

        said = self.run_it("--promotion", sale.name, "--apply")
        self.assertIn("2 changed to the promotion. 1 left for you to check.", said)
        self.assertIn("the promotion gives -50.00", said)
        for job, total in ((exact, "200.00"), (completed, "280.00")):
            self.assertEqual((self.off(job), self.total(job)), ([(sale.name, D("-50.00"))], D(total)))
            self.assertFalse(AppointmentLine.objects.filter(appointment=job, kind="adjustment").exists())
        self.assertEqual([self.lines(job) for job in jobs[2:]], was[2:])
        # Run again, there is only the one to check.
        self.assertIn("0 changed to the promotion. 1 left", self.run_it("--promotion", sale.name, "--apply"))

    def test_a_service_with_a_discount_already_is_left(self):
        self.sale("20")
        self.priced_the_old_way(self.day, "160.00")
        other = self.sale("20", name="Christmas Sale 20%", starts=-9, ends=-1)
        self.assertIn("0 would change, 1 to check", self.run_it("--promotion", other.name))
