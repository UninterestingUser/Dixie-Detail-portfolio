"""A customer's own alerts on their screen (decision 0186): the rows Alerts
shows about them, for each person, without their name, and never another
customer's. Every name, number and text is made up."""

import datetime
import re
import uuid

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment, MatchFlag
from calendars.models import CalendarFlag, SyncTask
from contacts.models import QuoMatch
from customers.models import Address, Customer
from messaging.models import Message
from publicapi import decisions
from publicapi.models import QuoteRequest, SecondVehicleRequest, TimeRequest, WebQuote
from vehicles.models import Vehicle

from . import action_items
from .fixtures import local, open_day
from .test_alerts import AlertsTestCase

HOUR = datetime.timedelta(hours=1)
# Every kind that is about a customer.
KINDS = {
    "call_to_confirm", "unconfirmed", "quote_request", "quoted", "time_request", "second_vehicle", "reply", "stop_reply", "start_reply",
    "help_reply", "consent_yes", "customer_match", "quo_match", "unpaid", "clash", "sync", "text_stuck",
}


@override_settings(PAYMENTS_LIVE=True, TEXTS_LIVE=True)
class CustomerAlertsTests(AlertsTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.other = Customer.objects.create(first_name="Robin", last_name="Invented", mobile="4235550102")

    def setUp(self):
        super().setUp()
        self.helper_client = self.client_class()
        self.helper_client.force_login(self.helper_user)

    def booked(self, customer, days, **changes):
        address, _ = Address.objects.get_or_create(customer=customer, line1="100 Sample Rd", city="Calhoun", state="TN", zip_code="37309")
        vehicle, _ = Vehicle.objects.get_or_create(customer=customer, year=2019, make="Toyota", model="RAV4", vehicle_class=self.crossover, size_variant=self.two_rows)
        job = booking.book(customer, vehicle, local(open_day(days)), booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1), address=address)
        Appointment.objects.filter(pk=job.pk).update(**changes)
        job.refresh_from_db()
        return job

    def quote(self, customer, reference, priced=False):
        item = QuoteRequest.objects.create(reference=reference, customer=customer, vehicle_year=2021, vehicle_make="Ford", vehicle_model_name="Transit 250",
                                           vehicle_class=self.crossover, size_variant=self.two_rows, service=self.full_detail)
        if priced:
            decisions.price_quote_request(item, self.full_detail, self.crossover, 425, 360, self.owner_user, crew=[self.owner])
        return item

    def everything(self, customer, tag):
        """One alert of each kind about the customer."""
        now, unconfirmed = timezone.now(), Appointment.Confirmation.UNCONFIRMED
        self.booked(customer, 5, confirmation=unconfirmed, unconfirmed_reason=Appointment.UnconfirmedReason.CALL)
        self.booked(customer, 9, confirmation=unconfirmed, unconfirmed_reason=Appointment.UnconfirmedReason.TEXT_REPLY, scheduled_start=now + 5 * HOUR)
        self.quote(customer, f"Q-NEW{tag}")
        self.quote(customer, f"Q-PRICE{tag}", priced=True)
        TimeRequest.objects.create(request_id=uuid.uuid4(), customer=customer, submitted_at=now)
        same_day = self.booked(customer, 40)
        web = WebQuote.objects.create(quote=same_day.quote, number=f"INVENT{tag}", expires_at=now + 24 * HOUR)
        SecondVehicleRequest.objects.create(reference=f"S-INV{tag}", web_quote=web, customer=customer, service_address=same_day.service_address,
                                            vehicle=same_day.vehicle, same_day_appointment=same_day, start=same_day.scheduled_start + 4 * HOUR)
        for body, kind in (("Can you come at 9?", Message.Kind.REPLY), ("STOP", Message.Kind.OPT_OUT), ("START", Message.Kind.OPT_IN),
                           ("HELP", Message.Kind.HELP), ("Yes", Message.Kind.CONSENT_YES)):
            Message.objects.create(customer=customer, phone=customer.mobile, direction=Message.Direction.INBOUND, kind=kind, body=body, status=Message.Status.RECEIVED)
        MatchFlag.objects.create(appointment=self.booked(customer, 50), customer=customer, field=MatchFlag.Field.NAME, booked_value="A", record_value="B")
        QuoMatch.objects.create(kind=QuoMatch.Kind.QUO, match_key=f"invented{tag}", customer_id=customer.pk, matched_on="number")
        long_ago = now - 24 * 9 * HOUR
        self.booked(customer, 60, status=Appointment.Status.COMPLETED, scheduled_start=long_ago, completed_at=long_ago)
        CalendarFlag.objects.create(kind=CalendarFlag.Kind.CLASH, appointment=self.booked(customer, 70), summary="Dentist")
        failing = self.booked(customer, 80)
        SyncTask.objects.filter(link=f"job:{failing.calendar_key}").delete()
        SyncTask.objects.create(link=f"job:{failing.calendar_key}", due_at=now, attempts=3)
        Message.objects.create(customer=customer, phone=customer.mobile, direction=Message.Direction.OUTBOUND, appointment=self.booked(customer, 90),
                               kind=Message.Kind.BOOKING_CONFIRMATION, body="Dixie Detail: invented", status=Message.Status.QUEUED, due_at=now - 24 * HOUR)

    def rows(self, client, url):
        """[(kind, the row)], less the form's own token and where it goes back to."""
        html = client.get(url).content.decode()
        found = re.findall(r'<li class="alert-row" data-kind="([a-z_]+)">(.*?)</li>', html, re.S)
        clean = lambda row: re.sub(r'<input type="hidden" name="(csrfmiddlewaretoken|next)"[^>]*>', "", row)
        return [(kind, clean(row)) for kind, row in found]

    def test_each_kind_is_as_on_their_alerts_for_an_owner_and_for_staff(self):
        self.everything(self.customer, 1)
        self.everything(self.other, 2)
        # Alerts about no customer are on neither screen.
        self.stripe_payment(), self.tax_rate()
        self.sees_texts()
        for client, user, kinds in ((self.client, self.owner_user, KINDS), (self.helper_client, self.helper_user, KINDS - {"reply"})):
            alerts = self.rows(client, reverse("alerts"))
            for customer, theirs in ((self.customer, self.other), (self.other, self.customer)):
                with self.subTest(user=str(user), customer=customer.first_name):
                    own = self.rows(client, reverse("customer", args=[customer.pk]))
                    name = f"{customer.first_name} · "
                    expected = [(kind, row.replace(name, "")) for kind, row in alerts if name in row]
                    self.assertEqual(own, expected)
                    self.assertEqual({kind for kind, _ in own}, kinds)
                    self.assertNotIn(theirs.first_name, "".join(row for _, row in own))
                    self.assertEqual({item.customer_id for item in action_items.about_customer(user, customer)}, {customer.pk})

    def test_it_is_under_the_top_card_over_the_parts_and_gone_with_nothing_open(self):
        url = reverse("customer", args=[self.customer.pk])
        self.assertNotContains(self.client.get(url), "customer-alerts")
        self.quote(self.other, "Q-OTHER")
        self.assertNotContains(self.client.get(url), "customer-alerts")
        self.quote(self.customer, "Q-OWN")
        html = self.client.get(url).content.decode()
        places = [html.index(part) for part in ('class="head-card"', 'class="customer-alerts"', 'class="seg"', 'data-part="jobs"')]
        self.assertEqual(places, sorted(places))

    def test_done_comes_back_to_the_customer_and_never_leaves_the_app(self):
        url = reverse("customer", args=[self.customer.pk])
        reply = self.text("STOP", Message.Kind.OPT_OUT)
        self.assertContains(self.client.get(url), f'<input type="hidden" name="next" value="{url}">')
        done = reverse("message-handled", args=[reply.pk])
        self.assertRedirects(self.client.post(done, {"next": url}), url, fetch_redirect_response=False)
        self.assertNotContains(self.client.get(url), "customer-alerts")
        for elsewhere in ("https://example.com/", "//example.com/", "javascript:alert(1)"):
            self.assertRedirects(self.client.post(done, {"next": elsewhere}), reverse("alerts"), fetch_redirect_response=False)
