"""Customer pricing rules (decision 0171): the pricing engine's step 4,
booking and changing jobs, the customer page, and updating booked jobs.
Prices come from data/price-matrix.csv: a Medium two-row Full Detail is
$250, Seat Extraction $80 and a Medium two-row Monthly Maintenance $125."""

import datetime
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment
from customers.models import Address
from geo.fixtures import import_fixture_rates
from messaging.models import Message
from pricebook.customer_pricing import affected_jobs, describe, overlaps, rules_for
from pricebook.models import CustomerPriceRule, Price, PricebookVersion, PricedLine
from pricebook.pricing import price_job
from pricebook.publishing import affected_jobs as pricebook_affected, publish
from promotions.models import Promotion
from vehicles.models import Vehicle

from .fixtures import JobsTestCase, local, open_day

PERCENT, AMOUNT, SET = CustomerPriceRule.Kind.PERCENT_OFF, CustomerPriceRule.Kind.AMOUNT_OFF, CustomerPriceRule.Kind.SET_PRICE


class RulesTestCase(JobsTestCase):
    def rule(self, kind, value, services, name="Grandfathered price", vehicles=None, **fields):
        rule = CustomerPriceRule.objects.create(customer=self.customer, name=name, kind=kind, value=Decimal(value),
                                                all_vehicles=vehicles is None, **fields)
        rule.services.set(services)
        if vehicles:
            rule.vehicles.set(vehicles)
        return rule

    def price(self, service=None, condition_level=1, add_ons=(), promotions=(), on=None, vehicle=None):
        on = on or timezone.localdate()
        return price_job(service or self.full_detail, self.crossover, size_variant=self.two_rows, condition_level=condition_level,
                         add_ons=list(add_ons), promotions=list(promotions), on=on,
                         customer_rules=rules_for(self.customer, vehicle or self.vehicle, on))

    def discounts(self, job):
        return [(line.kind, line.description, line.amount) for line in job.lines if line.amount < 0]

    def book(self, day=None, service=None, condition_level=1, add_ons=(), **inputs):
        inputs = booking.JobInputs(service or self.full_detail, self.crossover, self.two_rows, condition_level, list(add_ons),
                                   customer=self.customer, vehicle=self.vehicle, **inputs)
        return booking.book(self.customer, self.vehicle, local(day or open_day(14)), inputs, address=self.address)


class EngineTests(RulesTestCase):
    def test_percent_off_its_services_rounded_to_the_cent(self):
        self.rule(PERCENT, "12.5", [self.full_detail])
        job = self.price(add_ons=[self.seats])
        # 12.5% of $250 is $31.25; the add-on isn't covered.
        self.assertEqual(self.discounts(job), [("customer_price", "Grandfathered price", Decimal("-31.25"))])
        self.assertEqual(job.total_before_tax, Decimal("298.75"))

    def test_percent_off_covers_the_condition_line(self):
        self.rule(PERCENT, "10", [self.full_detail])
        # $250 + 10% for condition level 2 is $275; 10% off is $27.50.
        self.assertEqual(self.price(condition_level=2).total_before_tax, Decimal("247.50"))

    def test_amount_off_never_below_zero(self):
        self.rule(AMOUNT, "40", [self.seats])
        self.assertEqual(self.price(add_ons=[self.seats]).total_before_tax, Decimal("290.00"))
        self.rule(AMOUNT, "500", [self.seats], name="Seats free")
        job = self.price(add_ons=[self.seats])
        self.assertEqual(self.discounts(job), [("customer_price", "Seats free", Decimal("-80.00"))])
        self.assertEqual(job.total_before_tax, Decimal("250.00"))

    def test_set_price(self):
        rule = self.rule(SET, "100", [self.monthly])
        job = self.price(service=self.monthly)
        self.assertEqual(self.discounts(job), [("customer_price", "Grandfathered price", Decimal("-25.00"))])
        self.assertEqual(job.total_before_tax, Decimal("100.00"))
        line = job.lines[-1]
        self.assertEqual(line.customer_price_rule, rule)
        # The regular price stays visible on its own line.
        self.assertEqual(job.lines[0].amount, Decimal("125.00"))

    def test_set_price_at_condition_level_2(self):
        self.rule(SET, "200", [self.full_detail])
        # The set price takes the place of $250; the 10% is on $200, so $220.
        self.assertEqual(self.price(condition_level=2).total_before_tax, Decimal("220.00"))

    def test_a_set_price_above_the_regular_price_is_not_used(self):
        self.rule(SET, "300", [self.full_detail])
        self.assertEqual(self.discounts(self.price()), [])

    def test_the_lower_of_a_percentage_and_a_set_price_wins(self):
        self.rule(PERCENT, "10", [self.full_detail], name="Friends & Family")
        self.rule(SET, "200", [self.full_detail])
        self.assertEqual(self.discounts(self.price()), [("customer_price", "Grandfathered price", Decimal("-50.00"))])
        CustomerPriceRule.objects.filter(kind=PERCENT).update(value=Decimal("30"))
        self.assertEqual(self.discounts(self.price()), [("customer_price", "Friends & Family", Decimal("-75.00"))])

    def test_a_rule_and_a_promotion_on_the_same_service_give_the_lower_price(self):
        promotion = Promotion.objects.create(name="Spring Offer", kind=Promotion.Kind.AMOUNT_OFF, value=Decimal("30"))
        self.rule(SET, "200", [self.full_detail])
        job = self.price(promotions=[promotion])
        self.assertEqual(self.discounts(job), [("customer_price", "Grandfathered price", Decimal("-50.00"))])
        promotion.value = Decimal("60")
        promotion.save()
        self.assertEqual(self.discounts(self.price(promotions=[promotion])), [("promotion", "Spring Offer", Decimal("-60.00"))])

    def test_a_promotion_and_a_rule_on_different_services_both_apply(self):
        promotion = Promotion.objects.create(name="Seats Offer", kind=Promotion.Kind.AMOUNT_OFF, value=Decimal("20"))
        promotion.services.set([self.seats])
        self.rule(SET, "200", [self.full_detail])
        job = self.price(add_ons=[self.seats], promotions=[promotion])
        self.assertEqual(job.total_before_tax, Decimal("260.00"))

    def test_two_rules_on_different_services_both_apply(self):
        self.rule(SET, "200", [self.full_detail])
        self.rule(AMOUNT, "30", [self.seats], name="Seats deal")
        job = self.price(add_ons=[self.seats])
        self.assertEqual(len(self.discounts(job)), 2)
        self.assertEqual(job.total_before_tax, Decimal("250.00"))

    def test_two_promotions_on_the_same_service_no_longer_stack(self):
        one = Promotion.objects.create(name="One", kind=Promotion.Kind.AMOUNT_OFF, value=Decimal("20"))
        two = Promotion.objects.create(name="Two", kind=Promotion.Kind.PERCENT_OFF, value=Decimal("10"))
        job = price_job(self.full_detail, self.crossover, size_variant=self.two_rows, condition_level=1, promotions=[one, two])
        self.assertEqual(self.discounts(job), [("promotion", "Two", Decimal("-25.00"))])

    def test_a_rule_for_another_vehicle_does_not_apply(self):
        tahoe = Vehicle.objects.create(customer=self.customer, year=2019, make="Chevrolet", model="Tahoe", vehicle_class=self.crossover)
        self.rule(SET, "100", [self.monthly], vehicles=[tahoe])
        self.assertEqual(self.discounts(self.price(service=self.monthly)), [])
        self.assertEqual(self.price(service=self.monthly, vehicle=tahoe).total_before_tax, Decimal("100.00"))

    def test_a_retired_vehicle_gets_no_rule(self):
        self.rule(SET, "100", [self.monthly])
        Vehicle.objects.filter(pk=self.vehicle.pk).update(active=False)
        self.vehicle.refresh_from_db()
        self.assertEqual(self.discounts(self.price(service=self.monthly)), [])

    def test_another_customers_vehicle_gets_no_rule(self):
        self.rule(SET, "100", [self.monthly])
        other = Vehicle.objects.create(customer=self.helper_customer(), year=2020, make="Honda", model="CR-V", vehicle_class=self.crossover)
        self.assertEqual(self.discounts(self.price(service=self.monthly, vehicle=other)), [])

    def helper_customer(self):
        from customers.models import Customer

        return Customer.objects.create(first_name="Sam", last_name="Sample", mobile="4235550199")

    def test_start_and_end_dates(self):
        today = timezone.localdate()
        self.rule(SET, "100", [self.monthly], starts_on=today + datetime.timedelta(days=5), ends_on=today + datetime.timedelta(days=10))
        for days, total in ((4, "125.00"), (5, "100.00"), (10, "100.00"), (11, "125.00")):
            with self.subTest(days=days):
                on = today + datetime.timedelta(days=days)
                self.assertEqual(self.price(service=self.monthly, on=on).total_before_tax, Decimal(total))

    def test_rules_never_change_time(self):
        regular = price_job(self.monthly, self.crossover, size_variant=self.two_rows)
        self.rule(SET, "50", [self.monthly])
        job = self.price(service=self.monthly)
        self.assertEqual((job.service_minutes, job.time_on_site.total_minutes), (regular.service_minutes, regular.time_on_site.total_minutes))


class BookingTests(RulesTestCase):
    def test_booking_applies_the_rule_with_tax_on_the_lower_price(self):
        import_fixture_rates(today=timezone.localdate() - datetime.timedelta(days=30))
        self.address = Address.objects.create(
            customer=self.customer, line1="100 Example St NW", city="Cleveland", state="TN", zip_code="37311",
            latitude=Decimal("35.1612"), longitude=Decimal("-84.8770"), county="Bradley", verification="census",
        )
        rule = self.rule(SET, "100", [self.monthly])
        job = self.book(service=self.monthly)
        self.assertEqual(job.total_before_tax, Decimal("100.00"))
        # 9.75% of $100, not of $125.
        self.assertEqual(job.quote.sales_tax, Decimal("9.75"))
        line = job.lines.get(kind=PricedLine.Kind.CUSTOMER_PRICE)
        self.assertEqual((line.description, line.amount, line.customer_price_rule), ("Grandfathered price", Decimal("-25.00"), rule))
        self.assertTrue(rule.is_used)

    def test_a_hand_priced_job_is_never_changed(self):
        self.rule(PERCENT, "50", [self.full_detail])
        job = self.book(condition_level=3, hand_amount=Decimal("400"), hand_minutes=480)
        self.assertEqual(job.total_before_tax, Decimal("400.00"))
        self.assertFalse(job.lines.filter(kind=PricedLine.Kind.CUSTOMER_PRICE).exists())
        self.assertEqual(affected_jobs(self.customer), [])

    def test_booking_in_the_control_app_uses_the_rule(self):
        self.rule(SET, "200", [self.full_detail])
        self.client.post(reverse("appointment-new", args=[self.customer.pk]), self.booking_data(open_day(14)))
        self.assertEqual(Appointment.objects.get().total_before_tax, Decimal("200.00"))

    def test_the_live_price_shows_the_rules_line(self):
        self.rule(SET, "200", [self.full_detail])
        page = self.client.post(reverse("appointment-price-new", args=[self.customer.pk]), self.booking_data(open_day(14)))
        self.assertContains(page, "Grandfathered price")
        self.assertContains(page, "$200.00")

    def test_a_manager_turns_customer_pricing_off_for_one_job_with_a_reason(self):
        self.rule(SET, "200", [self.full_detail])
        data = self.booking_data(open_day(14), no_customer_pricing="on")
        page = self.client.post(reverse("appointment-new", args=[self.customer.pk]), data)
        self.assertContains(page, "Give the reason for not using the customer")
        self.client.post(reverse("appointment-new", args=[self.customer.pk]), {**data, "no_customer_pricing_reason": "Paid for a new vehicle"})
        job = Appointment.objects.get()
        self.assertEqual(job.total_before_tax, Decimal("250.00"))
        self.assertTrue(job.no_customer_pricing)
        self.assertEqual(job.history.first().history_change_reason, "Customer pricing off: Paid for a new vehicle")
        page = self.client.get(reverse("appointment", args=[job.pk]))
        self.assertContains(page, "Customer pricing not used for this job: Paid for a new vehicle")
        # Saved again, it stays off.
        self.client.post(reverse("appointment-edit", args=[job.pk]), {**data, "no_customer_pricing_reason": "Paid for a new vehicle", "notes": "Gate"})
        job.refresh_from_db()
        self.assertEqual(job.total_before_tax, Decimal("250.00"))

    def test_only_a_manager_sees_the_switch(self):
        self.rule(SET, "200", [self.full_detail])
        self.assertContains(self.client.get(reverse("appointment-new", args=[self.customer.pk])), "Don&#x27;t use customer pricing for this job")
        self.client.force_login(self.helper_user)
        page = self.client.get(reverse("appointment-new", args=[self.customer.pk]))
        if page.status_code == 200:
            self.assertNotContains(page, "use customer pricing for this job")

    def test_moving_a_job_into_a_rules_dates_reprices_it(self):
        late = open_day(30)
        self.rule(SET, "200", [self.full_detail], starts_on=late - datetime.timedelta(days=3))
        job = self.book(day=open_day(14))
        self.assertEqual(job.total_before_tax, Decimal("250.00"))
        self.client.post(reverse("appointment-edit", args=[job.pk]), {**self.booking_data(late), "no_text": "on"})
        job.refresh_from_db()
        self.assertEqual(job.total_before_tax, Decimal("200.00"))
        self.assertEqual(job.history.first().history_change_reason, "Details changed")
        self.assertEqual(job.history.all()[1].history_change_reason, "Customer pricing")

    def test_a_series_checks_each_visits_date(self):
        first = open_day(14)
        rule = self.rule(SET, "100", [self.monthly], ends_on=first + datetime.timedelta(days=45))
        data = self.booking_data(first, service=self.monthly.pk, repeat="monthly", visits="4", condition_level=None)
        self.client.post(reverse("appointment-new", args=[self.customer.pk]), {**data, "override_reason": "Regular visits"})
        visits = list(Appointment.objects.order_by("scheduled_start"))
        self.assertEqual(len(visits), 4)
        for visit in visits:
            in_rule = timezone.localtime(visit.scheduled_start).date() <= rule.ends_on
            self.assertEqual(visit.total_before_tax, Decimal("100.00") if in_rule else Decimal("125.00"))
        self.assertEqual(visits[0].total_before_tax, Decimal("100.00"))
        self.assertEqual(visits[-1].total_before_tax, Decimal("125.00"))

    def test_a_pricebook_reprice_keeps_the_rule(self):
        self.rule(PERCENT, "10", [self.full_detail])
        job = self.book(day=open_day(20))
        self.assertEqual(job.total_before_tax, Decimal("225.00"))
        draft = PricebookVersion.new_draft()
        Price.objects.filter(version=draft, service=self.full_detail, vehicle_class=self.crossover, size_variant=self.two_rows).update(price=Decimal("300.00"))
        [found] = pricebook_affected(draft, timezone.localdate())
        self.assertEqual((found.booked_total, found.new_total), (Decimal("225.00"), Decimal("270.00")))
        publish(draft, timezone.localdate(), {job.pk: ("use_new", None)})
        job.refresh_from_db()
        self.assertEqual(job.total_before_tax, Decimal("270.00"))
        self.assertTrue(job.lines.filter(kind=PricedLine.Kind.CUSTOMER_PRICE).exists())


class CustomerPageTests(RulesTestCase):
    def test_the_pricing_section_lists_each_rule(self):
        tahoe = Vehicle.objects.create(customer=self.customer, year=2019, make="Chevrolet", model="Tahoe", vehicle_class=self.crossover,
                                       size_variant=self.two_rows)
        rule = self.rule(SET, "100", [self.monthly], vehicles=[tahoe])
        self.assertEqual(describe(rule), "Grandfathered price: Monthly Maintenance, 2019 Chevrolet Tahoe, set price $100.00 (regular $125.00 today)")
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, "Grandfathered price: Monthly Maintenance, 2019 Chevrolet Tahoe, set price $100.00 (regular $125.00 today)")
        self.assertContains(page, "Add a pricing rule")
        Vehicle.objects.filter(pk=tahoe.pk).update(active=False)
        self.assertContains(self.client.get(reverse("customer", args=[self.customer.pk])), "Its vehicle is retired, so it doesn't apply.")

    def test_everyone_sees_the_rules_but_only_managers_change_them(self):
        rule = self.rule(SET, "100", [self.monthly])
        self.client.force_login(self.helper_user)
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        if page.status_code == 200:
            self.assertContains(page, "Grandfathered price")
            self.assertNotContains(page, "Add a pricing rule")
        self.assertEqual(self.client.post(reverse("price-rule-end", args=[rule.pk])).status_code, 403)

    def test_adding_a_rule_lists_the_jobs_it_changes_and_updates_the_ticked_ones(self):
        paid = self.book(day=open_day(10), service=self.monthly)
        one = self.book(day=open_day(20), service=self.monthly)
        two = self.book(day=open_day(25), service=self.monthly)
        Appointment.objects.filter(pk=paid.pk).update(paid_at=timezone.now())
        response = self.client.post(reverse("price-rule-new", args=[self.customer.pk]), {
            "name": "Grandfathered price", "kind": SET, "value": "100", "services": [self.monthly.pk], "all_vehicles": "on",
        })
        rule = CustomerPriceRule.objects.get()
        self.assertEqual(rule.created_by, self.owner_user)
        self.assertRedirects(response, reverse("price-rule-jobs", args=[self.customer.pk]) + f"?rule={rule.pk}", fetch_redirect_response=False)
        page = self.client.get(response["Location"])
        self.assertContains(page, "$125.00 now, $100.00 with customer pricing")
        self.assertEqual(page.content.decode().count('name="job"'), 2)
        self.client.post(response["Location"], {"job": [one.pk], "name": rule.name})
        one.refresh_from_db(), two.refresh_from_db()
        self.assertEqual((one.total_before_tax, two.total_before_tax), (Decimal("100.00"), Decimal("125.00")))
        self.assertEqual(one.history.first().history_change_reason, "Customer pricing: Grandfathered price")
        self.assertFalse(Message.objects.exists())

    def test_a_set_price_takes_exactly_one_service(self):
        page = self.client.post(reverse("price-rule-new", args=[self.customer.pk]), {
            "name": "Two", "kind": SET, "value": "100", "services": [self.monthly.pk, self.full_detail.pk], "all_vehicles": "on",
        })
        self.assertContains(page, "A set price is for exactly one service.")
        self.assertFalse(CustomerPriceRule.objects.exists())

    def test_an_overlap_is_warned_and_saved(self):
        self.rule(PERCENT, "10", [self.monthly], name="Friends & Family")
        response = self.client.post(reverse("price-rule-new", args=[self.customer.pk]), {
            "name": "Grandfathered price", "kind": SET, "value": "100", "services": [self.monthly.pk], "all_vehicles": "on",
        }, follow=True)
        self.assertEqual(CustomerPriceRule.objects.count(), 2)
        self.assertContains(response, "Overlaps &#x27;Friends &amp; Family&#x27; on Monthly Maintenance for the 2019 Toyota RAV4")
        self.assertContains(response, "The lower price is used.")

    def test_no_overlap_on_other_dates(self):
        today = timezone.localdate()
        self.rule(PERCENT, "10", [self.monthly], ends_on=today)
        later = self.rule(SET, "100", [self.monthly], starts_on=today + datetime.timedelta(days=1))
        self.assertEqual(overlaps(later), [])

    def test_ending_a_used_rule_keeps_it_and_its_jobs_can_go_back(self):
        rule = self.rule(SET, "100", [self.monthly])
        job = self.book(day=open_day(20), service=self.monthly)
        self.assertTrue(rule.is_used)
        self.client.post(reverse("price-rule-delete", args=[rule.pk]))
        self.assertTrue(CustomerPriceRule.objects.filter(pk=rule.pk).exists())
        response = self.client.post(reverse("price-rule-end", args=[rule.pk]))
        rule.refresh_from_db()
        self.assertEqual(rule.ends_on, timezone.localdate())
        page = self.client.get(response["Location"])
        self.assertContains(page, "$100.00 now, $125.00 with customer pricing")
        self.client.post(response["Location"], {"job": [job.pk], "name": rule.name})
        job.refresh_from_db()
        self.assertEqual(job.total_before_tax, Decimal("125.00"))

    def test_an_unused_rule_can_be_deleted(self):
        rule = self.rule(SET, "100", [self.monthly])
        self.client.post(reverse("price-rule-delete", args=[rule.pk]))
        self.assertFalse(CustomerPriceRule.objects.exists())
