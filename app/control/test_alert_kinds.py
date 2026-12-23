"""Every kind of alert (decision 0182): its group, its short title, its one
button and where that goes, and the key that says whether it was announced
already, which never changes. Every name, number and text is made up."""

import datetime
import re
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment, MatchFlag
from billing.models import PayLink
from calendars.models import CalendarFlag, SyncTask
from contacts.models import QuoContact, QuoMatch
from messaging.models import Message, QuoStatus
from notifications.models import State, Subscription
from publicapi.models import SecondVehicleRequest, WebQuote
from scheduling.models import SchedulingSettings

from . import action_items
from .test_alerts import AlertsTestCase

HOUR = datetime.timedelta(hours=1)
CALL = "tel:+14235550101"


@override_settings(PAYMENTS_LIVE=True, TEXTS_LIVE=True)
class KindTests(AlertsTestCase):
    def one(self, kind, group, title, button, url, key):
        """The one item of this kind: its row on Alerts and its key."""
        with self.subTest(kind=kind, title=title):
            page = self.page()
            section = self.group(group, page)
            [row] = [row for row in re.findall(r'<li class="alert-row" data-kind="[a-z_]+">.*?</li>', section, re.S)
                     if f'data-kind="{kind}"' in row]
            self.assertIn(f"<strong>{title}</strong>", row)
            self.assertLessEqual(len(title.split()), 3)
            if button == "Done":
                self.assertIn(f'action="{url}"', row)
                self.assertIn('<button type="submit" class="alert-button">Done</button>', row)
            else:
                self.assertIn(f'<a class="button alert-button" href="{url}">{button}</a>', row)
            self.assertEqual([item.key for item in action_items.items(self.owner_user) if item.kind == kind], [key])

    def test_confirm(self):
        job = self.to_confirm()
        self.one("call_to_confirm", "confirm", "Call to confirm", "Call", CALL, f"call_to_confirm:{job.pk}")
        Appointment.objects.filter(pk=job.pk).update(
            unconfirmed_reason=Appointment.UnconfirmedReason.TEXT_REPLY, scheduled_start=timezone.now() + 5 * HOUR)
        self.one("unconfirmed", "confirm", "Unconfirmed", "Call", CALL, f"unconfirmed:{job.pk}")

    def test_requests(self):
        quote, offline = self.quote_request(), self.offline_request()
        self.one("quote_request", "requests", "Quote request", "Price it", reverse("quote-request", args=[quote.pk]), f"quote_request:{quote.pk}")
        self.one("time_request", "requests", "Offline request", "Review", reverse("time-request", args=[offline.pk]), f"time_request:{offline.pk}")
        job = self.job()
        web = WebQuote.objects.create(quote=job.quote, number="INVENTED", expires_at=timezone.now() + 24 * HOUR)
        second = SecondVehicleRequest.objects.create(
            reference="S-INVENT", web_quote=web, customer=self.customer, service_address=self.address, vehicle=self.vehicle,
            same_day_appointment=job, start=job.scheduled_start + 4 * HOUR)
        self.one("second_vehicle", "requests", "Booking request", "Review", reverse("second-vehicle-request", args=[second.pk]),
                 f"second_vehicle:{second.pk}")

    def test_messages(self):
        self.sees_texts()
        for body, kind, name, title in [
            ("Can you come at 9?", Message.Kind.REPLY, "reply", "Customer replied"),
            ("STOP", Message.Kind.OPT_OUT, "stop_reply", "Replied STOP"),
            ("START", Message.Kind.OPT_IN, "start_reply", "Replied START"),
            ("HELP", Message.Kind.HELP, "help_reply", "Replied HELP"),
        ]:
            message = self.text(body, kind)
            self.one(name, "messages", title, "Done", reverse("message-handled", args=[message.pk]), f"{name}:{message.pk}")
        cancel = self.text("cancel", Message.Kind.OPT_OUT)
        self.assertIn("<strong>Texted CANCEL</strong>", self.group("messages"))
        self.client.post(reverse("message-handled", args=[cancel.pk]))
        self.assertNotIn("Texted CANCEL", self.group("messages"))

    def test_yes_without_consent(self):
        message = self.text("Yes", Message.Kind.CONSENT_YES)
        [item] = action_items.items(self.owner_user)
        self.one("consent_yes", "messages", "Replied YES", "Record consent", item.button_url.replace("&", "&amp;"), f"consent_yes:{message.pk}")
        self.assertTrue(item.button_url.startswith(reverse("customer-consent", args=[self.customer.pk])))

    def test_matches(self):
        flag = self.match()
        url = reverse("customer-match", args=[flag.appointment_id])
        self.one("customer_match", "matches", "Customer match", "Review", url, f"review:{flag.appointment_id}")
        MatchFlag.objects.update(resolution=MatchFlag.Resolution.KEEP_RECORD, resolved_at=timezone.now())
        Appointment.objects.filter(pk=flag.appointment_id).update(customer_pricing_pending=True)
        self.one("customer_match", "matches", "Customer pricing", "Apply customer pricing", url, f"customer_pricing:{flag.appointment_id}")

    def test_quo_matches(self):
        match = QuoMatch.objects.create(kind=QuoMatch.Kind.QUO, match_key="invented", customer_id=self.customer.pk, matched_on="number")
        url = reverse("quo-match", args=[match.pk])
        self.one("quo_match", "matches", "Quo match", "Choose", url, f"quo_match:{match.pk}")
        QuoMatch.objects.update(kind=QuoMatch.Kind.SHARED, keys=["customer:1", "customer:2"])
        self.one("quo_match", "matches", "Shared number", "Choose", url, f"quo_match:{match.pk}")

    def test_payments(self):
        charge = self.stripe_payment()
        self.one("unmatched_payment", "payments", "Stripe payment: $120.00", "Match", reverse("unmatched-payments"), f"unmatched_payment:{charge.pk}")
        job = self.job()
        long_ago = timezone.now() - 24 * 9 * HOUR
        Appointment.objects.filter(pk=job.pk).update(status=Appointment.Status.COMPLETED, scheduled_start=long_ago, completed_at=long_ago)
        job.refresh_from_db()
        [item] = [item for item in action_items.items() if item.kind == "unpaid"]
        self.one("unpaid", "payments", item.title, "Review", reverse("appointment-payments", args=[job.pk]), f"unpaid:{job.pk}")
        self.assertRegex(item.title, r"^Unpaid: \$\d+\.\d\d$")

    def test_a_jobs_system_alerts(self):
        job = self.job()
        clash = CalendarFlag.objects.create(kind=CalendarFlag.Kind.CLASH, appointment=job, summary="Dentist")
        self.one("clash", "system", "Time Off conflict", "Review", reverse("schedule") + "#calendar-flags-heading", f"clash:{clash.pk}")
        clash.delete()
        SyncTask.objects.filter(link=f"job:{job.calendar_key}").delete()
        task = SyncTask.objects.create(link=f"job:{job.calendar_key}", due_at=timezone.now(), attempts=3)
        self.one("sync", "system", "Sync failing", "Review", reverse("appointment", args=[job.pk]), f"sync:{task.pk}")
        task.delete()
        text = Message.objects.create(customer=self.customer, phone=self.customer.mobile, direction=Message.Direction.OUTBOUND, appointment=job,
                                      kind=Message.Kind.BOOKING_CONFIRMATION, body="Dixie Detail: invented", status=Message.Status.QUEUED,
                                      due_at=timezone.now() - 24 * HOUR)
        self.one("text_stuck", "system", "Text stuck", "Review", reverse("appointment", args=[job.pk]), f"text_stuck:{text.pk}")

    def test_services_that_fail(self):
        QuoStatus.objects.update_or_create(pk=1, defaults={
            "has_key": True, "sending_checked_at": timezone.now(), "sending_error": "Quo answered 401"})
        self.one("texts_sending", "system", "Texts failing", "Review", reverse("texts-settings"), "texts_sending")
        with mock.patch("messaging.status.webhook_overdue", return_value=timezone.now() - HOUR):
            self.one("texts_webhook", "system", "Quo silent", "Review", reverse("texts-settings"), "texts_webhook")
        PayLink.objects.create(appointment=self.job(), code="invented", returned_at=timezone.now() - 2 * HOUR)
        self.one("stripe_quiet", "system", "Stripe silent", "Review", reverse("payment-settings"), "stripe_quiet")
        QuoContact.objects.create(key="customer:1", kind=QuoContact.Kind.CUSTOMER, record_id=1, customer_id=1,
                                  status=QuoContact.Status.FAILED, gave_up_at=timezone.now())
        self.one("quo_given_up", "system", "Contacts not sent", "Review", reverse("quo-contacts"), "quo_given_up")
        rate = self.tax_rate()
        self.one("tax_rate", "system", "New tax rate", "Review", reverse("sales-tax"), f"tax_rate:{rate.pk}")

    def test_notifications_and_accounts(self):
        State.get()
        State.objects.update(key_problem="No key", keys_checked_at=timezone.now())
        self.one("push_keys", "system", "Notifications down", "Review", reverse("notifications"), "push_keys")
        device = Subscription.objects.create(user=self.owner_user, endpoint="https://push.example.com/invented", p256dh="x", auth="y",
                                             device="Pixel", last_error="410: Gone", last_error_at=timezone.now())
        self.one("push_device", "system", "Notifications failing", "Review", reverse("notifications"), f"push_device:{device.pk}")
        SchedulingSettings.get()
        SchedulingSettings.objects.update(default_staff=self.second_helper)
        self.one("no_account", "system", "No account", "Review", reverse("staff-member", args=[self.second_helper.pk]),
                 f"no_account:{self.second_helper.pk}")
