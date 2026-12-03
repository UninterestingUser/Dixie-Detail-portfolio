"""The outbox (decision 0133): the checks before a text goes (mode,
consent, STOP, still wanted, duplicates, quiet hours), sending through a
fake Quo, its retries, a lost answer that is never sent twice, failures,
Resend, and a text stuck in the queue. Every number and text is made up."""

import datetime
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from appointments import booking, confirmation
from appointments.models import Appointment
from control.fixtures import JobsTestCase, local, open_day
from customers.models import Consent

from . import booking_texts, outbox, placeholders, quo, sms, templates
from .models import Message, OptOut
from .testing import FakeQuo

LIVE = override_settings(TEXTS_MODE="live")
# The real transport, before any test replaces it with the fake.
REAL_TRANSPORT = quo.transport


class OutboxTestCase(JobsTestCase):
    def setUp(self):
        super().setUp()
        self.fake = FakeQuo()
        patch = self.fake.patch()
        patch.start()
        self.addCleanup(patch.stop)
        self.day = open_day(10)
        self.job = booking.book(
            self.customer, self.vehicle, local(self.day), booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1),
            address=self.address,
        )
        # A weekday at noon Eastern: outside quiet hours.
        self.noon = local(self.day - datetime.timedelta(days=3), 12)

    def consent(self, granted=True, customer=None, when=None):
        customer = customer or self.customer
        return Consent.objects.create(
            customer=customer, kind=Consent.Kind.APPOINTMENT, granted=granted, phone=customer.mobile,
            source=Consent.Source.PHONE, recorded_at=when or timezone.now(),
        )

    def queue(self, kind=Message.Kind.BOOKING_CONFIRMATION, at=None, trigger=Message.Trigger.STAFF, **options):
        with mock.patch("django.utils.timezone.now", return_value=at or self.noon):
            return outbox.queue(kind, customer=self.customer, appointment=self.job, trigger=trigger, **options)

    def run_worker(self, at=None):
        with mock.patch("django.utils.timezone.now", return_value=at or self.noon):
            return outbox.send_due(at or self.noon)

    def fresh(self, message):
        message.refresh_from_db()
        return message


@LIVE
class SendingTests(OutboxTestCase):
    def test_a_text_that_passes_is_sent_from_the_business_number(self):
        self.consent()
        message = self.queue()
        report = self.run_worker()
        self.assertEqual(report.sent, 1)
        message = self.fresh(message)
        self.assertEqual((message.status, message.provider_message_id), (Message.Status.SENT, "ACfake0001"))
        self.assertEqual(message.sent_at, self.noon)
        [(method, path, params, body)] = self.fake.sends
        self.assertEqual(body, {"from": "PNfake0001", "to": ["+14235550101"], "content": message.body})
        # The from number's Quo ID was looked up by the 10 digits in QUO_FROM_NUMBER.
        self.assertIn(("GET", "/phone-numbers", {"phoneNumber": "+14235550100"}, None), self.fake.calls)

    def test_the_booking_confirmation_gives_the_details(self):
        self.consent()
        message = self.queue()
        start = timezone.localtime(self.job.scheduled_start)
        self.assertEqual(
            message.body,
            f"Dixie Detail: Your Full Detail is booked for {placeholders.date(start)}, arriving at 8:00 AM, at 100 Sample Rd. "
            f"Estimate ${self.job.total_before_tax:,.2f}. Reply here with questions. Reply STOP to stop texts.",
        )

    def test_without_the_key_a_text_waits_in_the_queue(self):
        self.consent()
        message = self.queue()
        with override_settings(QUO_API_KEY=""):
            self.run_worker()
        self.assertEqual(self.fresh(message).status, Message.Status.QUEUED)
        self.assertEqual(self.fake.sends, [])

    def test_a_rate_limit_is_retried_at_once_then_later(self):
        self.consent()
        message = self.queue()
        for _ in range(3):
            self.fake.answer(429, {"title": "Too Many Requests"})
        with mock.patch("messaging.quo.time.sleep") as slept:
            self.run_worker()
        self.assertEqual(len(slept.call_args_list), 2)
        message = self.fresh(message)
        self.assertEqual((message.status, message.attempts, message.unsure), (Message.Status.QUEUED, 1, False))
        self.assertEqual(message.send_after, self.noon + datetime.timedelta(seconds=30))
        # Not due yet: nothing is tried.
        self.run_worker(self.noon + datetime.timedelta(seconds=10))
        self.assertEqual(len(self.fake.sends), 3)
        self.run_worker(self.noon + datetime.timedelta(seconds=31))
        self.assertEqual(self.fresh(message).status, Message.Status.SENT)

    def test_a_lost_answer_is_never_sent_twice(self):
        """Quo took the text but the answer was lost: the next try finds it
        in Quo and records it as sent, without sending again."""
        self.consent()
        message = self.queue()
        self.fake.lose()
        self.run_worker()
        message = self.fresh(message)
        self.assertEqual((message.status, message.unsure), (Message.Status.QUEUED, True))
        self.run_worker(self.noon + datetime.timedelta(minutes=1))
        message = self.fresh(message)
        self.assertEqual((message.status, message.provider_message_id), (Message.Status.SENT, "ACfake0001"))
        self.assertEqual(len(self.fake.sends), 1)
        self.assertEqual(len(self.fake.sent), 1)

    def test_a_server_error_that_sent_nothing_is_sent_on_the_next_try(self):
        self.consent()
        message = self.queue()
        self.fake.answer(500, {"title": "Internal Server Error"})
        self.run_worker()
        self.assertTrue(self.fresh(message).unsure)
        self.run_worker(self.noon + datetime.timedelta(minutes=1))
        message = self.fresh(message)
        self.assertEqual((message.status, message.attempts), (Message.Status.SENT, 2))
        self.assertEqual(len(self.fake.sent), 1)

    def test_a_worker_stopped_mid_send_asks_quo_first(self):
        """The attempt is recorded before the call, so a text whose worker
        stopped mid-call is checked in Quo before it is sent again."""
        self.consent()
        message = self.queue()
        self.fake.record({"to": ["+14235550101"], "from": "PNfake0001", "content": message.body})
        Message.objects.filter(pk=message.pk).update(unsure=True, attempts=1, last_attempt_at=self.noon)
        self.run_worker(self.noon + datetime.timedelta(minutes=3))
        self.assertEqual(self.fresh(message).status, Message.Status.SENT)
        self.assertEqual(self.fake.sends, [])

    def test_quo_down_for_long_fails_the_text(self):
        self.consent()
        message = self.queue()
        Message.objects.filter(pk=message.pk).update(attempts=outbox.MAX_ATTEMPTS - 1)
        self.fake.answer(503, {"title": "Service Unavailable"})
        self.run_worker()
        message = self.fresh(message)
        self.assertEqual(message.status, Message.Status.FAILED)
        self.assertIn("It may have gone", message.reason)

    def test_a_refusal_fails_with_quos_reason(self):
        self.consent()
        message = self.queue()
        self.fake.answer(403, {"title": "A2P 10DLC registration not approved"})
        self.run_worker()
        message = self.fresh(message)
        self.assertEqual((message.status, message.reason), (Message.Status.FAILED, "Quo refused it: A2P 10DLC registration not approved."))
        self.assertEqual(len(self.fake.sends), 1)

    def test_a_number_opted_out_with_quo_is_blocked_and_remembered(self):
        self.consent()
        message = self.queue()
        self.fake.answer(400, {"title": "User Opted Out", "message": "User has opted out of receiving messages"})
        self.run_worker()
        self.assertEqual(self.fresh(message).status, Message.Status.BLOCKED)
        self.assertTrue(OptOut.objects.get(phone="4235550101").active)

    def test_the_body_never_reaches_the_log(self):
        self.consent()
        message = self.queue()
        self.fake.answer(403, {"title": "Forbidden"})
        with self.assertLogs("messaging", level="INFO") as logs:
            self.run_worker()
        for line in logs.output:
            self.assertNotIn(message.body, line)
            self.assertNotIn("4235550101", line)


class ModeTests(OutboxTestCase):
    def setUp(self):
        super().setUp()
        self.consent()

    @override_settings(TEXTS_MODE="off")
    def test_off_sends_nothing(self):
        message = self.queue()
        self.run_worker()
        message = self.fresh(message)
        self.assertEqual((message.status, message.reason), (Message.Status.BLOCKED, "Texts are off (TEXTS_MODE is off)."))
        self.assertEqual(self.fake.sends, [])

    def test_test_mode_is_the_default_and_sends_only_to_test_numbers(self):
        self.assertEqual(outbox.settings.TEXTS_MODE, "test")
        message = self.queue()
        self.run_worker()
        self.assertEqual(self.fresh(message).reason, "Test mode: only numbers on the test list get texts.")
        with override_settings(TEST_PHONE_NUMBERS=["4235550101"]):
            other = self.queue(Message.Kind.CHANGE_NOTICE)
            self.run_worker()
        self.assertEqual(self.fresh(other).status, Message.Status.SENT)

    def test_the_banner_shows_whenever_the_mode_is_not_live(self):
        for mode, words in (("test", "Texts are in test mode."), ("off", "Texts are off.")):
            with self.subTest(mode=mode), override_settings(TEXTS_MODE=mode):
                self.assertContains(self.client.get(reverse("customers")), words)
        with LIVE:
            self.assertNotContains(self.client.get(reverse("customers")), "texts-mode")

    def test_the_settings_screen_shows_mode_quiet_hours_and_the_from_number(self):
        page = self.client.get(reverse("texts-settings"))
        self.assertContains(page, '<span class="badge state-off">Test</span>')
        self.assertContains(page, "8:00 PM to 8:00 AM")
        self.assertContains(page, "(423) 555-0100")
        self.assertContains(page, "(423) 555-0199")

    def test_a_mode_that_isnt_known_stops_the_app(self):
        import importlib

        from dixie import settings_base

        with mock.patch.dict("os.environ", {"TEXTS_MODE": "loud"}), self.assertRaisesMessage(ValueError, "TEXTS_MODE must be"):
            importlib.reload(settings_base)
        importlib.reload(settings_base)


@LIVE
class ConsentTests(OutboxTestCase):
    def test_no_consent_recorded_blocks(self):
        message = self.queue()
        self.run_worker()
        self.assertEqual(self.fresh(message).reason, "No appointment-text consent recorded.")

    def test_withdrawn_consent_blocks(self):
        self.consent(when=self.noon - datetime.timedelta(days=5))
        self.consent(granted=False, when=self.noon - datetime.timedelta(days=1))
        message = self.queue()
        self.run_worker()
        self.assertTrue(self.fresh(message).reason.startswith("Appointment-text consent withdrawn on"))

    def test_a_number_that_replied_stop_gets_nothing(self):
        self.consent()
        OptOut.objects.create(phone="4235550101", keyword="STOP", changed_at=self.noon)
        message = self.queue()
        self.run_worker()
        self.assertTrue(self.fresh(message).reason.startswith("The number replied STOP on"))

    def test_follow_up_consent_alone_is_not_enough(self):
        Consent.objects.create(customer=self.customer, kind=Consent.Kind.FOLLOW_UP, granted=True, phone="4235550101", source=Consent.Source.PHONE)
        message = self.queue()
        self.run_worker()
        self.assertEqual(self.fresh(message).status, Message.Status.BLOCKED)


@LIVE
class QuietHoursTests(OutboxTestCase):
    def setUp(self):
        super().setUp()
        self.consent()
        self.evening = local(self.day - datetime.timedelta(days=3), 21, 30)
        self.morning = local(self.day - datetime.timedelta(days=2), 8)

    def test_a_scheduled_text_waits_for_8_am(self):
        message = self.queue(at=self.evening)
        self.assertEqual((message.due_at, message.send_after), (self.morning, self.morning))
        self.run_worker(self.evening + datetime.timedelta(minutes=1))
        self.run_worker(self.morning - datetime.timedelta(minutes=1))
        self.assertEqual(self.fake.sends, [])
        self.run_worker(self.morning)
        self.assertEqual(self.fresh(message).status, Message.Status.SENT)

    def test_a_text_queued_before_quiet_hours_but_sent_after_waits(self):
        message = self.queue(at=local(self.day - datetime.timedelta(days=3), 19, 59))
        self.run_worker(local(self.day - datetime.timedelta(days=3), 20, 0))
        message = self.fresh(message)
        self.assertEqual((message.status, message.send_after), (Message.Status.QUEUED, self.morning))

    def test_a_website_booking_confirmation_goes_at_once_in_quiet_hours(self):
        message = self.queue(at=self.evening, trigger=Message.Trigger.CUSTOMER)
        self.assertEqual((message.due_at, message.send_after), (self.evening, None))
        self.run_worker(self.evening)
        self.assertEqual(self.fresh(message).status, Message.Status.SENT)

    def test_a_confirmation_request_goes_at_once_in_quiet_hours(self):
        Appointment.objects.filter(pk=self.job.pk).update(**confirmation.unconfirmed_fields(text_consent=True))
        self.job.refresh_from_db()
        message = self.queue(Message.Kind.CONFIRMATION_REQUEST, at=self.evening, trigger=Message.Trigger.CUSTOMER)
        self.run_worker(self.evening)
        self.assertEqual(self.fresh(message).status, Message.Status.SENT)

    def test_the_same_text_from_the_control_app_waits(self):
        message = self.queue(at=self.evening, trigger=Message.Trigger.STAFF)
        self.assertEqual(message.send_after, self.morning)
        self.run_worker(self.evening)
        self.assertEqual(self.fresh(message).status, Message.Status.QUEUED)
        self.run_worker(self.morning)
        self.assertEqual(self.fresh(message).status, Message.Status.SENT)

    def test_a_scheduler_text_waits_whatever_its_template(self):
        message = self.queue(at=self.evening, trigger=Message.Trigger.SCHEDULER)
        self.assertEqual(message.send_after, self.morning)

    def test_a_change_notice_waits_even_when_the_customer_caused_it(self):
        message = self.queue(Message.Kind.CHANGE_NOTICE, at=self.evening, trigger=Message.Trigger.CUSTOMER)
        self.assertEqual(message.send_after, self.morning)

    def test_a_customer_caused_text_not_sent_right_then_waits(self):
        message = self.queue(at=self.evening, trigger=Message.Trigger.CUSTOMER)
        Message.objects.filter(pk=message.pk).update(created_at=self.evening)
        # The worker was down: an hour and more later it is no longer "right then".
        late = self.evening + outbox.CUSTOMER_MOMENT + datetime.timedelta(minutes=1)
        self.run_worker(late)
        message = self.fresh(message)
        self.assertEqual((message.status, message.send_after), (Message.Status.QUEUED, self.morning))

    def test_resend_in_quiet_hours_waits_for_a_text_staff_cause(self):
        message = self.queue(trigger=Message.Trigger.CUSTOMER)
        Message.objects.filter(pk=message.pk).update(status=Message.Status.FAILED)
        with mock.patch("django.utils.timezone.now", return_value=self.evening):
            again = outbox.resend(self.fresh(message))
        self.assertEqual(again.trigger, Message.Trigger.STAFF)
        self.run_worker(self.evening)
        again = self.fresh(again)
        self.assertEqual((again.status, again.send_after), (Message.Status.QUEUED, self.morning))

    def test_the_job_shows_what_caused_each_text(self):
        self.queue(trigger=Message.Trigger.CUSTOMER)
        self.queue(Message.Kind.CHANGE_NOTICE, trigger=Message.Trigger.STAFF)
        page = self.client.get(reverse("appointment", args=[self.job.pk]))
        self.assertContains(page, "Caused by: the customer, right then")
        self.assertContains(page, "Caused by: someone in the control app")

    def test_early_morning_is_quiet_too(self):
        self.assertTrue(outbox.in_quiet_hours(local(self.day, 7, 59)))
        self.assertFalse(outbox.in_quiet_hours(local(self.day, 8, 0)))
        self.assertTrue(outbox.in_quiet_hours(local(self.day, 20, 0)))
        self.assertFalse(outbox.in_quiet_hours(local(self.day, 19, 59)))

    @override_settings(TEXTS_QUIET_START="21:00", TEXTS_QUIET_END="07:30")
    def test_the_hours_are_settings(self):
        self.assertFalse(outbox.in_quiet_hours(local(self.day, 20, 30)))
        self.assertEqual(outbox.quiet_hours_end(local(self.day, 22)), local(self.day + datetime.timedelta(days=1), 7, 30))


@LIVE
class StillWantedAndDuplicateTests(OutboxTestCase):
    def setUp(self):
        super().setUp()
        self.consent()

    def test_the_same_text_for_the_same_job_goes_once(self):
        first = self.queue()
        self.run_worker()
        second = self.queue()
        self.run_worker()
        self.assertEqual(self.fresh(first).status, Message.Status.SENT)
        second = self.fresh(second)
        self.assertEqual((second.status, second.reason), (Message.Status.BLOCKED, "Already sent with the same details."))
        self.assertEqual(len(self.fake.sends), 1)

    def test_two_queued_at_once_go_once(self):
        first, second = self.queue(), self.queue()
        self.run_worker()
        self.assertEqual([self.fresh(first).status, self.fresh(second).status], [Message.Status.SENT, Message.Status.BLOCKED])

    def test_changed_details_go_again(self):
        self.queue(Message.Kind.CHANGE_NOTICE)
        self.run_worker()
        self.job.scheduled_start = local(self.day, 9)
        self.job.save()
        again = self.queue(Message.Kind.CHANGE_NOTICE)
        self.run_worker()
        self.assertEqual(self.fresh(again).status, Message.Status.SENT)

    def test_a_canceled_jobs_booking_texts_are_not_sent(self):
        message = self.queue()
        booking.cancel(self.job, Appointment.CanceledBy.CUSTOMER, self.owner_user)
        self.run_worker()
        self.assertEqual(self.fresh(message).reason, "The job is canceled.")

    def test_a_confirmation_request_for_a_confirmed_job_is_not_sent(self):
        Appointment.objects.filter(pk=self.job.pk).update(**confirmation.unconfirmed_fields(True))
        self.job.refresh_from_db()
        message = self.queue(Message.Kind.CONFIRMATION_REQUEST)
        confirmation.confirm(self.job, Appointment.ConfirmedHow.MANAGER, self.owner_user)
        self.run_worker()
        self.assertEqual(self.fresh(message).reason, "The job is no longer waiting to be confirmed.")

    def test_a_job_removed_as_created_by_mistake_stops_its_texts(self):
        message = self.queue()
        booking.remove(self.job)
        message = self.fresh(message)
        self.assertEqual((message.status, message.appointment), (Message.Status.BLOCKED, None))
        self.assertEqual(message.reason, "The job was removed as created by mistake.")


@LIVE
class ConfirmationRequestTests(OutboxTestCase):
    """A confirmation request that can't reach the customer puts the job on
    "needs you" at once, to call (finding H1)."""

    def setUp(self):
        super().setUp()
        Appointment.objects.filter(pk=self.job.pk).update(**confirmation.unconfirmed_fields(True))
        self.job.refresh_from_db()

    def needs_you(self):
        return self.client.get(reverse("alerts"))

    def test_waiting_for_a_reply_is_not_on_needs_you(self):
        self.consent()
        self.queue(Message.Kind.CONFIRMATION_REQUEST)
        self.run_worker()
        self.assertNotContains(self.needs_you(), "Call to confirm")

    def test_a_refused_request_puts_the_job_on_needs_you(self):
        self.consent()
        self.queue(Message.Kind.CONFIRMATION_REQUEST)
        self.fake.answer(400, {"title": "Invalid to"})
        self.run_worker()
        self.job.refresh_from_db()
        self.assertEqual(self.job.unconfirmed_reason, Appointment.UnconfirmedReason.CALL)
        page = self.needs_you()
        self.assertContains(page, "Call to confirm: Pat Example")
        self.assertContains(page, "the confirmation text couldn&#x27;t be sent or delivered")

    def test_a_request_test_mode_holds_back_goes_on_needs_you(self):
        self.consent()
        self.queue(Message.Kind.CONFIRMATION_REQUEST)
        with override_settings(TEXTS_MODE="test"):
            self.run_worker()
        self.job.refresh_from_db()
        self.assertEqual(self.job.unconfirmed_reason, Appointment.UnconfirmedReason.CALL)
        self.assertTrue(self.job.history.filter(history_change_reason__startswith="The confirmation text couldn't be sent").exists())


@LIVE
class ResendAndStuckTests(OutboxTestCase):
    def test_resend_queues_a_failed_text_again(self):
        self.consent()
        message = self.queue()
        self.fake.answer(500, {})
        Message.objects.filter(pk=message.pk).update(attempts=outbox.MAX_ATTEMPTS - 1)
        self.run_worker()
        self.assertEqual(self.fresh(message).status, Message.Status.FAILED)
        page = self.client.get(reverse("appointment", args=[self.job.pk]))
        self.assertContains(page, "Resend")
        self.assertContains(page, message.body)
        self.client.post(reverse("message-resend", args=[message.pk]))
        again = Message.objects.get(resent_from=message)
        self.assertEqual((again.status, again.trigger, again.body), (Message.Status.QUEUED, Message.Trigger.STAFF, message.body))
        self.run_worker()
        self.assertEqual(self.fresh(again).status, Message.Status.SENT)

    def test_a_sent_text_cant_be_resent(self):
        self.consent()
        message = self.queue()
        self.run_worker()
        self.assertNotContains(self.client.get(reverse("appointment", args=[self.job.pk])), "Resend")
        with self.assertRaises(ValueError):
            outbox.resend(self.fresh(message))

    def test_a_text_queued_more_than_30_minutes_goes_on_needs_you(self):
        self.consent()
        message = self.queue()
        with mock.patch("django.utils.timezone.now", return_value=self.noon + datetime.timedelta(minutes=29)):
            self.assertNotContains(self.client.get(reverse("alerts")), "Text not sent yet")
        with mock.patch("django.utils.timezone.now", return_value=self.noon + datetime.timedelta(minutes=31)):
            self.assertContains(self.client.get(reverse("alerts")), "Text not sent yet: Pat Example")
        Message.objects.filter(pk=message.pk).update(status=Message.Status.SENT)
        with mock.patch("django.utils.timezone.now", return_value=self.noon + datetime.timedelta(minutes=31)):
            self.assertNotContains(self.client.get(reverse("alerts")), "Text not sent yet")

    def test_time_waiting_out_quiet_hours_doesnt_count(self):
        self.consent()
        evening = local(self.day - datetime.timedelta(days=3), 21)
        self.queue(at=evening)
        self.assertEqual(outbox.stuck(evening + datetime.timedelta(hours=10)).count(), 0)
        self.assertEqual(outbox.stuck(local(self.day - datetime.timedelta(days=2), 8, 31)).count(), 1)


class QuoClientTests(OutboxTestCase):
    def test_every_call_names_the_api_version_and_the_key_with_a_short_timeout(self):
        seen = {}

        class Answer:
            status = 202

            def read(self):
                return b'{"data": {"id": "ACfake9999"}}'

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def opened(request, timeout):
            seen.update(url=request.full_url, headers=dict(request.header_items()), timeout=timeout, data=request.data)
            return Answer()

        with mock.patch("messaging.quo.urlopen", side_effect=opened):
            status, answer = REAL_TRANSPORT("POST", "/messages", body={"from": "PNfake0001", "to": ["+14235550101"], "content": "Dixie Detail: Hi"})
        self.assertEqual((status, answer["data"]["id"]), (202, "ACfake9999"))
        self.assertEqual(seen["url"], "https://api.quo.com/messages")
        self.assertEqual(seen["headers"]["Quo-api-version"], "2026-03-30")
        self.assertEqual(seen["headers"]["Authorization"], "made-up-quo-api-key-for-tests")
        self.assertEqual(seen["timeout"], 10)

    def test_no_answer_is_a_lost_call(self):
        with mock.patch("messaging.quo.urlopen", side_effect=TimeoutError()), self.assertRaises(quo.QuoError) as raised:
            REAL_TRANSPORT("POST", "/messages", body={})
        self.assertTrue(raised.exception.lost)


@LIVE
class PlainAtQueueTests(OutboxTestCase):
    """Just before a text is queued, curly quotes, apostrophes and dashes in
    the whole message become plain; letters never change; its parts and
    encoding are recorded; and length never blocks or shortens it (decision
    0134)."""

    def setUp(self):
        super().setUp()
        self.consent()

    def street(self, line1):
        self.address.line1 = line1
        self.address.save()
        self.job.refresh_from_db()

    def test_a_curly_apostrophe_in_a_filled_in_detail_is_made_plain(self):
        self.street("12 O’Brien Rd – Unit B".replace(" ", " "))
        message = self.queue()
        self.assertIn("at 12 O'Brien Rd - Unit B.", message.body)
        self.assertEqual((message.encoding, message.parts), ("GSM-7", 2))

    def test_curly_characters_in_the_wording_are_made_plain_too(self):
        from .models import MessageTemplate

        MessageTemplate.objects.filter(key="booking_confirmation").update(
            text="Dixie Detail: We’re set — “{service}” on {date}, {time}, {street}. Estimate {price}. Reply STOP to stop texts.")
        message = self.queue()
        self.assertTrue(message.body.startswith('Dixie Detail: We\'re set - "Full Detail" on'))
        self.assertEqual(message.encoding, "GSM-7")

    def test_accented_gsm_letters_stay(self):
        self.street("5 Peñasco Café Way")
        message = self.queue()
        self.assertIn("5 Peñasco Café Way", message.body)
        self.assertEqual(message.encoding, "GSM-7")

    def test_a_name_outside_gsm_7_stays_as_written_and_goes_as_ucs_2(self):
        self.street("7 Łódź Ave")
        message = self.queue()
        self.assertIn("7 Łódź Ave", message.body)
        self.assertEqual(message.encoding, "UCS-2")
        self.assertEqual(message.parts, sms.parts(message.body).count)
        self.assertGreater(message.parts, 2)
        self.run_worker()
        self.assertEqual(self.fake.sends[0][3]["content"], message.body)

    def test_a_long_real_text_is_sent_whole(self):
        self.street("1 " + "Very Long Example Mountain Road Extension " * 4)
        message = self.queue()
        self.assertEqual(message.parts, 3)
        self.run_worker()
        message = self.fresh(message)
        self.assertEqual(message.status, Message.Status.SENT)
        self.assertEqual(self.fake.sends[0][3]["content"], message.body)
        self.assertIn("Reply STOP to stop texts.", self.fake.sends[0][3]["content"])

    def test_the_job_page_shows_each_texts_parts_and_encoding(self):
        self.queue()
        self.street("7 Łódź Ave")
        self.queue(Message.Kind.CHANGE_NOTICE)
        page = self.client.get(reverse("appointment", args=[self.job.pk]))
        self.assertContains(page, "2 parts, GSM-7")
        self.assertContains(page, "parts, UCS-2: a character outside the standard text alphabet")

    def test_resend_records_the_parts_again(self):
        message = self.queue()
        Message.objects.filter(pk=message.pk).update(status=Message.Status.FAILED, body="Dixie Detail: It’s booked. Reply STOP to stop texts.", parts=None, encoding="")
        again = outbox.resend(self.fresh(message))
        self.assertEqual((again.body, again.parts, again.encoding), ("Dixie Detail: It's booked. Reply STOP to stop texts.", 1, "GSM-7"))
