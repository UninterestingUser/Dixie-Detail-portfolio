"""A total typed after tax (decision 0177): every whole-dollar total comes
back exactly at every rate, the cent it may need is on the local tax
wherever the job's tax is shown, and a job changed since ignores it. Every
name and amount is made up."""

import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from calendars.events import total_text
from customers.models import Address
from geo.models import LocationSettings
from messaging.templates import estimate_total

from . import payments, tax
from .models import TaxJurisdiction, TaxRate
from .tax import tax_line_for_appointment
from .test_payment_split import SplitTestCase

D = Decimal
CENT = D("0.01")


def at_rate(state_rate, local_rate):
    """The real tax arithmetic at a rate, with nothing read from the database."""
    match = tax.JurisdictionMatch(TaxJurisdiction(name="A made-up county"), False)
    rate = TaxRate(state_rate=D(state_rate), local_rate=D(local_rate))
    place = SimpleNamespace(tax_sourcing=LocationSettings.TaxSourcing.SERVICE_ADDRESS)
    return mock.patch.multiple(tax, match_address=lambda address: match, rate_on=lambda jurisdiction, day: rate,
                               LocationSettings=SimpleNamespace(get=lambda: place, TaxSourcing=LocationSettings.TaxSourcing))


class EveryTotalTests(SimpleTestCase):
    # Tennessee's 7% with each local rate the state lists, and Georgia's 0%.
    RATES = [("7", "2.75"), ("7", "2.5"), ("7", "2.25"), ("7", "2"), ("7", "1.5"), ("0", "0")]
    job = SimpleNamespace(service_address=object(), scheduled_start=timezone.now(), lines=SimpleNamespace(all=list))

    def test_every_whole_dollar_total_comes_back_exactly(self):
        for rate in self.RATES:
            kept = 0
            with self.subTest(rate=rate), at_rate(*rate):
                for dollars in range(1, 1001):
                    total = D(dollars)
                    price, typed = payments.price_for_total(self.job, total)
                    line = tax.with_typed_cent(tax.tax_line(None, price, datetime.date(2026, 12, 22)), price, typed)
                    self.assertEqual(price + line.sales_tax, total)
                    if typed is None:
                        self.assertLess(payments.total_at(self.job, price - CENT), total)
                    else:
                        kept += 1
                        # The lowest price that reaches the total lands a cent over.
                        self.assertEqual(payments.total_at(self.job, price + CENT), total + CENT)
                if rate[0] == "7":
                    self.assertTrue(60 < kept < 110, kept)
                else:
                    self.assertEqual(kept, 0)

    def test_the_owners_examples(self):
        with at_rate("7", "2.75"):
            self.assertEqual(payments.price_for_total(self.job, D("152")), (D("138.49"), D("152.00")))
            self.assertEqual(payments.price_for_total(self.job, D("400")), (D("364.47"), None))
            self.assertEqual(payments.price_for_total(self.job, D("0")), (D("0.00"), None))


class KeptCentTests(SplitTestCase):
    def setUp(self):
        super().setUp()
        booking.set_final_price(self.job, D("138.49"), "A made-up discount")
        booking.keep_typed_total(self.job, D("152.00"))
        self.job.refresh_from_db()

    def test_the_bill_the_calendar_the_text_and_the_screens_agree(self):
        bill = self.bill()
        self.assertEqual((bill.before_tax, bill.tax, bill.total), (D("138.49"), D("13.51"), D("152.00")))
        line = tax_line_for_appointment(self.job)
        # The cent is on the local tax: 7% is $9.69 and 2.75% is $3.81.
        self.assertEqual((line.state_tax, line.local_tax), (D("9.69"), D("3.82")))
        self.assertEqual(total_text(self.job), "$152.00 with tax")
        self.assertEqual(estimate_total(self.job), D("152.00"))
        for name in ("appointment", "appointment-payments"):
            self.assertContains(self.client.get(reverse(name, args=[self.job.pk])), "$152.00")

    def test_it_is_still_right_after_a_payment(self):
        self.receive("52.00")
        self.assertEqual((self.bill().total, self.owed()), (D("152.00"), D("100.00")))
        self.receive("100.00")
        self.assertEqual(self.bill().total, D("152.00"))
        self.assertTrue(self.bill().is_paid)
        self.assertIsNotNone(self.fresh().paid_at)

    def total_unkept(self):
        """The job's total is what the price and its tax come to."""
        self.job.refresh_from_db()
        self.assertEqual(self.bill().total, payments.total_at(self.job, self.job.total_before_tax))

    def test_a_changed_line_ignores_it(self):
        line = self.job.lines.first()
        line.amount += D("10.00")
        line.save()
        self.total_unkept()

    def test_a_changed_address_ignores_it(self):
        TaxJurisdiction.objects.create(state="GA", name="Georgia", kind=TaxJurisdiction.Kind.STATE)
        self.job.service_address = Address.objects.create(customer=self.customer, line1="1 Invented Ln", city="Cohutta", state="GA", zip_code="30710")
        self.job.save()
        self.total_unkept()
        self.assertEqual(self.bill().total, D("138.49"))

    def test_a_changed_day_with_another_rate_ignores_it(self):
        later = self.day + datetime.timedelta(days=30)
        TaxRate.objects.create(jurisdiction=self.rate.jurisdiction, state_rate=D("7"), local_rate=D("2"), effective_from=later, approved_at=timezone.now())
        self.job.scheduled_start += datetime.timedelta(days=40)
        self.job.save()
        self.total_unkept()

    def test_any_other_price_set_forgets_it(self):
        booking.set_final_price(self.job, D("138.49"), "A made-up discount")
        self.assertIsNone(self.fresh().typed_total)
        self.assertEqual(self.bill().total, D("151.99"))

    def test_taking_the_rest_off_still_leaves_nothing_owed(self):
        self.receive("151.99")
        payments.take_off(self.job, "A made-up reason")
        self.job.refresh_from_db()
        self.assertEqual((self.bill().total, self.owed()), (D("151.99"), D("0.00")))

    def test_edits_live_price_has_the_same_cent(self):
        self.job.lines.filter(kind="adjustment").delete()
        price, typed = payments.price_for_total(self.job, D("152.00"))
        booking.reprice(self.job, booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 3, hand_amount=price, hand_minutes=240), "A made-up reason")
        booking.keep_typed_total(self.job, typed)
        page = self.client.post(reverse("appointment-price", args=[self.job.pk]), self.booking_data(
            self.day, condition_level="3", hand_price=str(price), hand_minutes="240", crew_size="1"))
        self.assertContains(page, '<td class="amount">$152.00</td>')
        self.assertEqual(self.bill().total, D("152.00"))
