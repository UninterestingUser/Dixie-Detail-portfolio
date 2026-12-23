"""Payments (decisions 0144 and 0145), with Stripe faked: the bill and the
balance, split and partial payments, tips, owner-only methods, the pay
link and its Checkout session, Stripe's webhook (signatures, a repeated
event), matching Tap to Pay payments (exact, with a tip, two jobs at the
same amount, none), refunds, rounding, the receipt, unpaid jobs, "needs
you" and the rules before the launch. Every name, number and amount is
made up."""

import datetime
import json
import re
import time
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment
from control import action_items
from control.fixtures import JobsTestCase, local, open_day
from messaging.models import Message
from notifications.models import Pending, Subscription
from publicapi.testing import PublicClient

from . import payments, stripe
from .methods import PaymentMethod
from .models import CardWait, PayLink, Payment, PaymentSettings, Refund, StripeCharge, StripeEvent
from .testing import FakeStripe, charge, event, post_event

LIVE = override_settings(PAYMENTS_LIVE=True)


def cents(amount):
    return stripe.cents(amount)


class PaymentsTestCase(JobsTestCase):
    def setUp(self):
        super().setUp()
        self.stripe = FakeStripe()
        patch = self.stripe.patch()
        patch.start()
        self.addCleanup(patch.stop)
        self.day = open_day(3)
        self.job = self.book(8)
        self.public = PublicClient(origin=None, visitor="203.0.113.60")

    def book(self, hour, customer=None, **changes):
        job = booking.book(customer or self.customer, self.vehicle, local(self.day, hour),
                           booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1), address=self.address)
        if changes:
            Appointment.objects.filter(pk=job.pk).update(**changes)
            job.refresh_from_db()
        return job

    def owed(self, job=None):
        return payments.balance(job or self.job)

    def fresh(self, job=None):
        job = job or self.job
        job.refresh_from_db()
        return job

    def tap_to_pay(self, amount, **fields):
        """A card-present charge arriving by webhook; the StripeCharge."""
        made = charge(cents(amount), **fields)
        response = post_event(self.public, event("charge.succeeded", made))
        self.assertEqual(response.status_code, 200, response.content)
        return StripeCharge.objects.get(charge_id=made["id"])


class BillTests(PaymentsTestCase):
    def test_the_balance_is_the_total_with_tax_less_payments(self):
        bill = payments.bill(self.job)
        self.assertEqual(bill.total, bill.before_tax + bill.tax)
        self.assertEqual(bill.balance, bill.total)
        payments.record(self.job, PaymentMethod.CASH, Decimal("100.00"), user=self.owner_user)
        self.assertEqual(self.owed(), bill.total - Decimal("100.00"))

    def test_a_partial_payment_leaves_the_rest_owed_and_the_job_unpaid(self):
        payments.record(self.job, PaymentMethod.CASH, Decimal("50.00"), user=self.owner_user)
        self.assertIsNone(self.fresh().paid_at)
        self.assertFalse(Message.objects.filter(kind=Message.Kind.RECEIPT).exists())

    def test_a_split_payment_pays_in_full_and_texts_one_receipt(self):
        total = self.owed()
        payments.record(self.job, PaymentMethod.CASH, Decimal("100.00"), user=self.owner_user)
        payments.record(self.job, PaymentMethod.VENMO, total - Decimal("100.00"), tip=Decimal("20.00"), user=self.owner_user)
        job = self.fresh()
        self.assertIsNotNone(job.paid_at)
        [text] = Message.objects.filter(kind=Message.Kind.RECEIPT)
        received = payments.dollars(total + Decimal("20.00"))
        self.assertTrue(text.body.startswith(f"Dixie Detail: Thank you! We received {received} by cash and Venmo on "), text.body)
        self.assertTrue(text.body.endswith("for your Full Detail, including a $20.00 tip."), text.body)
        self.assertEqual(text.trigger, Message.Trigger.STAFF)

    def test_no_tip_no_tip_words(self):
        payments.record(self.job, PaymentMethod.CASH, self.owed(), user=self.owner_user)
        [text] = Message.objects.filter(kind=Message.Kind.RECEIPT)
        self.assertRegex(text.body, r"by cash on \w+, \w{3} \d{1,2} for your Full Detail\.$")
        self.assertNotIn("tip", text.body)

    def test_more_than_the_balance_is_refused_the_tip_is_apart(self):
        with self.assertRaisesMessage(payments.PaymentError, "Enter the rest as the tip"):
            payments.record(self.job, PaymentMethod.CASH, self.owed() + Decimal("0.01"), user=self.owner_user)

    def test_tips_are_never_taxed_or_counted_toward_the_balance(self):
        before = payments.bill(self.job)
        payments.record(self.job, PaymentMethod.CASH, Decimal("10.00"), tip=Decimal("25.00"), user=self.owner_user)
        after = payments.bill(self.job)
        self.assertEqual((after.tax, after.balance, after.tips), (before.tax, before.balance - Decimal("10.00"), Decimal("25.00")))

    def test_check_and_trade_are_the_owners_only(self):
        with self.assertRaisesMessage(payments.PaymentError, "Only the owner"):
            payments.record(self.job, PaymentMethod.CHECK, Decimal("10.00"), user=self.helper_user)
        with self.assertRaisesMessage(payments.PaymentError, "say what was received"):
            payments.record(self.job, PaymentMethod.TRADE, Decimal("10.00"), user=self.owner_user)
        payments.record(self.job, PaymentMethod.TRADE, Decimal("10.00"), user=self.owner_user, goods="A made-up pressure washer")
        self.client.force_login(self.helper_user)
        page = self.client.get(reverse("appointment-payments", args=[self.job.pk]))
        self.assertNotContains(page, 'value="check"')
        self.assertContains(page, 'value="cash"')
        response = self.client.post(reverse("payment-record", args=[self.job.pk]), {"method": "check", "amount": "5.00"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Payment.objects.filter(method=PaymentMethod.CHECK).exists())

    def test_the_payment_screen_records_by_hand(self):
        response = self.client.post(reverse("payment-record", args=[self.job.pk]),
                                    {"method": "bitcoin", "amount": "40.00", "reference": "A made-up note"})
        # Part of the balance: the screen offers to take the rest off (decision 0170).
        self.assertRedirects(response, reverse("appointment-payments", args=[self.job.pk]) + "?take_off=1#take-off",
                             fetch_redirect_response=False)
        payment = Payment.objects.get()
        self.assertEqual((payment.method, payment.amount, payment.tip, payment.recorded_by), ("bitcoin", Decimal("40.00"), 0, self.owner_user))

    def test_a_payment_recorded_by_mistake_comes_off_and_the_job_owes_again(self):
        payment = payments.record(self.job, PaymentMethod.CASH, self.owed(), user=self.owner_user)
        self.assertIsNotNone(self.fresh().paid_at)
        self.client.post(reverse("payment-remove", args=[payment.pk]))
        self.assertIsNone(self.fresh().paid_at)
        self.assertFalse(Payment.objects.exists())


class RoundingTests(SimpleTestCase):
    def test_cents_round_half_up(self):
        self.assertEqual(stripe.cents(Decimal("215.005")), 21501)
        self.assertEqual(stripe.cents(Decimal("215.004")), 21500)
        self.assertEqual(stripe.cents("0.10"), 10)
        self.assertEqual(stripe.dollars(21500), Decimal("215.00"))
        self.assertEqual(payments.money("1.005"), Decimal("1.01"))

    def test_the_tax_in_a_refund_is_the_jobs_share_rounded_to_the_cent(self):
        bill = payments.Bill(Decimal("250.00"), Decimal("24.38"), Decimal("274.38"), Decimal("274.38"), 0, 0, 0)
        payment = mock.Mock(amount=Decimal("274.38"), appointment=None)
        payment.refunds.aggregate.return_value = {"total": None}
        with mock.patch.object(payments, "bill", return_value=bill):
            self.assertEqual(payments.tax_in(payment, Decimal("100.00")), Decimal("8.89"))
            self.assertEqual(payments.tax_in(payment, Decimal("274.38")), Decimal("24.38"))


class RefundTests(PaymentsTestCase):
    def test_a_manager_records_a_refund_with_a_reason_and_its_tax(self):
        payment = payments.record(self.job, PaymentMethod.CASH, self.owed(), tip=Decimal("10.00"), user=self.owner_user)
        with self.assertRaisesMessage(payments.PaymentError, "reason"):
            payments.refund_by_hand(payment, Decimal("20.00"), "  ", self.owner_user)
        with self.assertRaisesMessage(payments.PaymentError, "Only a manager"):
            payments.refund_by_hand(payment, Decimal("20.00"), "A made-up complaint", self.helper_user)
        refund = payments.refund_by_hand(payment, Decimal("20.00"), "A made-up complaint", self.owner_user)
        self.assertEqual(refund.tax_refunded, payments.money(Decimal("20.00") * payments.bill(self.job).tax / payments.bill(self.job).total))
        with self.assertRaisesMessage(payments.PaymentError, "more than"):
            payments.refund_by_hand(payment, payment.received, "Again", self.owner_user)
        # A refund doesn't reopen the balance.
        self.assertIsNotNone(self.fresh().paid_at)

    def test_a_card_payment_is_refunded_in_stripe_not_here(self):
        stored = self.tap_to_pay(self.owed())
        payment = payments.record_charge_on(self.job, stored, user=self.owner_user)
        with self.assertRaisesMessage(payments.PaymentError, "in Stripe"):
            payments.refund_by_hand(payment, Decimal("5.00"), "No", self.owner_user)

    def test_a_refund_made_in_stripe_arrives_by_webhook_once(self):
        stored = self.tap_to_pay(self.owed())
        payment = payments.record_charge_on(self.job, stored, user=self.owner_user)
        refund = {"id": "re_fake1", "object": "refund", "amount": 2500, "charge": stored.charge_id, "status": "succeeded",
                  "reason": "requested_by_customer", "created": int(time.time())}
        post_event(self.public, event("refund.created", refund))
        post_event(self.public, event("refund.updated", refund))
        [recorded] = Refund.objects.all()
        self.assertEqual((recorded.payment, recorded.amount, recorded.stripe_refund_id), (payment, Decimal("25.00"), "re_fake1"))
        self.assertEqual(recorded.reason, "Refunded in Stripe: Requested by the customer")

    def test_a_refund_before_the_payment_is_matched_is_applied_when_it_is(self):
        stored = self.tap_to_pay(self.owed())
        post_event(self.public, event("refund.created", {"id": "re_fake2", "amount": 1000, "charge": stored.charge_id,
                                                         "status": "succeeded", "created": int(time.time())}))
        self.assertFalse(Refund.objects.exists())
        payments.record_charge_on(self.job, stored, user=self.owner_user)
        self.assertEqual(Refund.objects.get().amount, Decimal("10.00"))

    def test_a_pending_refund_waits_until_it_succeeds(self):
        stored = self.tap_to_pay(self.owed())
        payments.record_charge_on(self.job, stored, user=self.owner_user)
        post_event(self.public, event("refund.created", {"id": "re_fake3", "amount": 1000, "charge": stored.charge_id,
                                                         "status": "pending", "created": int(time.time())}))
        self.assertFalse(Refund.objects.exists())


class WebhookTests(PaymentsTestCase):
    def test_an_unsigned_or_wrongly_signed_event_is_refused(self):
        data = event("charge.succeeded", charge(1000))
        self.assertEqual(post_event(self.public, data, header="").status_code, 401)
        self.assertEqual(post_event(self.public, data, secret="whsec_" + "not-the-secret").status_code, 401)
        self.assertEqual(post_event(self.public, data, header="t=1,v1=abc").status_code, 401)
        self.assertFalse(StripeEvent.objects.exists())

    def test_an_old_signature_is_refused(self):
        data = event("charge.succeeded", charge(1000))
        self.assertEqual(post_event(self.public, data, timestamp=time.time() - stripe.TOLERANCE - 5).status_code, 401)

    def test_a_tampered_body_is_refused(self):
        body = json.dumps(event("charge.succeeded", charge(1000))).encode()
        header = stripe.signed_header(body)
        response = self.public.generic("POST", "/api/public/v1/webhooks/stripe", body.replace(b"1000", b"9000"),
                                       content_type="application/json", HTTP_STRIPE_SIGNATURE=header)
        self.assertEqual(response.status_code, 401)

    def test_a_repeated_event_is_handled_once(self):
        data = event("charge.succeeded", charge(21500))
        for _ in range(3):
            self.assertEqual(post_event(self.public, data).status_code, 200)
        self.assertEqual((StripeEvent.objects.count(), StripeCharge.objects.count()), (1, 1))

    def test_only_post(self):
        self.assertEqual(self.public.get("/api/public/v1/webhooks/stripe").status_code, 405)

    def test_an_event_that_fails_part_way_is_undone_and_sent_again(self):
        session = {"id": "cs_fake9", "payment_status": "paid", "payment_intent": "pi_missing", "metadata": {}}
        data = event("checkout.session.completed", session)
        self.assertEqual(post_event(self.public, data).status_code, 503)
        self.assertFalse(StripeEvent.objects.exists())

    def test_a_card_present_charge_is_listed_unmatched_with_its_fee(self):
        stored = self.tap_to_pay(Decimal("215.00"))
        self.assertEqual((stored.kind, stored.method, stored.payment), (StripeCharge.Kind.CARD_PRESENT, PaymentMethod.CARD, None))
        self.assertEqual((stored.fee, stored.net), (Decimal("6.54"), Decimal("208.46")))
        self.assertEqual(stored.card_label, "Visa ending 4242")

    def test_a_fee_stripe_hadnt_settled_is_filled_in_later(self):
        made = charge(10000, settled=False)
        post_event(self.public, event("charge.succeeded", made))
        stored = StripeCharge.objects.get()
        self.assertIsNone(stored.fee)
        self.stripe.transactions["txn_late"] = {"id": "txn_late", "fee": 320, "net": 9680}
        post_event(self.public, event("charge.updated", {**made, "balance_transaction": "txn_late"}))
        stored.refresh_from_db()
        self.assertEqual((stored.fee, stored.net), (Decimal("3.20"), Decimal("96.80")))

    def test_a_charge_from_a_checkout_waits_for_its_session(self):
        post_event(self.public, event("charge.succeeded", charge(1000, kind="card")))
        self.assertFalse(StripeCharge.objects.exists())


class PayLinkTests(PaymentsTestCase):
    def link(self):
        return payments.pay_link(self.job)

    def test_the_code_is_8_unmistakable_characters_one_per_job(self):
        link = self.link()
        self.assertRegex(link.code, r"^[23456789ABCDEFGHJKMNPQRSTVWXYZ]{8}$")
        self.assertEqual(payments.pay_link(self.job), link)
        self.assertEqual(payments.pay_url(link), f"https://api.example.com/pay/{link.code}")

    def test_opening_it_makes_a_checkout_session_for_the_balance_and_redirects(self):
        payments.record(self.job, PaymentMethod.CASH, Decimal("50.00"), user=self.owner_user)
        link = self.link()
        response = self.public.get(f"/pay/{link.code}")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("https://checkout.stripe.com/"))
        [params] = self.stripe.sessions()
        self.assertEqual(params["line_items"][0]["price_data"]["unit_amount"], cents(self.owed()))
        self.assertEqual(params["metadata"], {"pay_code": link.code, "job_reference": f"J-{self.job.pk}"})
        self.assertEqual(params["client_reference_id"], f"J-{self.job.pk}")
        self.assertEqual(params["success_url"], f"https://api.example.com/pay/{link.code}?done=1")

    def test_a_session_is_reused_for_the_same_amount_and_made_fresh_for_a_new_one(self):
        link = self.link()
        first = self.public.get(f"/pay/{link.code}")["Location"]
        self.assertEqual(self.public.get(f"/pay/{link.code}")["Location"], first)
        payments.record(self.job, PaymentMethod.CASH, Decimal("10.00"), user=self.owner_user)
        self.assertNotEqual(self.public.get(f"/pay/{link.code}")["Location"], first)
        self.assertEqual(len(self.stripe.sessions()), 2)

    def test_a_customer_with_an_email_gets_stripes_receipt(self):
        self.customer.email = "pat@example.com"
        self.customer.save()
        self.public.get(f"/pay/{self.link().code}")
        self.assertEqual(self.stripe.sessions()[0]["customer_email"], "pat@example.com")

    def test_a_paid_job_says_already_paid(self):
        link = self.link()
        payments.record(self.job, PaymentMethod.CASH, self.owed(), user=self.owner_user)
        response = self.public.get(f"/pay/{link.code}")
        self.assertContains(response, "Already paid, thank you")
        self.assertEqual(self.stripe.sessions(), [])

    def test_an_unknown_code_is_a_plain_not_found(self):
        response = self.public.get("/pay/ZZZZZZZZ")
        self.assertContains(response, "Not found", status_code=404)
        self.assertNotContains(response, "Pat", status_code=404)

    def test_stripe_down_says_try_again(self):
        self.stripe.down = True
        self.assertContains(self.public.get(f"/pay/{self.link().code}"), "Try again in a minute", status_code=503)

    def test_it_is_rate_limited(self):
        code = self.link().code
        limit = 20
        for _ in range(limit):
            self.public.get(f"/pay/{code}")
        self.assertContains(self.public.get(f"/pay/{code}"), "Too many tries", status_code=429)

    def test_the_text_gives_the_balance_and_the_short_link(self):
        message = payments.text_pay_link(self.job, self.owner_user)
        link = self.link()
        self.assertEqual(message.body, f"Dixie Detail: Your total today is {payments.dollars(self.owed())}. "
                                       f"Pay securely here: https://api.example.com/pay/{link.code}")
        self.assertEqual((message.kind, message.trigger), (Message.Kind.PAYMENT_LINK, Message.Trigger.STAFF))
        self.assertLessEqual(message.parts, 1)

    @override_settings(TEXTS_QUIET_START="00:00", TEXTS_QUIET_END="23:59")
    def test_the_text_goes_in_quiet_hours(self):
        message = payments.text_pay_link(self.job, self.owner_user)
        self.assertIsNone(message.send_after)

    def test_the_qr_code_shows_the_same_short_link(self):
        page = self.client.get(reverse("payment-qr", args=[self.job.pk]))
        self.assertContains(page, "<svg")
        self.assertContains(page, payments.pay_url(self.link()))
        # Its size is the screen's, so a phone shrinks it whole.
        svg = re.search(r'<div class="qr-code">(<svg[^>]*>)', page.content.decode())[1]
        self.assertRegex(svg, r'viewBox="0 0 (\d+) \1"')
        self.assertNotRegex(svg, r"\s(width|height)=")

    def test_a_paid_link_payment_records_itself_with_the_method_stripe_reports(self):
        link = self.link()
        owed = self.owed()
        made = self.stripe.paid_intent(cents(owed), kind="cashapp")
        session = {"id": "cs_fake1", "payment_status": "paid", "payment_intent": made["payment_intent"], "metadata": {"pay_code": link.code}}
        self.assertEqual(post_event(self.public, event("checkout.session.completed", session)).status_code, 200)
        payment = Payment.objects.get()
        self.assertEqual((payment.appointment, payment.method, payment.amount, payment.tip), (self.job, PaymentMethod.CASH_APP_PAY, owed, 0))
        self.assertEqual(payment.stripe_charge_id, made["id"])
        self.assertIsNotNone(payment.processor_fee)
        self.assertEqual(payment.net_amount, owed - payment.processor_fee)
        self.assertIsNotNone(self.fresh().paid_at)
        receipt = Message.objects.get(kind=Message.Kind.RECEIPT)
        self.assertIn("by Cash App on", receipt.body)
        self.assertEqual(receipt.trigger, Message.Trigger.CUSTOMER)

    def test_apple_pay_is_a_card_payment_with_its_wallet_noted(self):
        link = self.link()
        made = self.stripe.paid_intent(cents(self.owed()), wallet="apple_pay")
        post_event(self.public, event("checkout.session.completed", {"id": "cs_fake2", "payment_status": "paid",
                                                                      "payment_intent": made["payment_intent"], "metadata": {"pay_code": link.code}}))
        self.assertEqual((Payment.objects.get().method, StripeCharge.objects.get().wallet), (PaymentMethod.CARD, "Apple Pay"))


class StripeQuietTests(PaymentsTestCase):
    """Stripe gone quiet (decision 0156): a customer came back from paying
    and no Stripe event arrived within 30 minutes."""

    def paid_and_back(self):
        link = payments.pay_link(self.job)
        self.public.get(f"/pay/{link.code}")
        self.assertContains(self.public.get(f"/pay/{link.code}?done=1"), "Thank you")
        link.refresh_from_db()
        return link

    @LIVE
    def test_no_event_30_minutes_after_a_customer_paid_is_a_system_alert_until_one_arrives(self):
        link = self.paid_and_back()
        self.assertIsNotNone(link.returned_at)
        self.assertIsNone(payments.stripe_problem(link.returned_at + datetime.timedelta(minutes=29)))
        problem = payments.stripe_problem(link.returned_at + datetime.timedelta(minutes=31))
        self.assertEqual(problem.title, "Stripe silent")
        PayLink.objects.filter(pk=link.pk).update(returned_at=timezone.now() - datetime.timedelta(minutes=31))
        [item] = [item for item in action_items.items() if item.kind == "stripe_quiet"]
        self.assertEqual((item.group, item.url), ("system", reverse("payment-settings")))
        self.tap_to_pay(Decimal("10.00"))
        self.assertFalse([item for item in action_items.items() if item.kind == "stripe_quiet"])

    def test_before_the_launch_it_isnt_watched(self):
        link = self.paid_and_back()
        PayLink.objects.filter(pk=link.pk).update(returned_at=timezone.now() - datetime.timedelta(hours=2))
        self.assertIsNone(payments.stripe_problem())

    @LIVE
    def test_a_job_already_paid_when_the_customer_comes_back_isnt_waiting_for_anything(self):
        link = payments.pay_link(self.job)
        self.public.get(f"/pay/{link.code}")
        payments.record(self.job, PaymentMethod.CASH, self.owed(), user=self.owner_user)
        self.public.get(f"/pay/{link.code}?done=1")
        link.refresh_from_db()
        self.assertIsNone(link.returned_at)


class PublicDoorTests(SimpleTestCase):
    """The pay link on the public door (the two-doors rule, decision 0038):
    exactly /pay/ and an 8-character code, the same in Caddy and the app."""

    def test_only_the_exact_path_is_public(self):
        from core.middleware import is_public_path

        self.assertTrue(is_public_path("/pay/7KQ4M9XP"))
        for path in ("/pay/", "/pay/7KQ4M9X", "/pay/7KQ4M9XPZ", "/pay/7kq4m9xp", "/pay/7KQ4M9XP/", "/pay/7KQ4M9X0",
                     "/payments/", "/pay/7KQ4M9XP/../../admin/", "/x/pay/7KQ4M9XP"):
            with self.subTest(path=path):
                self.assertFalse(is_public_path(path))

    def test_the_public_service_serves_it_and_nothing_near_it(self):
        with override_settings(DIXIE_SERVICE="public"):
            self.assertEqual(self.client.get("/pay/7KQ4M9X", headers={"X-Dixie-Entrance": "tailnet"}).status_code, 404)
            self.assertEqual(self.client.get("/appointments/1/payments/", headers={"X-Dixie-Entrance": "tailnet"}).status_code, 404)

    def test_caddy_and_the_app_let_through_the_same_pay_link(self):
        import pathlib

        from core.middleware import PAY_LINK

        caddyfile = pathlib.Path("/srv/Caddyfile").read_text()
        public_block = caddyfile[caddyfile.index(":8080 {"):]
        found = re.search(r"@pay path_regexp (\S+)", public_block)
        self.assertIsNotNone(found, "the public door has no pay link matcher")
        self.assertEqual(found.group(1), PAY_LINK.pattern)
        self.assertIn("handle @pay {", public_block)
        self.assertEqual(payments.CODE_ALPHABET, re.search(r"\[(\w+)\]", PAY_LINK.pattern).group(1))


class MatchingTests(PaymentsTestCase):
    def test_exact_payment_is_offered_and_matched_only_when_confirmed(self):
        owed = self.owed()
        payments.start_wait(self.job, self.owner_user)
        stored = self.tap_to_pay(owed)
        wait = payments.active_wait(self.job)
        self.assertEqual(payments.offer(wait), stored)
        self.assertFalse(Payment.objects.exists(), "nothing is matched without a tap")
        page = self.client.get(reverse("appointment-payments", args=[self.job.pk]))
        self.assertContains(page, f"{payments.dollars(owed)} at ")
        self.assertContains(page, "match to this job?")
        self.client.post(reverse("charge-match", args=[stored.pk, self.job.pk]))
        payment = Payment.objects.get()
        self.assertEqual((payment.amount, payment.tip, payment.method), (owed, 0, PaymentMethod.CARD))
        self.assertIsNotNone(self.fresh().paid_at)
        self.assertIsNone(payments.active_wait(self.job))

    def test_over_the_balance_is_offered_as_a_tip(self):
        owed = self.owed()
        wait = payments.start_wait(self.job, self.owner_user)
        stored = self.tap_to_pay(owed + Decimal("15.00"))
        self.assertTrue(payments.offer_text(payments.offer(wait), self.job).endswith("match to this job? $15.00 over the balance as a tip"))
        payment = payments.record_charge_on(self.job, stored, user=self.owner_user)
        self.assertEqual((payment.amount, payment.tip), (owed, Decimal("15.00")))
        self.assertEqual(payment.processor_fee, stored.fee)

    def test_less_than_the_balance_isnt_offered(self):
        wait = payments.start_wait(self.job, self.owner_user)
        self.tap_to_pay(self.owed() - Decimal("0.01"))
        self.assertIsNone(payments.offer(wait))

    def test_a_payment_before_the_wait_or_after_2_hours_isnt_offered(self):
        wait = payments.start_wait(self.job, self.owner_user)
        self.tap_to_pay(self.owed(), created=time.time() - 3600)
        self.tap_to_pay(self.owed(), created=time.time() + 3 * 3600)
        self.assertIsNone(payments.offer(wait))

    def test_two_jobs_at_the_same_amount_are_each_offered_and_one_takes_it(self):
        other = self.book(13)
        self.assertEqual(self.owed(other), self.owed())
        first, second = payments.start_wait(self.job, self.owner_user), payments.start_wait(other, self.owner_user)
        stored = self.tap_to_pay(self.owed())
        self.assertEqual((payments.offer(first), payments.offer(second)), (stored, stored))
        payments.record_charge_on(other, stored, user=self.owner_user)
        self.assertEqual((payments.offer(first), payments.offer(second)), (None, None))
        with self.assertRaisesMessage(payments.PaymentError, "already on a job"):
            payments.record_charge_on(self.job, stored, user=self.owner_user)

    def test_not_this_one_waits_for_the_next(self):
        wait = payments.start_wait(self.job, self.owner_user)
        first = self.tap_to_pay(self.owed())
        self.client.post(reverse("wait-pass", args=[wait.pk, first.pk]))
        self.assertIsNone(payments.offer(wait))
        second = self.tap_to_pay(self.owed())
        self.assertEqual(payments.offer(wait), second)

    def test_no_wait_no_offer_and_the_list_suggests_jobs_that_day(self):
        stored = self.tap_to_pay(self.owed(), created=local(self.day, 10).timestamp())
        far = self.book(14)
        payments.record(far, PaymentMethod.CASH, self.owed(far) - Decimal("1.00"), user=self.owner_user)
        suggested = [job for job, _ in payments.suggestions(stored)]
        self.assertEqual(suggested[0], self.job)
        self.assertIn(far, suggested)
        page = self.client.get(reverse("unmatched-payments"))
        self.assertContains(page, f"Match to {self.customer}")

    def test_none_fits_none_is_suggested(self):
        stored = self.tap_to_pay(Decimal("5.00"), created=local(self.day, 10).timestamp())
        self.assertEqual(payments.suggestions(stored), [])

    def test_a_payment_set_aside_is_off_the_list(self):
        stored = self.tap_to_pay(self.owed())
        self.client.post(reverse("charge-dismiss", args=[stored.pk]), {"reason": "A job booked through Setmore"})
        stored.refresh_from_db()
        self.assertIsNotNone(stored.dismissed_at)
        self.assertNotIn(stored, payments.open_charges())

    @LIVE
    def test_after_the_launch_the_waiting_person_gets_a_push(self):
        Subscription.objects.create(user=self.owner_user, endpoint="https://fcm.googleapis.com/fcm/send/made-up", p256dh="x", auth="y")
        payments.start_wait(self.job, self.owner_user)
        self.tap_to_pay(self.owed())
        [push] = Pending.objects.filter(category=Pending.Category.PAYMENT)
        self.assertEqual((push.user, push.title, push.body), (self.owner_user, "Card payment to match", "Pat, Full Detail"))
        self.assertEqual(push.url, reverse("appointment-payments", args=[self.job.pk]))

    def test_before_the_launch_no_push(self):
        Subscription.objects.create(user=self.owner_user, endpoint="https://fcm.googleapis.com/fcm/send/made-up", p256dh="x", auth="y")
        payments.start_wait(self.job, self.owner_user)
        self.tap_to_pay(self.owed())
        self.assertFalse(Pending.objects.exists())


class LaunchTests(PaymentsTestCase):
    def imported(self):
        return self.book(11, source=Appointment.Source.IMPORT)

    def test_before_the_launch_an_imported_job_is_never_matched_or_suggested(self):
        job = self.imported()
        stored = self.tap_to_pay(self.owed(job), created=local(self.day, 11).timestamp())
        self.assertTrue(stored.before_launch)
        self.assertNotIn(job, [found for found, _ in payments.suggestions(stored)])
        wait = payments.start_wait(job, self.owner_user)
        self.assertIsNone(payments.offer(wait))
        self.client.post(reverse("charge-match", args=[stored.pk, job.pk]))
        self.assertFalse(Payment.objects.exists())

    def test_before_the_launch_nothing_goes_on_alerts(self):
        stored = self.tap_to_pay(self.owed())
        StripeCharge.objects.filter(pk=stored.pk).update(received_at=timezone.now() - datetime.timedelta(days=2))
        self.assertFalse([item for item in action_items.each_item() if item.kind == "unmatched_payment"])

    @LIVE
    def test_after_the_launch_one_unmatched_24_hours_goes_on_alerts(self):
        stored = self.tap_to_pay(self.owed())
        self.assertFalse([item for item in action_items.each_item() if item.kind == "unmatched_payment"])
        StripeCharge.objects.filter(pk=stored.pk).update(received_at=timezone.now() - datetime.timedelta(hours=25))
        [item] = [item for item in action_items.each_item() if item.kind == "unmatched_payment"]
        self.assertEqual(item.url, reverse("unmatched-payments"))

    @LIVE
    def test_a_payment_taken_before_the_launch_stays_off_alerts_after_it(self):
        with override_settings(PAYMENTS_LIVE=False):
            stored = self.tap_to_pay(self.owed())
        StripeCharge.objects.filter(pk=stored.pk).update(received_at=timezone.now() - datetime.timedelta(days=2))
        self.assertFalse([item for item in action_items.each_item() if item.kind == "unmatched_payment"])
        job = self.imported()
        self.assertFalse(payments.may_match(job, StripeCharge.objects.get(pk=stored.pk)))


class UnpaidTests(PaymentsTestCase):
    def complete(self, job, days_ago):
        Appointment.objects.filter(pk=job.pk).update(status=Appointment.Status.COMPLETED,
                                                     completed_at=timezone.now() - datetime.timedelta(days=days_ago))
        return self.fresh(job)

    def test_completed_jobs_with_a_balance_are_listed(self):
        job = self.complete(self.job, 1)
        page = self.client.get(reverse("unpaid-jobs"))
        self.assertContains(page, payments.dollars(self.owed(job)))
        payments.record(job, PaymentMethod.CASH, self.owed(job), user=self.owner_user)
        self.assertEqual(payments.unpaid_jobs(), [])

    def test_unpaid_3_days_goes_on_alerts_a_setting(self):
        job = self.complete(self.job, 2)
        self.assertFalse([item for item in action_items.each_item() if item.kind == "unpaid"])
        self.complete(job, 4)
        [item] = [item for item in action_items.each_item() if item.kind == "unpaid"]
        self.assertEqual(item.url, reverse("appointment-payments", args=[job.pk]))
        PaymentSettings.objects.update_or_create(pk=1, defaults={"unpaid_days": 7})
        self.assertFalse([item for item in action_items.each_item() if item.kind == "unpaid"])

    def test_imported_and_test_jobs_arent_unpaid_jobs(self):
        self.complete(self.job, 5)
        Appointment.objects.filter(pk=self.job.pk).update(source=Appointment.Source.IMPORT)
        self.assertEqual(payments.unpaid_jobs(), [])

    def test_a_manager_changes_the_days_with_history(self):
        response = self.client.post(reverse("payment-settings"), {"unpaid_days": "5"})
        self.assertRedirects(response, reverse("payment-settings"))
        self.assertEqual(PaymentSettings.get().unpaid_days, 5)
        self.client.force_login(self.helper_user)
        self.assertEqual(self.client.post(reverse("payment-settings"), {"unpaid_days": "9"}).status_code, 403)


class DepartedTests(PaymentsTestCase):
    def test_departed_opens_the_payment_screen(self):
        response = self.client.post(reverse("appointment-day-of", args=[self.job.pk, "departed"]))
        self.assertRedirects(response, reverse("appointment-payments", args=[self.job.pk]))
        page = self.client.get(reverse("appointment-payments", args=[self.job.pk]))
        for words in ("Tap to Pay", "Text link", "QR code", "Record payment"):
            self.assertContains(page, words)


class SecretsTests(SimpleTestCase):
    def test_only_the_public_service_holds_stripes_secrets(self):
        from messaging.test_status import secrets_in

        names = ["STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET"]
        self.assertEqual(secrets_in("public", names), [True, True])
        for service in ("app", "calendar-worker"):
            with self.subTest(service=service):
                self.assertEqual(secrets_in(service, names), [False, False])
