"""Recording a payment by the amount received, with the tip worked out
(decision 0170): equal to, over and under the balance, two methods, a
trade, the split shown as it is typed, "Take it off the price" at several
tax rates, re-splitting when the total changes, the payments that never
change, and Stripe matching. Every name, number and amount is made up."""

import datetime
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from appointments import booking
from bookkeeping.models import ExportBatch
from customers.models import Address

from . import gift_cards, payments
from .methods import PaymentMethod
from .models import Payment, SplitChange, TaxJurisdiction, TaxRate
from .test_payments import PaymentsTestCase

D = Decimal


class SplitTestCase(PaymentsTestCase):
    """A job at an address in a county with a 7% state and 2.75% local rate."""

    def setUp(self):
        county = TaxJurisdiction.objects.create(state="TN", name="Bradley County", kind=TaxJurisdiction.Kind.COUNTY,
                                                county="Bradley", code="0600")
        self.rate = TaxRate.objects.create(jurisdiction=county, state_rate=D("7.000"), local_rate=D("2.750"),
                                           effective_from=datetime.date(2020, 1, 1), approved_at=timezone.now())
        Address.objects.filter(pk=self.address.pk).update(county="Bradley")
        self.address.refresh_from_db()
        super().setUp()

    def receive(self, received, method=PaymentMethod.CASH, job=None, **options):
        return payments.record(job or self.job, method, received=D(received), user=self.owner_user, **options)

    def bill(self, job=None):
        return payments.bill(job or self.job)

    def fresh_payment(self, payment):
        payment.refresh_from_db()
        return payment


class ReceivedTests(SplitTestCase):
    def test_the_job_has_sales_tax(self):
        bill = self.bill()
        self.assertGreater(bill.tax, 0)
        self.assertEqual(bill.tax, payments.money(bill.before_tax * D("0.0975")))

    def test_equal_to_the_balance_pays_in_full_with_no_tip(self):
        total = self.owed()
        payment = self.receive(total)
        self.assertEqual((payment.amount, payment.tip), (total, D("0.00")))
        self.assertIsNotNone(self.fresh().paid_at)

    def test_over_the_balance_the_rest_is_the_tip(self):
        total = self.owed()
        payment = self.receive(total + D("19.70"))
        self.assertEqual((payment.amount, payment.tip), (total, D("19.70")))
        self.assertTrue(self.bill().is_paid)

    def test_under_the_balance_all_goes_toward_the_job(self):
        total = self.owed()
        payment = self.receive("200.00")
        self.assertEqual((payment.amount, payment.tip), (D("200.00"), D("0.00")))
        self.assertEqual(self.owed(), total - D("200.00"))
        self.assertIsNone(self.fresh().paid_at)

    def test_two_methods_fill_the_balance_in_order(self):
        total = self.owed()
        cash = self.receive("100.00")
        venmo = self.receive(total - D("100.00") + D("20.00"), method=PaymentMethod.VENMO)
        self.assertEqual((cash.amount, cash.tip), (D("100.00"), D("0.00")))
        self.assertEqual((venmo.amount, venmo.tip), (total - D("100.00"), D("20.00")))
        self.assertTrue(self.bill().is_paid)
        self.assertEqual(self.bill().tips, D("20.00"))

    def test_a_trade_worth_more_than_the_balance(self):
        total = self.owed()
        payment = self.receive(total + D("50.00"), method=PaymentMethod.TRADE, goods="A made-up pressure washer")
        self.assertEqual((payment.amount, payment.tip), (total, D("50.00")))

    def test_the_split_function(self):
        self.assertEqual(payments.split(D("300.00"), D("280.30")), (D("280.30"), D("19.70")))
        self.assertEqual(payments.split(D("200.00"), D("280.30")), (D("200.00"), D("0.00")))
        self.assertEqual(payments.split(D("50.00"), D("-10.00")), (D("0.00"), D("50.00")))


class ScreenTests(SplitTestCase):
    def page(self, **query):
        return self.client.get(reverse("appointment-payments", args=[self.job.pk]), query)

    def test_the_form_has_the_amount_received_prefilled_and_no_tip_field(self):
        page = self.page()
        self.assertContains(page, '<label for="id_amount">Received')
        self.assertContains(page, f'value="{self.owed()}"')
        self.assertNotContains(page, 'name="tip"')
        self.assertContains(page, 'id="payment-split"')
        self.assertContains(page, reverse("payment-split", args=[self.job.pk]))

    def test_the_split_shows_as_it_is_typed(self):
        bill = self.bill()
        url = reverse("payment-split", args=[self.job.pk])
        over = self.client.get(url, {"amount": str(bill.total + D("19.70"))}).content.decode()
        self.assertEqual(over, f"{payments.dollars(bill.total)} toward the job ({payments.dollars(bill.before_tax)} + "
                               f"{payments.dollars(bill.tax)} tax), $19.70 tip")
        under = self.client.get(url, {"amount": "200.00"}).content.decode()
        self.assertEqual(under, f"$200.00 toward the job, {payments.dollars(bill.total - D('200.00'))} still owed")
        self.assertEqual(self.client.get(url, {"amount": "not a number"}).status_code, 200)
        self.assertEqual(self.client.get(url, {"amount": "Infinity"}).status_code, 200)

    def test_recording_over_the_balance_says_the_split(self):
        bill = self.bill()
        response = self.client.post(reverse("payment-record", args=[self.job.pk]),
                                    {"method": "cash", "amount": str(bill.total + D("19.70"))}, follow=True)
        self.assertContains(response, f"Recorded {payments.dollars(bill.total + D('19.70'))} by Cash: "
                                      f"{payments.dollars(bill.total)} toward the job, $19.70 tip. The job is paid in full.")
        self.assertNotContains(response, "off the price")

    def test_a_payment_that_leaves_a_balance_offers_to_take_the_rest_off(self):
        rest = self.owed() - D("200.00")
        response = self.client.post(reverse("payment-record", args=[self.job.pk]), {"method": "cash", "amount": "200.00"})
        self.assertRedirects(response, reverse("appointment-payments", args=[self.job.pk]) + "?take_off=1#take-off",
                             fetch_redirect_response=False)
        page = self.page(take_off="1")
        self.assertContains(page, f"{payments.dollars(rest)} still owed")
        self.assertContains(page, f"Take {payments.dollars(rest)} off the price")
        self.assertContains(page, 'value="Customer paid $200.00; rest taken off"')
        response = self.client.post(reverse("payment-take-off", args=[self.job.pk]),
                                    {"reason": "Customer paid $200.00; rest taken off"}, follow=True)
        self.assertContains(response, f"Took {payments.dollars(rest)} off the price. The job is paid in full.")
        self.assertEqual(self.owed(), D("0.00"))
        adjustment = self.job.lines.get(kind="adjustment")
        self.assertEqual(adjustment.reason, "Customer paid $200.00; rest taken off")

    def test_a_helper_who_can_adjust_the_price_can_take_it_off(self):
        self.receive("150.00")
        self.client.force_login(self.helper_user)
        self.client.post(reverse("payment-take-off", args=[self.job.pk]), {"reason": "Customer paid $150.00; rest taken off"})
        self.assertEqual(self.owed(), D("0.00"))

    def test_the_reason_is_required(self):
        self.receive("150.00")
        self.client.post(reverse("payment-take-off", args=[self.job.pk]), {"reason": " "})
        self.assertGreater(self.owed(), 0)
        self.assertFalse(self.job.lines.filter(kind="adjustment").exists())


class TakeOffTests(SplitTestCase):
    RATES = [(D("7.000"), D("2.750")), (D("7.000"), D("2.250")), (D("7.000"), D("1.500")), (D("7.000"), D("0.000")),
             (D("0.000"), D("0.000"))]
    PAID = [D("200.00"), D("123.45"), D("99.99"), D("0.01"), D("187.13")]

    def test_take_it_off_leaves_0_at_several_tax_rates(self):
        for state, local_rate in self.RATES:
            TaxRate.objects.filter(pk=self.rate.pk).update(state_rate=state, local_rate=local_rate)
            for paid in self.PAID:
                with self.subTest(rate=state + local_rate, paid=paid):
                    job = self.book(8)
                    self.receive(paid, job=job)
                    payments.take_off(job, f"Customer paid {payments.dollars(paid)}; rest taken off")
                    job.refresh_from_db()
                    bill = payments.bill(job)
                    self.assertEqual(bill.balance, D("0.00"))
                    self.assertIsNotNone(job.paid_at)
                    # Exact, or a cent under with the cent as the tip.
                    self.assertIn(paid - bill.total, (D("0.00"), D("0.01")))
                    self.assertEqual(bill.paid + bill.tips, paid)

    def test_nothing_to_take_off_when_paid_or_nothing_paid(self):
        self.assertIsNone(payments.take_off_offer(self.job))
        with self.assertRaises(payments.PaymentError):
            payments.take_off(self.job, "A made-up reason")


class ResplitTests(SplitTestCase):
    def test_the_price_going_up_takes_from_the_tip_and_down_gives_it_back(self):
        total = self.owed()
        payment = self.receive(total + D("30.00"))
        before_tax = self.job.total_before_tax
        booking.set_final_price(self.job, before_tax + D("10.00"), "A made-up extra stain")
        up = self.bill().total - total
        payment = self.fresh_payment(payment)
        self.assertEqual((payment.amount, payment.tip), (total + up, D("30.00") - up))
        [change] = SplitChange.objects.filter(payment=payment)
        self.assertEqual((change.old_amount, change.old_tip, change.new_amount, change.new_tip),
                         (total, D("30.00"), total + up, D("30.00") - up))
        self.assertEqual(change.cause, "On-site adjustment: A made-up extra stain")
        self.assertIsNotNone(self.fresh().paid_at)
        booking.set_final_price(self.job, before_tax - D("20.00"), "A made-up discount")
        down = total - self.bill().total
        payment = self.fresh_payment(payment)
        self.assertEqual((payment.amount, payment.tip), (total - down, D("30.00") + down))
        self.assertEqual(SplitChange.objects.filter(payment=payment).count(), 2)
        page = self.client.get(reverse("appointment-payments", args=[self.job.pk]))
        self.assertContains(page, "Split changed")
        self.assertContains(page, "On-site adjustment: A made-up discount")

    def test_the_price_going_past_the_tip_leaves_a_balance(self):
        total = self.owed()
        payment = self.receive(total + D("5.00"))
        booking.set_final_price(self.job, self.job.total_before_tax + D("50.00"), "A made-up extra")
        payment = self.fresh_payment(payment)
        self.assertEqual(payment.tip, D("0.00"))
        self.assertEqual(payment.amount, total + D("5.00"))
        self.assertGreater(self.owed(), 0)
        self.assertIsNone(self.fresh().paid_at)

    def test_payments_fill_the_balance_in_order(self):
        total = self.owed()
        first = self.receive("100.00")
        second = self.receive(total - D("100.00") + D("40.00"), method=PaymentMethod.VENMO)
        booking.set_final_price(self.job, self.job.total_before_tax - D("150.00"), "A made-up discount")
        new_total = self.bill().total
        first, second = self.fresh_payment(first), self.fresh_payment(second)
        self.assertEqual((first.amount, first.tip), (D("100.00"), D("0.00")))
        self.assertEqual(second.amount, new_total - D("100.00"))
        self.assertEqual(second.amount + second.tip, total - D("100.00") + D("40.00"))

    def test_a_re_quote_re_splits(self):
        total = self.owed()
        payment = self.receive(total + D("100.00"))
        inputs = booking.inputs_from_appointment(self.job)
        inputs.add_ons = [self.carpet]
        inputs.add_on_override = True
        booking.reprice(self.job, inputs, "A made-up added carpet")
        more = self.bill().total - total
        self.assertGreater(more, 0)
        payment = self.fresh_payment(payment)
        self.assertEqual((payment.amount, payment.tip), (total + min(more, D("100.00")), max(D("100.00") - more, D("0.00"))))
        self.assertEqual(SplitChange.objects.get(payment=payment).cause, "Re-priced: A made-up added carpet")

    def test_nothing_changes_records_nothing(self):
        self.receive("100.00")
        booking.set_final_price(self.job, self.job.total_before_tax + D("10.00"), "A made-up extra")
        self.assertFalse(SplitChange.objects.exists())

    def test_imported_exported_and_gift_card_payments_never_change(self):
        card = gift_cards.sell(amount=D("50.00"), buyer=gift_cards.buyer_for(customer=self.customer)[0],
                               method=PaymentMethod.CASH, user=self.owner_user)
        gift = gift_cards.redeem(self.job, card, user=self.owner_user)
        imported = self.receive("60.00")
        Payment.objects.filter(pk=imported.pk).update(import_key="bookkeeping:9001")
        exported = self.receive("70.00")
        batch = ExportBatch.objects.create(date_from=datetime.date(2026, 1, 1), date_to=datetime.date(2026, 1, 31),
                                           file_name="made-up.csv")
        Payment.objects.filter(pk=exported.pk).update(export_batch=batch)
        rest = self.receive(self.owed() + D("10.00"), method=PaymentMethod.VENMO)
        fixed = {p.pk: (p.amount, p.tip) for p in Payment.objects.exclude(pk=rest.pk)}
        # The price falls below what the three paid.
        booking.set_final_price(self.job, D("100.00"), "A made-up big discount")
        for payment in Payment.objects.exclude(pk=rest.pk):
            self.assertEqual((payment.amount, payment.tip), fixed[payment.pk])
        rest = self.fresh_payment(rest)
        self.assertEqual(rest.amount, D("0.00"))
        bill = self.bill()
        self.assertEqual(bill.overpaid, D("180.00") - bill.total)
        self.assertEqual(bill.balance, D("0.00"))
        page = self.client.get(reverse("appointment-payments", args=[self.job.pk]))
        self.assertContains(page, f"Overpaid {payments.dollars(bill.overpaid)}")
        self.assertFalse(SplitChange.objects.exclude(payment=rest).exists())

    def test_a_job_paid_only_by_imported_payments_gets_no_receipt(self):
        imported = self.receive("100.00")
        Payment.objects.filter(pk=imported.pk).update(import_key="bookkeeping:9002")
        booking.set_final_price(self.job, D("50.00"), "A made-up correction")
        self.assertIsNone(self.fresh().paid_at)
        self.assertFalse(self.job.messages.filter(kind="receipt").exists())

    def test_the_receipt_and_tips_still_read_right(self):
        total = self.owed()
        self.receive(total + D("12.00"))
        receipt = self.job.messages.get(kind="receipt")
        self.assertTrue(receipt.body.endswith("including a $12.00 tip."), receipt.body)


class StripeTests(SplitTestCase):
    def test_a_matched_tap_to_pay_payment_splits_the_same_way(self):
        total = self.owed()
        charge = self.tap_to_pay(total + D("15.00"))
        payment = payments.record_charge_on(self.job, charge, user=self.owner_user)
        self.assertEqual((payment.amount, payment.tip), payments.split(total + D("15.00"), total))
        self.assertEqual(payment.notes, "")

    def test_under_the_balance_all_of_it_goes_toward_the_job(self):
        charge = self.tap_to_pay(D("40.00"))
        payment = payments.record_charge_on(self.job, charge, user=self.owner_user)
        self.assertEqual((payment.amount, payment.tip), (D("40.00"), D("0.00")))
