"""Alerts (decision 0156): the action items in groups, most urgent first,
a group shown only with something in it; one row an item with its one
main button; each item clearing itself once resolved elsewhere; "All
clear." when there is nothing; the tab's badge; and the old names and
addresses. Every name, number and text is made up."""

import datetime
import re
import uuid
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment, MatchFlag
from billing.methods import PaymentMethod
from billing.models import StripeCharge, TaxJurisdiction, TaxRate
from calendars.models import CalendarFlag
from messaging.models import Message
from notifications.models import State, Subscription
from publicapi.models import QuoteRequest, TimeRequest

from . import action_items
from .fixtures import JobsTestCase, local, open_day
from .test_phone_links import ANDROID, HOST

GROUPS = ["confirm", "requests", "messages", "matches", "payments", "system"]


class AlertsTestCase(JobsTestCase):
    def job(self, days=10, hour=8):
        return booking.book(self.customer, self.vehicle, local(open_day(days), hour),
                            booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1), address=self.address)

    def to_confirm(self, job=None, reason=Appointment.UnconfirmedReason.CALL):
        job = job or self.job()
        Appointment.objects.filter(pk=job.pk).update(confirmation=Appointment.Confirmation.UNCONFIRMED, unconfirmed_reason=reason)
        return job

    def quote_request(self):
        return QuoteRequest.objects.create(reference="Q-INVENT1", customer=self.customer)

    def offline_request(self):
        return TimeRequest.objects.create(request_id=uuid.uuid4(), customer=self.customer, submitted_at=timezone.now())

    def text(self, body="Can you come at 9 instead?", kind=Message.Kind.REPLY):
        return Message.objects.create(customer=self.customer, phone=self.customer.mobile, direction=Message.Direction.INBOUND,
                                      kind=kind, body=body, status=Message.Status.RECEIVED,
                                      quo_link="https://my.quo.com/inbox/PNinvented/c/CNinvented")

    def match(self, job=None):
        job = job or self.job(12)
        return MatchFlag.objects.create(appointment=job, customer=self.customer, field=MatchFlag.Field.NAME,
                                        booked_value="Patricia Example", record_value="Pat Example")

    def stripe_payment(self):
        charge = StripeCharge.objects.create(charge_id="ch_invented1", kind=StripeCharge.Kind.CARD_PRESENT, amount=Decimal("120.00"),
                                             method=PaymentMethod.CARD, paid_at=timezone.now() - datetime.timedelta(days=2))
        StripeCharge.objects.filter(pk=charge.pk).update(received_at=timezone.now() - datetime.timedelta(days=2))
        return charge

    def tax_rate(self):
        place = TaxJurisdiction.objects.create(state="TN", name="Sample City", kind=TaxJurisdiction.Kind.CITY)
        return TaxRate.objects.create(jurisdiction=place, state_rate=Decimal("7"), local_rate=Decimal("2.75"),
                                      effective_from=timezone.localdate() + datetime.timedelta(days=30))

    def sees_texts(self):
        """SMS text notifications on: a customer's ordinary text is listed (decision 0148)."""
        from notifications.models import Preference

        Preference.objects.update_or_create(user=self.owner_user, defaults={"texts": True})

    def page(self, client=None):
        return (client or self.client).get(reverse("alerts"))

    def group(self, key, page=None):
        """The group's section, as HTML, or "" when it isn't shown."""
        html = (page or self.page()).content.decode()
        found = re.search(rf'<section class="alert-group" id="alerts-{key}".*?</section>', html, re.S)
        return found.group(0) if found else ""

    def kinds(self, key):
        return re.findall(r'data-kind="([a-z_]+)"', self.group(key))

    def badge(self, client=None):
        return (client or self.client).get(reverse("alerts-count")).json()["count"]


class EmptyTests(AlertsTestCase):
    def test_nothing_open_is_all_clear_with_no_group(self):
        page = self.page()
        self.assertContains(page, '<p class="empty all-clear">All clear.</p>')
        self.assertNotContains(page, 'id="alerts-')
        for name in ("Requests", "Matches", "Unpaid", "Stripe payments"):
            self.assertContains(page, f'<strong>{name}</strong><span class="val">None</span>')
        self.assertEqual(self.badge(), 0)
        self.assertContains(page, "data-badge aria-hidden=\"true\" hidden", count=2)


@override_settings(PAYMENTS_LIVE=True)
class GroupTests(AlertsTestCase):
    def test_only_a_group_with_something_in_it_is_shown(self):
        self.match()
        html = self.page().content.decode()
        self.assertEqual(re.findall(r'<section class="alert-group" id="alerts-([a-z]+)"', html), ["matches"])
        self.assertNotIn("All clear.", html)

    def test_each_group_most_urgent_first_and_the_badge_the_total(self):
        self.to_confirm()
        self.quote_request()
        self.text(kind=Message.Kind.OPT_OUT, body="STOP")
        self.match()
        self.stripe_payment()
        self.tax_rate()
        page = self.page()
        self.assertNotContains(page, "All clear.")
        expected = {"confirm": ["call_to_confirm"], "requests": ["quote_request"], "messages": ["stop_reply"],
                    "matches": ["customer_match"], "payments": ["unmatched_payment"], "system": ["tax_rate"]}
        self.assertEqual(re.findall(r'<section class="alert-group" id="alerts-([a-z]+)"', page.content.decode()), GROUPS)
        for key, kinds in expected.items():
            with self.subTest(group=key):
                self.assertEqual(self.kinds(key), kinds)
        self.assertEqual(self.badge(), 6)
        self.assertEqual(self.badge(), sum(group["count"] for group in page.context["alerts"]["groups"]))
        self.assertContains(page, '<span class="count" data-badge aria-hidden="true">6</span>', count=2)

    def test_each_item_clears_itself_once_resolved_elsewhere(self):
        self.sees_texts()
        job = self.to_confirm()
        soon = self.to_confirm(self.job(1), Appointment.UnconfirmedReason.TEXT_REPLY)
        request = self.quote_request()
        offline = self.offline_request()
        reply, stop, help_text = self.text(), self.text("STOP", Message.Kind.OPT_OUT), self.text("HELP", Message.Kind.HELP)
        flag = self.match()
        charge = self.stripe_payment()
        clash = CalendarFlag.objects.create(kind=CalendarFlag.Kind.CLASH, appointment=self.job(14), summary="Dentist")
        rate = self.tax_rate()
        state = State.get()
        State.objects.filter(pk=state.pk).update(key_problem="The private key doesn't match the public key", keys_checked_at=timezone.now())
        steps = [
            ("confirm", "call_to_confirm", lambda: Appointment.objects.filter(pk=job.pk).update(confirmation=Appointment.Confirmation.CONFIRMED)),
            ("confirm", "unconfirmed", lambda: Appointment.objects.filter(pk=soon.pk).update(status=Appointment.Status.CANCELED)),
            ("requests", "quote_request", lambda: QuoteRequest.objects.filter(pk=request.pk).update(status=QuoteRequest.Status.DECLINED)),
            ("requests", "time_request", lambda: TimeRequest.objects.filter(pk=offline.pk).update(status=TimeRequest.Status.BOOKED)),
            ("messages", "reply", lambda: Message.objects.filter(pk=reply.pk).update(handled_at=timezone.now())),
            ("messages", "stop_reply", lambda: Message.objects.filter(pk=stop.pk).update(handled_at=timezone.now())),
            ("messages", "help_reply", lambda: Message.objects.filter(pk=help_text.pk).update(handled_at=timezone.now())),
            ("matches", "customer_match", lambda: MatchFlag.objects.filter(pk=flag.pk).update(
                resolution=MatchFlag.Resolution.KEEP_RECORD, resolved_at=timezone.now())),
            ("payments", "unmatched_payment", lambda: StripeCharge.objects.filter(pk=charge.pk).update(dismissed_at=timezone.now())),
            ("system", "clash", lambda: CalendarFlag.objects.filter(pk=clash.pk).update(outcome=CalendarFlag.Outcome.KEPT)),
            ("system", "tax_rate", lambda: TaxRate.objects.filter(pk=rate.pk).update(approved_at=timezone.now())),
            ("system", "push_keys", lambda: State.objects.filter(pk=state.pk).update(key_problem="")),
        ]
        total = self.badge()
        self.assertEqual(total, len(steps))
        for key, kind, resolve in steps:
            with self.subTest(kind=kind):
                self.assertIn(kind, self.kinds(key))
                resolve()
                self.assertNotIn(kind, self.kinds(key))
                total -= 1
                self.assertEqual(self.badge(), total)
        self.assertContains(self.page(), "All clear.")


class RowTests(AlertsTestCase):
    def row(self, kind, page=None):
        html = (page or self.page()).content.decode()
        return re.search(rf'<li class="alert-row" data-kind="{kind}">.*?</li>', html, re.S).group(0)

    def test_a_row_is_what_who_and_when_and_opens_the_full_detail(self):
        job = self.to_confirm()
        row = self.row("call_to_confirm")
        self.assertIn("<strong>Call to confirm</strong>", row)
        when = action_items.formats.short_when(job.scheduled_start)
        self.assertIn(f'<span class="sub">Pat · job {when}</span>', row)
        self.assertIn(f'href="{reverse("appointment", args=[job.pk])}"', row)
        self.assertNotIn("Example", row)

    def test_the_main_buttons(self):
        self.sees_texts()
        self.to_confirm()
        request = self.quote_request()
        reply = self.text()
        flag = self.match()
        with override_settings(PAYMENTS_LIVE=True):
            self.stripe_payment()
            page = self.page()
        self.assertIn(f'<a class="button alert-button" href="tel:+1{self.customer.mobile}">Call</a>', self.row("call_to_confirm", page))
        self.assertIn(f'href="{reverse("quote-request", args=[request.pk])}">Price it</a>', self.row("quote_request", page))
        done = self.row("reply", page)
        self.assertIn(f'<form method="post" action="{reverse("message-handled", args=[reply.pk])}">', done)
        self.assertIn('<button type="submit" class="alert-button">Done</button>', done)
        self.assertIn(f'href="{reverse("customer-match", args=[flag.appointment_id])}">Review</a>', self.row("customer_match", page))
        self.assertIn(f'href="{reverse("unmatched-payments")}">Match</a>', self.row("unmatched_payment", page))

    @override_settings(ALLOWED_HOSTS=[HOST], QUO_ANDROID_PACKAGE="com.openphone", QUO_FROM_NUMBER="4235550100")
    def test_call_opens_quo_on_android(self):
        self.to_confirm()
        page = self.client.get(reverse("alerts"), HTTP_USER_AGENT=ANDROID, HTTP_HOST=HOST, secure=True)
        row = self.row("call_to_confirm", page)
        self.assertIn(f'href="intent:+1{self.customer.mobile}#Intent;scheme=tel;action=android.intent.action.DIAL;package=com.openphone;', row)

    def test_done_takes_a_text_off_and_returns_to_alerts(self):
        self.sees_texts()
        reply = self.text()
        response = self.client.post(reverse("message-handled", args=[reply.pk]), {"next": reverse("alerts")})
        self.assertRedirects(response, reverse("alerts"), fetch_redirect_response=False)
        self.assertNotIn("reply", self.kinds("messages"))

    def test_a_text_opens_in_full_with_quo_call_and_done(self):
        job = self.job()
        stop = self.text("Stop please", Message.Kind.OPT_OUT)
        self.assertIn(f'href="{reverse("alert-text", args=[stop.pk])}"', self.row("stop_reply"))
        page = self.client.get(reverse("alert-text", args=[stop.pk]))
        self.assertContains(page, "<h1>Replied STOP</h1>")
        self.assertContains(page, "Stop please")
        self.assertContains(page, "Pat Example")
        self.assertContains(page, reverse("appointment", args=[job.pk]))
        self.assertContains(page, "nothing was canceled")
        self.assertContains(page, 'href="https://my.quo.com/inbox/PNinvented/c/CNinvented"')
        self.assertContains(page, f"tel:+1{self.customer.mobile}")
        self.assertContains(page, '<button type="submit" class="primary">Done</button>')

    def test_items_about_one_job_are_one_row_that_says_what_else(self):
        job = self.to_confirm()
        CalendarFlag.objects.create(kind=CalendarFlag.Kind.CLASH, appointment=job, summary="Dentist")
        self.assertEqual(self.kinds("confirm"), ["call_to_confirm"])
        self.assertEqual(self.kinds("system"), [])
        self.assertIn("also time off conflict", self.row("call_to_confirm"))
        self.assertEqual(self.badge(), 1)


class PerPersonTests(AlertsTestCase):
    def test_a_devices_failure_is_only_its_owners_and_never_pushed(self):
        Subscription.objects.create(user=self.helper_user, endpoint="https://push.example.com/invented", p256dh="x", auth="y",
                                    device="Pixel", last_error="410: Gone", last_error_at=timezone.now())
        self.assertEqual(self.badge(), 0)
        helper = self.client_class()
        helper.force_login(self.helper_user)
        self.assertEqual(re.findall(r'data-kind="([a-z_]+)"', self.group("system", self.page(helper))), ["push_device"])
        self.assertEqual(self.badge(helper), 1)
        self.assertIn("push_device", action_items.NOT_PUSHED)

    def test_a_customers_ordinary_text_only_with_sms_notifications_on(self):
        self.text()
        self.assertEqual(self.badge(), 0)
        self.sees_texts()
        self.assertEqual(self.badge(), 1)
        self.assertEqual(self.kinds("messages"), ["reply"])


class NameTests(AlertsTestCase):
    def test_needs_you_is_gone_from_the_screens(self):
        self.to_confirm()
        for name in ("alerts", "notifications", "customer-matches", "unpaid-jobs", "unmatched-payments", "payment-settings"):
            with self.subTest(name=name):
                page = self.client.get(reverse(name))
                self.assertEqual(page.status_code, 200)
                self.assertNotContains(page, "needs you")
                self.assertNotContains(page, "Needs you")
                self.assertNotContains(page, "Review queue")
        self.assertContains(self.client.get(reverse("notifications")), "New action items")

    def test_the_review_queue_is_customer_matches_and_its_old_addresses_redirect(self):
        flag = self.match()
        page = self.client.get(reverse("customer-matches"))
        self.assertContains(page, "<h1>Matches</h1>")
        self.assertContains(page, reverse("customer-match", args=[flag.appointment_id]))
        self.assertRedirects(self.client.get("/review/"), reverse("customer-matches"), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(f"/review/{flag.appointment_id}/"), reverse("customer-match", args=[flag.appointment_id]),
                             fetch_redirect_response=False)
        job = self.client.get(f"/review/{flag.appointment_id}/", follow=True)
        self.assertContains(job, "Customer match: Pat Example")
        # The four choices are kept.
        for label in ("Change the record", "Keep the record", "Add second contact", "Move to a new customer"):
            self.assertContains(job, label)
