"""The money screens (decision 0182): Unpaid, Stripe payments with the
payment settings' status on top, the gift card screens and Sales tax, as a
manager and as staff. Every name and amount is made up."""

import datetime
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from billing import gift_cards
from billing.methods import PaymentMethod
from billing.models import StripeCharge, StripeEvent
from core import formats

from .test_alerts import AlertsTestCase


class MoneyTests(AlertsTestCase):
    def setUp(self):
        super().setUp()
        self.staff = self.client_class()
        self.staff.force_login(self.helper_user)

    def test_stripe_payments_has_the_settings_status_on_top(self):
        for name in ("unmatched-payments", "payment-settings"):
            with self.subTest(name=name):
                page = self.client.get(reverse(name))
                self.assertContains(page, "Payments not live")
                self.assertContains(page, "Nothing from Stripe yet")
        event = StripeEvent.objects.create(event_id="evt_invented", event_type="charge.succeeded")
        with override_settings(PAYMENTS_LIVE=True):
            page = self.client.get(reverse("unmatched-payments"))
        self.assertContains(page, "Payments live")
        self.assertContains(page, f"Stripe last heard from {formats.short_when(event.received_at)}")
        self.assertContains(page, f'href="{reverse("payment-settings")}"')
        html = page.content.decode()
        self.assertLess(html.index("stripe-status"), html.index("To match"))

    def test_a_stripe_payment_is_matched_sold_or_set_aside(self):
        job = self.job()
        charge = self.stripe_payment()
        # Enough for the whole job: a payment is suggested for a job owing no more than it.
        StripeCharge.objects.filter(pk=charge.pk).update(amount=Decimal("900.00"))
        type(job).objects.filter(pk=job.pk).update(scheduled_start=charge.paid_at)
        page = self.client.get(reverse("unmatched-payments"))
        self.assertContains(page, f'action="{reverse("charge-match", args=[charge.pk, job.pk])}"')
        self.assertContains(page, 'aria-label="Match to Pat Example')
        self.assertContains(page, f'{reverse("gift-card-sell")}?charge={charge.pk}')
        self.client.post(reverse("charge-dismiss", args=[charge.pk]), {"reason": "A made-up reason"})
        self.assertContains(self.client.get(reverse("unmatched-payments")), "Every payment is on a job.")

    def test_unpaid_has_the_total_on_top(self):
        self.assertContains(self.client.get(reverse("unpaid-jobs")), "Every completed job is paid.")
        job = self.job()
        long_ago = timezone.now() - datetime.timedelta(days=9)
        type(job).objects.filter(pk=job.pk).update(status="completed", completed_at=long_ago)
        page = self.staff.get(reverse("unpaid-jobs"))
        self.assertContains(page, f"Completed {formats.short_date(long_ago)}")
        self.assertContains(page, f'href="{reverse("appointment-payments", args=[job.pk])}"')

    def test_only_a_manager_is_offered_the_void(self):
        card = gift_cards.sell(amount=Decimal("80.00"), method=PaymentMethod.CASH, user=self.owner_user, buyer=self.customer)
        url, void = reverse("gift-card", args=[card.pk]), reverse("gift-card-void", args=[card.pk])
        self.assertContains(self.client.get(url), f'action="{void}"')
        page = self.staff.get(url)
        self.assertContains(page, card.code)
        self.assertContains(page, "data-print-card")
        self.assertNotContains(page, void)
        self.staff.post(void, {"reason": "Invented"})
        card.refresh_from_db()
        self.assertIsNone(card.voided_at)

    def test_a_problem_with_a_folded_field_opens_the_fold(self):
        data = {"first_name": "Jo", "mobile": "4235550177", "amount": "50", "kind": "cash_value", "notes": "x"}
        self.assertContains(self.client.get(reverse("gift-card-sell")), '<details class="fold">')
        self.assertContains(self.client.post(reverse("gift-card-sell"), {**data, "amount": ""}), '<details class="fold" open>', status_code=400)

    def test_a_new_rate_is_approved_by_a_manager_only(self):
        rate = self.tax_rate()
        approve, reject = reverse("rate-approve", args=[rate.pk]), reverse("rate-reject", args=[rate.pk])
        page = self.client.get(reverse("sales-tax"))
        for text in (f'action="{approve}" id="approve-{rate.pk}"', f'form="approve-{rate.pk}"', f'action="{reject}"', "7% state + 2.75% local"):
            self.assertContains(page, text)
        page = self.staff.get(reverse("sales-tax"))
        self.assertContains(page, "Sample City")
        self.assertNotContains(page, approve)
        self.assertNotContains(page, reject)
        self.client.post(reject)
        self.assertContains(self.client.get(reverse("sales-tax")), "None. Checked every morning.")
