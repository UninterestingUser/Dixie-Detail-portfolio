"""Every screen is three taps from Today at most (decision 0185). From Today,
each link on each screen is followed as a manager would tap it, with something
on every list. A screen further away, or one no link reaches, fails by name.
Every name and number is made up."""

import datetime
from decimal import Decimal
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from django.test import override_settings
from django.urls import NoReverseMatch, Resolver404, get_resolver, resolve, reverse
from django.utils import timezone

from appointments.models import Appointment
from billing import gift_cards, payments
from billing.methods import PaymentMethod
from calendars.models import CalendarFlag
from contacts.models import QuoMatch
from customers.models import Consent
from marketing.models import Review
from messaging.models import Message
from pricebook import publishing
from pricebook.models import CustomerPriceRule, PricebookVersion
from promotions.models import Promotion
from publicapi.models import SecondVehicleRequest, WebQuote
from scheduling.models import AffectedJob, DateException, SettingsChange, TimeOffEvent
from vehicles.models import ClassificationRule, VehicleClass

from .test_alerts import AlertsTestCase

TAPS = 3
# Pages a link from Today doesn't open, and how each is reached.
NOT_FROM_TODAY = {
    "sign-in": "before anyone is signed in",
    "offline": "shown by the service worker with no connection",
    "phone-fallback": "opened by a Call or Text button on a phone without Quo",
    "notification-act": "a signed link in a notification",
    "manifest": "read by the browser",
    "service-worker": "read by the browser",
    # Parts of a screen, fetched as it is used.
    "alerts-count": "the bell's count",
    "schedule-more": "more days of the schedule, on scrolling",
    "payment-offer": "the Tap to Pay offer, on Payment",
    "gift-card-sale-split": "the card's part and the tip, on a gift card's Payment, as it is typed",
    "gift-card-sale-offer": "the same, on a gift card's Payment",
    "vehicle-picker": "the year, make and model menus",
    "quote-photo": "a photo on a quote request",
    "payment-split": "how an amount splits, on Payment, as it is typed",
    "appointment-directions": "goes to Google Maps",
    # After a form on a screen that is a tap or two away.
    "availability-book": "after a time is tapped on Price & book",
    "price-rule-jobs": "after a customer's pricing is saved",
    # Older addresses that go to a screen in the list.
    "account": "More", "home": "Today", "open-times": "Price & book", "price": "Price & book",
    "customer-matches-old": "Matches", "customer-match-old": "a match", "text-templates": "Texts", "services": "Staff",
}

# Four taps, on purpose. Anything else this far away fails.
FURTHER = {
    "scheduling-change": "one settings change's jobs, behind the list of all that wait on Schedule, under More",
    "site-review-delete": "the question before a review is deleted, on that review",
}


class Links(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.found = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "a" and (href := dict(attrs).get("href")):
            self.found.append(href)


@override_settings(PAYMENTS_LIVE=True, TEXTS_LIVE=True, GOOGLE_OAUTH_CLIENT_ID="made-up", GOOGLE_OAUTH_CLIENT_SECRET="made-up", GMAIL_SEND_REFRESH_TOKEN="made-up")
class ThreeTapsTests(AlertsTestCase):
    def something_on_every_list(self):
        now, today = timezone.now(), timezone.localdate()
        job = self.to_confirm(self.job(1))
        done = self.job(3)
        Appointment.objects.filter(pk=done.pk).update(status="completed", scheduled_start=now - datetime.timedelta(days=9), completed_at=now - datetime.timedelta(days=9))
        self.quote_request(), self.offline_request(), self.match(job), self.stripe_payment(), self.tax_rate()
        self.sees_texts(), self.text(), self.text("STOP", Message.Kind.OPT_OUT)
        web = WebQuote.objects.create(quote=job.quote, number="INVENTED", expires_at=now + datetime.timedelta(days=1))
        SecondVehicleRequest.objects.create(
            reference="S-INVENT", web_quote=web, customer=self.customer, service_address=self.address, vehicle=self.vehicle,
            same_day_appointment=job, start=job.scheduled_start + datetime.timedelta(hours=4))
        gift_cards.sell(amount=Decimal("50.00"), method=PaymentMethod.CASH, buyer=self.customer, user=self.owner_user)
        gift_cards.start_sale(buyer=self.customer, amount=Decimal("50.00"), user=self.owner_user)
        # Part paid, so the job has a receipt to send.
        payments.record(job, PaymentMethod.CASH, Decimal("5.00"), user=self.owner_user)
        CustomerPriceRule.objects.create(customer=self.customer, name="Invented", kind=CustomerPriceRule.Kind.PERCENT_OFF, value=10, all_vehicles=True)
        sale = Promotion.objects.create(name="Invented Sale", kind=Promotion.Kind.PERCENT_OFF, value=10, starts_on=today, ends_on=today)
        sale.services.set([self.full_detail])
        Review.objects.create(name="Lee Z.", text="Invented.", reviewed_on=today)
        # A published version with a booked job still to decide, and a draft.
        version = PricebookVersion.new_draft()
        version.prices.update(price=300)
        publishing.publish(version, today, {}, log_choices=False)
        PricebookVersion.new_draft()
        change = SettingsChange.objects.create(summary="Invented", made_by=self.owner_user)
        AffectedJob.objects.create(change=change, appointment=job, rules_broken=["Invented rule"])
        DateException.objects.create(date=today + datetime.timedelta(days=1), kind="closed", reason="Invented")
        TimeOffEvent.objects.create(event_id="invented-off", summary="Away", all_day=True, first_date=today, last_date=today + datetime.timedelta(days=1), copied_at=now)
        CalendarFlag.objects.create(kind="time_off", appointment=job, summary="Away")
        ClassificationRule.objects.create(position=10, name="Invented", vehicle_class=VehicleClass.objects.get(name="Medium"), conditions={"curb_weight": {"over": 4500}})
        QuoMatch.objects.create(kind=QuoMatch.Kind.QUO, match_key="invented", customer_id=self.customer.pk, matched_on="number")
        Consent.objects.filter(customer=self.customer).delete()

    def taps_to_each(self):
        """{address name: (taps from Today, the address)}, the nearest of each."""
        nearest, seen, now = {}, {reverse("today")}, [reverse("today")]
        looks = {}
        for taps in range(12):
            following = []
            for url in now:
                response = self.client.get(url, follow=True)
                if response.status_code != 200 or "text/html" not in response.get("Content-Type", ""):
                    continue
                self.assertNotIn("Booking rules", response.content.decode(), f"{url}: that page is Schedule, under More (decision 0197)")
                last = urlsplit(response.redirect_chain[-1][0]).path if response.redirect_chain else urlsplit(url).path
                for path in (urlsplit(url).path, last):
                    nearest.setdefault(resolve(path).url_name, (taps, url))
                for href in Links(response.content.decode()).found:
                    link = urlsplit(urljoin(url, href))
                    address = link.path + (f"?{link.query}" if link.query else "")
                    if link.scheme or link.netloc or not link.path.startswith("/") or address in seen:
                        continue
                    seen.add(address)
                    try:
                        name = resolve(link.path).url_name
                    except Resolver404:
                        self.fail(f"A link on {url} goes nowhere: {href}")
                    # A few of each kind: one customer's page is like the next.
                    kind = (name, link.query.split("=")[0])
                    looks[kind] = looks.get(kind, 0) + 1
                    if link.path.startswith("/admin/") or looks[kind] > 4:
                        continue
                    following.append(address)
            now = following
            if not now:
                break
        return nearest

    def is_a_page(self, name):
        """Whether the address opens by itself. One that only takes a form
        answers 405."""
        for value in (1, "invented"):
            for param in ({}, *({key: value for key in keys} for keys in self.params[name])):
                try:
                    return self.client.get(reverse(name, kwargs=param)).status_code != 405
                except NoReverseMatch:
                    continue
        return True

    def far(self, nearest):
        return {name for name, (taps, _) in nearest.items() if taps > TAPS and name not in NOT_FROM_TODAY}

    def test_nothing_staff_can_open_is_further(self):
        self.something_on_every_list()
        self.client.force_login(self.helper_user)
        nearest = self.taps_to_each()
        self.assertIn("appointment", nearest)
        self.assertEqual(self.far(nearest) - set(FURTHER), set(), f"More than {TAPS} taps from Today: {nearest}")

    def test_every_screen_is_three_taps_from_today_at_most(self):
        self.something_on_every_list()
        nearest = self.taps_to_each()
        self.assertEqual(self.far(nearest), set(FURTHER), f"More than {TAPS} taps from Today, or no longer: {nearest}")

        self.params = {name: [params for possibilities, *_ in entries for _, params in possibilities]
                       for name, entries in get_resolver("control.urls").reverse_dict.lists() if isinstance(name, str)}
        missed = {name for name in self.params if name not in nearest and self.is_a_page(name)}
        self.assertEqual(missed - set(NOT_FROM_TODAY), set(), "No link from Today opens these")
        self.assertEqual(set(NOT_FROM_TODAY) - set(self.params), set(), "Listed here, but no longer an address")
