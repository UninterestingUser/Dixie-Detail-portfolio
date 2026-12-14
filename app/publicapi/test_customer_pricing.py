"""Customer pricing on website bookings (decision 0171): a clean quiet
match is re-quoted with the customer's rules, which the confirmation text
carries; the website's own answer never shows it; a flagged match waits
until it is settled, when Alerts offers "Apply customer pricing"."""

import datetime
from decimal import Decimal

from django.utils import timezone

from appointments.models import Appointment
from messaging.models import Message
from pricebook.models import CustomerPriceRule, PricedLine

from .test_matching import MatchingTestCase
from .testing import eastern, open_day


class WebsiteCustomerPricingTests(MatchingTestCase):
    def returning_with_rule(self, value="200", **fields):
        customer = self.returning(vehicles=(("Silver",),), **fields)
        Appointment.objects.create(customer=customer, scheduled_start=timezone.now() - datetime.timedelta(days=90),
                                   status=Appointment.Status.COMPLETED, source=Appointment.Source.OWNER)
        rule = CustomerPriceRule.objects.create(customer=customer, name="Grandfathered price", kind=CustomerPriceRule.Kind.SET_PRICE,
                                                value=Decimal(value))
        rule.services.set([self.full_detail])
        return customer, rule

    def test_a_clean_match_gets_the_customers_price_and_the_api_answer_is_unchanged(self):
        self.returning_with_rule()
        quote = self.quote(place=self.place_token)
        response = self.client.post_json("bookings", self.booking_body(quote, eastern(open_day(3), 8), color="silver"))
        self.assertEqual(response.status_code, 201, response.content)
        answer = response.json()
        appointment = Appointment.objects.get(reference=answer["reference"])
        website = appointment.website_quote
        self.assertIsNotNone(website)
        self.assertGreater(website.total_before_tax, Decimal("200.00"))
        self.assertEqual(appointment.total_before_tax, Decimal("200.00"))
        self.assertTrue(appointment.lines.filter(kind=PricedLine.Kind.CUSTOMER_PRICE).exists())
        # The website's answer is the website quote's, as before.
        self.assertEqual(answer["summary"]["total_before_tax"], quote["total_before_tax"])
        self.assertNotIn("Grandfathered", response.content.decode())
        # The confirmation text carries the customer's price.
        message = Message.objects.get(kind=Message.Kind.BOOKING_CONFIRMATION)
        self.assertIn(f"Estimate ${appointment.quote.total:,.2f}", message.body)

    def test_a_flagged_match_keeps_the_website_price_until_settled(self):
        customer, _ = self.returning_with_rule()
        appointment, _ = self.book(first_name="Jordy", color="silver")
        self.assertTrue(appointment.match_flags.exists())
        self.assertIsNone(appointment.website_quote)
        self.assertNotEqual(appointment.total_before_tax, Decimal("200.00"))
        self.assertTrue(appointment.customer_pricing_pending)
        self.assertEqual(appointment.customer, customer)

    def test_a_new_vehicle_keeps_the_website_price(self):
        customer, _ = self.returning_with_rule()
        customer.vehicles.update(year=2015, model="Camry")
        appointment, _ = self.book(color="silver")
        self.assertEqual(appointment.customer, customer)
        self.assertTrue(appointment.intake["new_vehicle_id"])
        self.assertIsNone(appointment.website_quote)
        self.assertFalse(appointment.lines.filter(kind=PricedLine.Kind.CUSTOMER_PRICE).exists())

    def test_a_customer_without_rules_is_unchanged(self):
        self.returning(vehicles=(("Silver",),))
        appointment, _ = self.book(color="silver")
        self.assertIsNone(appointment.website_quote)
        self.assertFalse(appointment.customer_pricing_pending)


class SettledMatchTests(MatchingTestCase):
    def setUp(self):
        super().setUp()
        from django.contrib.auth import get_user_model

        from control.fixtures import TailnetClient

        user = get_user_model().objects.create_user("manager", password="an-invented-password-1")
        self.owner.user = user
        self.owner.save()
        self.tailnet = TailnetClient()
        self.tailnet.force_login(user)

    def test_alerts_offer_apply_customer_pricing_once_the_match_is_settled(self):
        customer, _ = WebsiteCustomerPricingTests.returning_with_rule(self)
        appointment, _ = self.book(first_name="Jordy", color="silver")
        page = self.tailnet.get(f"/customer-matches/{appointment.pk}/")
        self.assertNotContains(page, "Apply customer pricing")
        for flag in appointment.match_flags.all():
            self.tailnet.post(f"/customer-matches/flags/{flag.pk}/", {"resolution": "keep_record"})
        self.assertFalse(appointment.match_flags.filter(resolution="").exists())
        alerts = self.tailnet.get("/alerts/")
        self.assertContains(alerts, "Apply customer pricing")
        page = self.tailnet.get(f"/customer-matches/{appointment.pk}/")
        self.assertContains(page, "Apply customer pricing")
        self.tailnet.post(f"/customer-matches/{appointment.pk}/pricing/", {"choice": "apply"})
        appointment.refresh_from_db()
        self.assertEqual(appointment.total_before_tax, Decimal("200.00"))
        self.assertIsNotNone(appointment.website_quote)
        self.assertFalse(appointment.customer_pricing_pending)
        self.assertNotContains(self.tailnet.get("/alerts/"), "Apply customer pricing")
        job = self.tailnet.get(f"/appointments/{appointment.pk}/")
        self.assertContains(job, f"Website price ${appointment.website_quote.total:,.2f}; customer pricing applied.")
