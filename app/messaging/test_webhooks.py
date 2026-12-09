"""Quo's webhook at /api/public/v1/webhooks/quo (decision 0133): the
signature, delivery updates, STOP and START, HELP, YES matching, free text
on Alerts, and deliveries Quo sends twice. Every number, text and ID
is made up."""

import base64
import datetime
import json
import time
from unittest import mock

from django.conf import settings
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from core import formats

from appointments.models import Appointment
from control.fixtures import TailnetClient
from customers.models import Consent, Customer
from publicapi.models import SiteMode
from publicapi.test_confirmation import ConfirmationTestCase
from publicapi.testing import PublicClient
from scheduling.models import SchedulingSettings

from . import outbox, webhooks
from .models import Message, OptOut, TextSchedule, WebhookDelivery
from .testing import FakeQuo, post_webhook, received, signed_headers, status_event

SECRET = settings.QUO_WEBHOOK_SECRET


def control_client(username):
    from django.contrib.auth import get_user_model

    client = TailnetClient()
    client.session_user = get_user_model().objects.create_user(username, password="an-invented-password-1")
    client.force_login(client.session_user)
    return client


# No quiet hours, so the tests send whatever the time they run at.
@override_settings(TEXTS_QUIET_START="00:00", TEXTS_QUIET_END="00:00")
class WebhookTestCase(ConfirmationTestCase):
    def setUp(self):
        super().setUp()
        self.quo = PublicClient(origin=None, visitor="203.0.113.50")
        self.fake = FakeQuo()
        patch = self.fake.patch()
        patch.start()
        self.addCleanup(patch.stop)

    def deliver(self, data, **headers):
        return post_webhook(self.quo, data, SECRET, **headers)

    def reply(self, text, phone="4235550142"):
        response = self.deliver(received(text, phone))
        self.assertEqual(response.status_code, 200, response.content)
        return Message.objects.filter(direction=Message.Direction.INBOUND).latest("created_at")

    def unconfirmed(self, day=3, mobile="4235550142"):
        appointment, _ = self.booked(self.post(day=day, mobile=mobile))
        return appointment

    def send_queued(self):
        with override_settings(TEXTS_MODE="live"):
            return outbox.send_due()


class SignatureTests(WebhookTestCase):
    def test_a_signed_delivery_is_taken(self):
        self.assertEqual(self.deliver(received("Thanks")).status_code, 200)

    def test_unsigned_is_refused_and_read_no_further(self):
        body = json.dumps(received("Thanks")).encode()
        response = self.quo.generic("POST", "/api/public/v1/webhooks/quo", body, content_type="application/json")
        self.assertEqual(response.status_code, 401)
        self.assertFalse(Message.objects.filter(direction=Message.Direction.INBOUND).exists())

    def test_a_wrong_signature_is_refused(self):
        response = self.deliver(received("Thanks"), HTTP_WEBHOOK_SIGNATURE="v1,bm90IHRoZSByaWdodCBvbmU=")
        self.assertEqual(response.status_code, 401)

    def test_a_signature_with_another_secret_is_refused(self):
        body = json.dumps(received("Thanks")).encode()
        headers = signed_headers(body, "whsec_" + base64.b64encode(b"another-made-up-secret").decode())
        response = self.quo.generic("POST", "/api/public/v1/webhooks/quo", body, content_type="application/json", **headers)
        self.assertEqual(response.status_code, 401)

    def test_an_old_delivery_is_refused(self):
        body = json.dumps(received("Thanks")).encode()
        headers = signed_headers(body, SECRET, timestamp=int(time.time()) - 6 * 60)
        response = self.quo.generic("POST", "/api/public/v1/webhooks/quo", body, content_type="application/json", **headers)
        self.assertEqual(response.status_code, 401)

    def test_one_good_signature_among_several_is_enough(self):
        body = json.dumps(received("Thanks")).encode()
        headers = signed_headers(body, SECRET)
        headers["HTTP_WEBHOOK_SIGNATURE"] = "v1,b2xkLXNlY3JldA== " + headers["HTTP_WEBHOOK_SIGNATURE"]
        response = self.quo.generic("POST", "/api/public/v1/webhooks/quo", body, content_type="application/json", **headers)
        self.assertEqual(response.status_code, 200)

    @override_settings(QUO_WEBHOOK_SECRET="")
    def test_without_the_secret_everything_is_refused(self):
        self.assertEqual(self.deliver(received("Thanks")).status_code, 401)

    def test_the_signature_matches_quos_documented_scheme(self):
        """HMAC-SHA256 over "id.timestamp.body" with the base64-decoded
        secret, as "v1,<base64>"."""
        import hashlib
        import hmac

        key = base64.b64decode(SECRET.removeprefix("whsec_"))
        expected = base64.b64encode(hmac.new(key, b"msg_1.1700000000.{}", hashlib.sha256).digest()).decode()
        self.assertEqual(webhooks.sign(SECRET, "msg_1", "1700000000", b"{}"), f"v1,{expected}")

    def test_only_post_and_no_cors(self):
        response = self.quo.get("/api/public/v1/webhooks/quo")
        self.assertEqual(response.status_code, 405)
        self.assertFalse(response.has_header("Access-Control-Allow-Origin"))

    def test_it_is_rate_limited(self):
        with override_settings(PUBLIC_API_RATE_LIMITS={**settings.PUBLIC_API_RATE_LIMITS, "webhook": (2, 10)}):
            codes = [self.deliver(received("Thanks", message_id=f"ACin{n}")).status_code for n in range(3)]
        self.assertEqual(codes, [200, 200, 429])

    def test_it_stays_open_in_requests_mode(self):
        SiteMode.objects.update_or_create(pk=1, defaults={"mode": SiteMode.REQUESTS})
        self.assertEqual(self.deliver(received("Thanks")).status_code, 200)

    def test_a_delivery_sent_twice_is_handled_once(self):
        body = json.dumps(received("Is 9 OK instead?")).encode()
        headers = signed_headers(body, SECRET, webhook_id="msg_same")
        for _ in range(2):
            response = self.quo.generic("POST", "/api/public/v1/webhooks/quo", body, content_type="application/json", **headers)
            self.assertEqual(response.status_code, 200)
        self.assertEqual(Message.objects.filter(direction=Message.Direction.INBOUND).count(), 1)
        self.assertEqual(WebhookDelivery.objects.count(), 1)


class DeliveryTests(WebhookTestCase):
    def setUp(self):
        super().setUp()
        self.job = self.unconfirmed()
        self.request = Message.objects.get(kind=Message.Kind.CONFIRMATION_REQUEST)
        self.send_queued()
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, Message.Status.SENT)

    def test_delivered(self):
        self.deliver(status_event("message.delivered", self.request.provider_message_id))
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, Message.Status.DELIVERED)
        self.assertIsNotNone(self.request.delivered_at)

    def test_an_undeliverable_confirmation_request_puts_the_job_on_alerts_at_once(self):
        self.deliver(status_event("message.undelivered", self.request.provider_message_id, error_code="30005"))
        self.request.refresh_from_db()
        self.assertEqual((self.request.status, self.request.reason), (Message.Status.FAILED, "Quo says the text couldn't be delivered (error 30005)."))
        self.job.refresh_from_db()
        self.assertEqual(self.job.unconfirmed_reason, Appointment.UnconfirmedReason.CALL)
        self.assertContains(control_client("owner-webhook").get(reverse("alerts")), "<strong>Call to confirm</strong>")

    def test_a_failed_text_too(self):
        self.deliver(status_event("message.failed", self.request.provider_message_id))
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, Message.Status.FAILED)

    def test_an_update_about_a_text_the_owner_sent_from_quo_is_ignored(self):
        response = self.deliver(status_event("message.delivered", "ACfromtheapp"))
        self.assertEqual(response.status_code, 200)
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, Message.Status.SENT)


class StopAndStartTests(WebhookTestCase):
    def setUp(self):
        super().setUp()
        self.job = self.unconfirmed()
        self.customer = self.job.customer

    def test_stop_withdraws_consent_and_sends_nothing_more(self):
        before = timezone.now()
        message = self.reply("STOP")
        self.assertEqual(message.kind, Message.Kind.OPT_OUT)
        self.assertFalse(self.customer.has_consent(Consent.Kind.APPOINTMENT))
        withdrawn = self.customer.consents.latest("recorded_at")
        self.assertEqual((withdrawn.granted, withdrawn.source, withdrawn.wording), (False, Consent.Source.TEXT_REPLY, "Replied STOP"))
        self.assertGreaterEqual(withdrawn.recorded_at, before)
        self.assertTrue(OptOut.objects.get(phone="4235550142").active)
        # The app sends nothing back: Quo answers STOP by itself.
        self.assertFalse(Message.objects.filter(kind=Message.Kind.HELP_REPLY).exists())
        self.send_queued()
        request = Message.objects.get(kind=Message.Kind.CONFIRMATION_REQUEST)
        self.assertEqual(request.status, Message.Status.BLOCKED)
        self.assertEqual(self.fake.sends, [])

    def test_every_opt_out_word_alone_in_any_case(self):
        for number, word in enumerate(["stop", "STOPALL", "Unsubscribe", "cancel", "END", " quit "]):
            with self.subTest(word=word):
                phone = f"42355502{number:02d}"
                self.assertEqual(self.reply(word, phone=phone).kind, Message.Kind.OPT_OUT)
                self.assertTrue(OptOut.objects.get(phone=phone).active)

    def test_stop_inside_a_sentence_is_not_an_opt_out(self):
        """Quo acts only on the single word, and so does the app."""
        self.assertEqual(self.reply("Please stop by at 9").kind, Message.Kind.REPLY)
        self.assertFalse(OptOut.objects.exists())

    def test_start_restores_what_stop_withdrew(self):
        self.reply("STOP")
        message = self.reply("Start")
        self.assertEqual(message.kind, Message.Kind.OPT_IN)
        self.assertTrue(self.customer.has_consent(Consent.Kind.APPOINTMENT))
        self.assertFalse(OptOut.objects.get(phone="4235550142").active)
        self.assertEqual(self.customer.consents.latest("recorded_at").wording, "Replied START")

    def test_unstop_too(self):
        self.reply("STOP")
        self.reply("UNSTOP")
        self.assertTrue(self.customer.has_consent(Consent.Kind.APPOINTMENT))

    def test_start_records_consent_even_for_a_customer_who_never_gave_it(self):
        """The carrier delivers texts after START, so the system's consent
        matches it (decision 0162)."""
        other = Customer.objects.create(first_name="Casey", last_name="Example", mobile="4235550177")
        self.reply("START", phone="4235550177")
        self.assertTrue(other.has_consent(Consent.Kind.APPOINTMENT))
        self.assertFalse(other.has_consent(Consent.Kind.FOLLOW_UP))

    def test_start_never_gives_back_a_consent_recorded_by_mistake(self):
        """A mistake row isn't a no the customer gave (decision 0165)."""
        Consent.objects.create(customer=self.customer, kind=Consent.Kind.APPOINTMENT, granted=False, phone="4235550142",
                               source=Consent.Source.MISTAKE, note="Wrong customer")
        self.reply("START")
        self.assertFalse(self.customer.has_consent(Consent.Kind.APPOINTMENT))
        self.assertEqual(self.customer.consents.latest("recorded_at", "id").source, Consent.Source.MISTAKE)
        self.assertFalse(OptOut.objects.filter(phone="4235550142", active=True).exists())

    def test_the_customer_page_shows_the_consent_and_its_history(self):
        self.reply("STOP")
        page = control_client("owner-page").get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, "Replied STOP")
        self.assertContains(page, "Website checkbox")
        self.assertContains(page, "Text keyword (STOP or START)")


class StopOnNeedsYouTests(WebhookTestCase):
    """A STOP stops texts and nothing else, and goes on Alerts: the
    customer may mean "cancel my appointment" (decision 0139)."""

    def setUp(self):
        super().setUp()
        self.job = self.unconfirmed()
        self.customer = self.job.customer
        self.owner = control_client("owner-stop")

    def home(self):
        return self.owner.get(reverse("alerts"))

    def detail(self, message):
        """The text in full, opened by tapping its row on Alerts."""
        return self.owner.get(reverse("alert-text", args=[message.pk]))

    def test_stop_lists_the_customer_their_next_appointment_and_quo(self):
        message = self.reply("STOP")
        self.assertIsNone(message.handled_at)
        self.assertContains(self.home(), "<strong>Customer replied STOP</strong>")
        page = self.detail(message)
        self.assertContains(page, str(self.customer))
        self.assertContains(page, f"Replied STOP · next appointment {formats.short_when(self.job.scheduled_start)}")
        self.assertContains(page, "nothing was canceled")
        self.assertContains(page, "Open in Quo")
        self.assertContains(page, reverse("appointment", args=[self.job.pk]))

    def test_nothing_is_canceled(self):
        self.reply("STOP")
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, Appointment.Status.BOOKED)

    def test_another_opt_out_word_is_listed_with_that_word(self):
        message = self.reply("Quit")
        self.assertContains(self.home(), "Customer replied STOP")
        self.assertContains(self.detail(message), "Replied QUIT")

    def test_a_customer_with_no_appointment_and_an_unknown_number(self):
        self.job.delete()
        self.assertContains(self.detail(self.reply("STOP")), "Replied STOP · no appointment booked")
        unknown = self.reply("STOP", phone="4235550166")
        self.assertContains(self.home(), "(423) 555-0166 ·")
        self.assertContains(self.detail(unknown), "Unknown number (423) 555-0166")

    def test_done_takes_it_off(self):
        message = self.reply("STOP")
        self.owner.post(reverse("message-handled", args=[message.pk]))
        self.assertNotContains(self.home(), "Customer replied STOP")

    def test_start_is_listed(self):
        message = self.reply("START")
        self.assertIsNone(message.handled_at)
        self.assertContains(self.home(), "<strong>Customer replied START</strong>")


class HelpTests(WebhookTestCase):
    """The system's reply to HELP goes only while its switch is on: the
    carrier already answers HELP (decision 0162)."""

    def setUp(self):
        super().setUp()
        TextSchedule.objects.update_or_create(pk=1, defaults={"help_reply_on": True})

    def test_help_gets_the_help_text_at_once(self):
        self.unconfirmed()
        self.reply("help")
        reply = Message.objects.get(kind=Message.Kind.HELP_REPLY)
        self.assertEqual(
            reply.body,
            "Dixie Detail: How can we help? Reply here or call (423) 380-9120 or email support@dixiedetail.com. "
            "Message and data rates may apply. Reply STOP to opt out.",
        )
        self.assertEqual(reply.trigger, Message.Trigger.CUSTOMER)
        with override_settings(TEXTS_MODE="live"):
            outbox.send_due()
        reply.refresh_from_db()
        self.assertEqual(reply.status, Message.Status.SENT)

    def test_help_from_a_number_with_no_consent_is_answered_too(self):
        self.reply("HELP", phone="4235550188")
        with override_settings(TEXTS_MODE="live"):
            outbox.send_due()
        self.assertEqual(Message.objects.get(kind=Message.Kind.HELP_REPLY).status, Message.Status.SENT)

    def test_help_to_a_number_that_replied_stop_is_not_sent(self):
        self.reply("STOP", phone="4235550188")
        self.reply("HELP", phone="4235550188")
        with override_settings(TEXTS_MODE="live"):
            outbox.send_due()
        self.assertEqual(Message.objects.get(kind=Message.Kind.HELP_REPLY).status, Message.Status.BLOCKED)


class CarrierKeywordTests(WebhookTestCase):
    """The carrier's keywords (Quo support, 2026-12-08, decision 0162):
    each counts only as the whole text, any case, spaces around it
    ignored; each is recorded and goes on Alerts; the system replies to
    HELP and START only with that reply's switch on, and never to an
    opt-out keyword."""

    KEYWORDS = {
        "HELP": Message.Kind.HELP,
        "STOP": Message.Kind.OPT_OUT, "STOPALL": Message.Kind.OPT_OUT, "UNSUBSCRIBE": Message.Kind.OPT_OUT,
        "CANCEL": Message.Kind.OPT_OUT, "END": Message.Kind.OPT_OUT, "QUIT": Message.Kind.OPT_OUT,
        "START": Message.Kind.OPT_IN, "UNSTOP": Message.Kind.OPT_IN,
    }
    REPLIES = (Message.Kind.HELP_REPLY, Message.Kind.OPT_IN_REPLY)

    def setUp(self):
        super().setUp()
        self.job = self.unconfirmed()
        self.customer = self.job.customer
        self.owner = control_client("owner-keywords")

    def switches(self, **values):
        TextSchedule.objects.update_or_create(pk=1, defaults=values)

    def replies_queued(self):
        return list(Message.objects.filter(direction=Message.Direction.OUTBOUND, kind__in=self.REPLIES).values_list("kind", flat=True))

    def alerts(self):
        return self.owner.get(reverse("alerts"))

    def detail(self, message):
        return self.owner.get(reverse("alert-text", args=[message.pk]))

    @staticmethod
    def mixed_case(word):
        return "".join(letter.lower() if number % 2 else letter for number, letter in enumerate(word))

    def test_every_keyword_in_mixed_case_and_with_spaces_around_it(self):
        for number, (word, kind) in enumerate(self.KEYWORDS.items()):
            for shown in (word, word.lower(), self.mixed_case(word), f"  {self.mixed_case(word)}\n"):
                with self.subTest(text=shown):
                    self.assertEqual(webhooks.keyword(shown), kind)
            phone = f"42355503{number:02d}"
            self.assertEqual(self.reply(self.mixed_case(word), phone=phone).kind, kind)

    def test_a_longer_text_with_a_keyword_in_it_is_an_ordinary_text(self):
        for number, text in enumerate(["Stop by at 9", "please cancel", "HELP!", "Stop.", "start now", "end of day works",
                                       "I quit", "cancel my appointment", "stop stop"]):
            with self.subTest(text=text):
                message = self.reply(text, phone=f"42355504{number:02d}")
                self.assertEqual(message.kind, Message.Kind.REPLY)
        self.assertFalse(OptOut.objects.exists())
        self.assertEqual(self.replies_queued(), [])
        self.assertTrue(self.customer.has_consent(Consent.Kind.APPOINTMENT))

    def test_an_opt_out_withdraws_consent_with_the_keyword_as_its_source(self):
        before = timezone.now()
        self.reply(" Cancel ")
        latest = self.customer.consents.filter(kind=Consent.Kind.APPOINTMENT).latest("recorded_at")
        self.assertEqual((latest.granted, latest.source, latest.wording), (False, Consent.Source.TEXT_REPLY, "Replied CANCEL"))
        self.assertGreaterEqual(latest.recorded_at, before)
        self.assertEqual(OptOut.objects.get(phone=self.customer.mobile).keyword, "CANCEL")

    def test_an_opt_in_gives_consent_again_with_the_keyword_as_its_source(self):
        self.reply("STOP")
        self.reply("unstop")
        latest = self.customer.consents.filter(kind=Consent.Kind.APPOINTMENT).latest("recorded_at")
        self.assertEqual((latest.granted, latest.source, latest.wording), (True, Consent.Source.TEXT_REPLY, "Replied UNSTOP"))
        self.assertTrue(self.customer.has_consent(Consent.Kind.APPOINTMENT))
        self.assertFalse(OptOut.objects.get(phone=self.customer.mobile).active)

    def test_an_opt_in_with_consent_already_given_adds_nothing(self):
        count = self.customer.consents.count()
        self.reply("START")
        self.assertEqual(self.customer.consents.count(), count)

    def test_the_alerts_item_for_each_kind(self):
        help_text = self.reply("Help", phone="4235550150")
        stop = self.reply("Stop")
        page = self.alerts()
        self.assertContains(page, "<strong>Customer replied HELP</strong>")
        self.assertContains(page, "<strong>Customer replied STOP</strong>")
        self.assertContains(self.detail(help_text), "the carrier sent its standard reply")
        self.assertContains(self.detail(stop), f"Replied STOP · next appointment {formats.short_when(self.job.scheduled_start)}")
        start = self.reply("Start")
        self.assertContains(self.alerts(), "<strong>Customer replied START</strong>")
        self.assertContains(self.detail(start), "Replied START · texts to this number are back on")

    def test_cancels_item_says_they_may_mean_an_appointment_and_shows_the_next_job(self):
        message = self.reply("cancel")
        self.assertContains(self.alerts(), "<strong>Customer texted CANCEL</strong>")
        page = self.detail(message)
        self.assertContains(page, "<h1>Customer texted CANCEL</h1>")
        self.assertContains(page, "They opted out of texts by texting CANCEL and may mean an appointment · "
                                  f"next appointment {formats.short_when(self.job.scheduled_start)}")
        self.assertContains(page, "nothing was canceled")
        self.assertContains(page, reverse("appointment", args=[self.job.pk]))
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, Appointment.Status.BOOKED)

    def test_with_the_switches_off_nothing_is_queued(self):
        """Off by default: the record and the Alerts item still happen."""
        self.assertFalse(TextSchedule.get().help_reply_on)
        self.assertFalse(TextSchedule.get().opt_in_reply_on)
        self.assertEqual(self.reply("HELP").kind, Message.Kind.HELP)
        self.reply("STOP")
        self.assertEqual(self.reply("START").kind, Message.Kind.OPT_IN)
        self.assertEqual(self.replies_queued(), [])
        self.assertTrue(self.customer.has_consent(Consent.Kind.APPOINTMENT))
        page = self.alerts()
        self.assertContains(page, "Customer replied HELP")
        self.assertContains(page, "Customer replied START")

    def test_with_a_switch_on_exactly_one_reply(self):
        self.switches(help_reply_on=True, opt_in_reply_on=True)
        self.reply("HELP")
        self.assertEqual(self.replies_queued(), [Message.Kind.HELP_REPLY])
        self.reply("STOP")
        self.reply("START")
        self.assertEqual(sorted(self.replies_queued()), sorted([Message.Kind.HELP_REPLY, Message.Kind.OPT_IN_REPLY]))
        reply = Message.objects.get(kind=Message.Kind.OPT_IN_REPLY)
        self.assertEqual(reply.trigger, Message.Trigger.CUSTOMER)
        self.assertEqual(reply.body, "Dixie Detail: Texts from us are back on. For help, call or text (423) 380-9120. "
                                     "Message and data rates may apply. Reply STOP to opt out.")
        self.send_queued()
        reply.refresh_from_db()
        self.assertEqual(reply.status, Message.Status.SENT)
        self.assertEqual(len([send for send in self.fake.sends if "back on" in str(send)]), 1)

    def test_each_switch_alone(self):
        self.switches(help_reply_on=False, opt_in_reply_on=True)
        self.reply("HELP")
        self.reply("START")
        self.assertEqual(self.replies_queued(), [Message.Kind.OPT_IN_REPLY])
        Message.objects.filter(direction=Message.Direction.OUTBOUND, kind__in=self.REPLIES).delete()
        self.switches(help_reply_on=True, opt_in_reply_on=False)
        self.reply("HELP")
        self.reply("START")
        self.assertEqual(self.replies_queued(), [Message.Kind.HELP_REPLY])

    def test_nothing_is_ever_queued_after_an_opt_out_keyword(self):
        self.switches(help_reply_on=True, opt_in_reply_on=True)
        Message.objects.filter(direction=Message.Direction.OUTBOUND).delete()
        for number, word in enumerate(["STOP", "stopall", "Unsubscribe", "CANCEL", "end", "Quit"]):
            with self.subTest(word=word):
                self.reply(word, phone=self.customer.mobile if number == 0 else f"42355505{number:02d}")
        self.assertFalse(Message.objects.filter(direction=Message.Direction.OUTBOUND).exists())


class YesTests(WebhookTestCase):
    def test_yes_confirms_the_job_and_sends_the_booking_confirmation(self):
        job = self.unconfirmed()
        message = self.reply("Yes!")
        self.assertEqual((message.kind, message.appointment), (Message.Kind.CONFIRM_REPLY, job))
        job.refresh_from_db()
        self.assertEqual((job.confirmation, job.confirmed_how), (Appointment.Confirmation.CONFIRMED, Appointment.ConfirmedHow.TEXT_REPLY))
        self.assertEqual(job.confirmation_note, "Confirmed by text reply")
        confirmation_text = Message.objects.get(kind=Message.Kind.BOOKING_CONFIRMATION)
        self.assertEqual(confirmation_text.appointment, job)
        self.assertIn("is booked for", confirmation_text.body)
        self.assertTrue(confirmation_text.body.endswith("Reply STOP to stop texts."))
        self.assertEqual(confirmation_text.trigger, Message.Trigger.CUSTOMER)

    @override_settings(TEXTS_QUIET_START="20:00", TEXTS_QUIET_END="08:00", TEXTS_MODE="live")
    def test_a_yes_in_quiet_hours_gets_its_booking_confirmation_at_once(self):
        job = self.unconfirmed()
        Consent.objects.create(customer=job.customer, kind=Consent.Kind.APPOINTMENT, granted=True, phone="4235550142",
                               source=Consent.Source.PHONE)
        self.reply("YES")
        # The YES came in at 11:15 PM, and the worker took the text a minute later.
        late = timezone.localtime(job.scheduled_start).replace(hour=23, minute=15) - datetime.timedelta(days=1)
        Message.objects.filter(kind=Message.Kind.BOOKING_CONFIRMATION).update(created_at=late, due_at=late)
        with mock.patch("django.utils.timezone.now", return_value=late + datetime.timedelta(minutes=1)):
            outbox.send_due(late + datetime.timedelta(minutes=1))
        confirmation_text = Message.objects.get(kind=Message.Kind.BOOKING_CONFIRMATION)
        self.assertEqual((confirmation_text.status, confirmation_text.send_after), (Message.Status.SENT, None))

    def test_each_confirming_word_any_case_punctuation_ignored(self):
        for number, word in enumerate(["y", "Y.", "CONFIRM", "confirm!!", " yes "]):
            with self.subTest(word=word):
                mobile = f"42355503{number:02d}"
                job = self.unconfirmed(day=3 + number, mobile=mobile)
                self.reply(word, phone=mobile)
                job.refresh_from_db()
                self.assertEqual(job.confirmation, Appointment.Confirmation.CONFIRMED)

    def test_two_unconfirmed_jobs_the_soonest_is_confirmed(self):
        SchedulingSettings.objects.filter(pk=1).update(unconfirmed_per_number=5)
        later = self.unconfirmed(day=6)
        sooner = self.unconfirmed(day=4)
        self.reply("YES")
        sooner.refresh_from_db()
        later.refresh_from_db()
        self.assertEqual(sooner.confirmation, Appointment.Confirmation.CONFIRMED)
        self.assertEqual(later.confirmation, Appointment.Confirmation.UNCONFIRMED)
        self.reply("YES")
        later.refresh_from_db()
        self.assertEqual(later.confirmation, Appointment.Confirmation.CONFIRMED)

    def test_a_customer_with_consent_still_confirms_by_yes(self):
        job = self.unconfirmed()
        self.assertTrue(job.customer.has_consent(Consent.Kind.APPOINTMENT))
        self.assertEqual(self.reply("YES").kind, Message.Kind.CONFIRM_REPLY)
        job.refresh_from_db()
        self.assertEqual(job.confirmation, Appointment.Confirmation.CONFIRMED)
        self.assertFalse(Message.objects.filter(kind=Message.Kind.CONSENT_YES).exists())

    def test_yes_without_text_consent_confirms_nothing_and_goes_on_alerts(self):
        """The app never texted them, so the YES most likely answers the
        consent question texted by hand (decision 0165)."""
        from control.consent_views import input_value
        from notifications import notify

        job = self.unconfirmed()
        Consent.objects.filter(customer=job.customer).delete()
        message = self.reply("Yes")
        self.assertEqual(message.kind, Message.Kind.CONSENT_YES)
        self.assertIsNone(message.handled_at)
        job.refresh_from_db()
        self.assertEqual(job.confirmation, Appointment.Confirmation.UNCONFIRMED)
        self.assertFalse(Message.objects.filter(kind=Message.Kind.BOOKING_CONFIRMATION).exists())
        self.assertFalse(job.customer.consents.exists())

        # On Alerts, for everyone, and pushed.
        owner = control_client("owner-yes")
        page = owner.get(reverse("alerts"))
        self.assertContains(page, "Replied YES, no text consent on file")
        record = (f'{reverse("customer-consent", args=[job.customer.pk])}?method=text_yes&amp;'
                  f'agreed_at={input_value(message.created_at).replace(":", "%3A")}&amp;reply={message.pk}')
        self.assertContains(page, record)
        self.assertContains(owner.get(reverse("alert-text", args=[message.pk])), record)
        self.assertIn(f"consent_yes:{message.pk}", notify.events(timezone.now()))

        # The button's screen comes filled in; Save records it and takes the alert off.
        form = owner.get(reverse("customer-consent", args=[job.customer.pk]),
                         {"method": "text_yes", "agreed_at": input_value(message.created_at), "reply": message.pk})
        self.assertContains(form, 'value="text_yes" required checked')
        self.assertContains(form, f'value="{input_value(message.created_at)}"')
        owner.post(reverse("customer-consent", args=[job.customer.pk]), {
            "answer": "yes", "method": "text_yes", "agreed_at": input_value(message.created_at), "reply": message.pk,
        })
        consent = job.customer.consents.get()
        self.assertEqual((consent.granted, consent.source), (True, Consent.Source.TEXT_YES))
        self.assertEqual(input_value(consent.agreed_at), input_value(message.created_at))
        message.refresh_from_db()
        self.assertIsNotNone(message.handled_at)
        self.assertNotContains(owner.get(reverse("alerts")), "Replied YES, no text consent on file")

    def test_yes_with_no_job_to_confirm_goes_on_alerts(self):
        message = self.reply("YES", phone="4235550166")
        self.assertEqual(message.kind, Message.Kind.REPLY)
        self.assertIsNone(message.handled_at)
        self.assertFalse(Message.objects.filter(kind=Message.Kind.BOOKING_CONFIRMATION).exists())

    def test_yes_in_a_sentence_confirms_nothing(self):
        job = self.unconfirmed()
        self.assertEqual(self.reply("Yes but can we do 9?").kind, Message.Kind.REPLY)
        job.refresh_from_db()
        self.assertEqual(job.confirmation, Appointment.Confirmation.UNCONFIRMED)


class FreeTextTests(WebhookTestCase):
    def control(self):
        """Someone with SMS text notifications on, who sees customers'
        texts on Alerts (decision 0148)."""
        from notifications.models import Preference

        client = control_client("owner-reply")
        Preference.objects.create(user=client.session_user, texts=True)
        return client

    def test_free_text_goes_on_alerts_with_the_quo_link_and_no_answer(self):
        job = self.unconfirmed()
        message = self.reply("Can you come at 9 instead?")
        client = self.control()
        self.assertContains(client.get(reverse("alerts")), "<strong>Customer replied</strong>")
        page = client.get(reverse("alert-text", args=[message.pk]))
        self.assertContains(page, "Jordan Sample")
        self.assertContains(page, "Can you come at 9 instead?")
        self.assertContains(page, 'href="https://my.quo.com/inbox/PNfake0001/c/CNfake0001"')
        # The system never answers free text.
        self.assertEqual(Message.objects.filter(direction=Message.Direction.OUTBOUND).exclude(kind=Message.Kind.CONFIRMATION_REQUEST).count(), 0)
        job.refresh_from_db()
        self.assertEqual(job.confirmation, Appointment.Confirmation.UNCONFIRMED)

    def test_done_takes_it_off_alerts(self):
        message = self.reply("Running late?", phone="4235550155")
        client = self.control()
        self.assertContains(client.get(reverse("alerts")), "(423) 555-0155 ·")
        client.post(reverse("message-handled", args=[message.pk]))
        self.assertNotContains(client.get(reverse("alerts")), "Customer replied")

