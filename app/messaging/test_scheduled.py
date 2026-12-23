"""The scheduled texts (decision 0136): the evening-before reminder with its
preparation notes, and the review request after a completed job. Their
timing, quiet hours, the 90 days, unconfirmed, rescheduled and canceled
jobs, the switches, and running the scheduler twice. Every name, number
and text is made up."""

import datetime
from decimal import Decimal
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment, AppointmentLine
from control.fixtures import TailnetClient, local
from core import formats
from pricebook.models import Service
from publicapi.testing import PublicClient

from . import placeholders, scheduled, templates
from .models import Message, PreparationNote, TextSchedule
from .test_outbox import LIVE, OutboxTestCase
from .testing import post_webhook, received

REVIEW_URL = "https://g.page/r/CZe2__zuD68oEBM/review"
# The advance reminder's settings as the Texts screen posts them, at their defaults.
ADVANCE_FIELDS = {"advance_on": "on", "advance_days_before": "5", "advance_min_lead_days": "14"}


def at(moment):
    return mock.patch("django.utils.timezone.now", return_value=moment)


class ScheduledTestCase(OutboxTestCase):
    def setUp(self):
        super().setUp()
        self.evening = local(self.day - datetime.timedelta(days=1), 17)

    def run_scheduler(self, moment):
        with at(moment):
            return scheduled.run(moment)

    def texts(self, kind, job=None):
        return list(Message.objects.filter(kind=kind, appointment=job or self.job).order_by("pk"))

    def reminders(self, job=None):
        return self.texts(Message.Kind.REMINDER, job)

    def reviews(self, job=None):
        return self.texts(Message.Kind.REVIEW_REQUEST, job)

    def move(self, job, start, moment):
        with at(moment):
            job.scheduled_start = start
            job.save()

    def complete(self, job, moment):
        with at(moment):
            booking.set_status(job, Appointment.Status.COMPLETED)


@LIVE
class ReminderTests(ScheduledTestCase):
    def test_none_before_the_reminder_time_then_one_at_it(self):
        self.consent()
        self.run_scheduler(self.evening - datetime.timedelta(minutes=1))
        self.assertEqual(self.reminders(), [])
        self.run_scheduler(self.evening)
        [reminder] = self.reminders()
        start = timezone.localtime(self.job.scheduled_start)
        self.assertEqual(
            reminder.body,
            f"Dixie Detail: Reminder: your Full Detail is tomorrow, {placeholders.date(start)}, arriving at 8:00 AM, "
            "at 100 Sample Rd. Full Detail prep note: replace this in the control app. Reply STOP to stop texts.",
        )
        self.run_worker(self.evening + datetime.timedelta(minutes=1))
        self.assertEqual(self.fresh(reminder).status, Message.Status.SENT)

    def test_running_the_scheduler_twice_queues_one(self):
        self.consent()
        self.run_scheduler(self.evening)
        self.run_scheduler(self.evening)
        self.run_scheduler(self.evening + datetime.timedelta(minutes=5))
        self.assertEqual(len(self.reminders()), 1)

    def test_two_schedulers_at_once_queue_one(self):
        # queue_once doesn't look first, like a second scheduler that looked
        # before the first had saved: the unique schedule key stops it.
        with at(self.evening):
            first = scheduled.queue_once(kind=Message.Kind.REMINDER, customer=self.customer, appointment=self.job,
                                         details=scheduled.reminder_details(self.job), schedule_key=scheduled.reminder_key(self.job))
            second = scheduled.queue_once(kind=Message.Kind.REMINDER, customer=self.customer, appointment=self.job,
                                          details=scheduled.reminder_details(self.job), schedule_key=scheduled.reminder_key(self.job))
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertEqual(len(self.reminders()), 1)

    def test_a_job_booked_after_the_reminder_time_gets_none(self):
        self.consent()
        with at(self.evening + datetime.timedelta(minutes=30)):
            late = booking.book(self.customer, self.vehicle, local(self.day, 13),
                                booking.JobInputs(self.monthly, self.crossover, self.two_rows), address=self.address)
        self.run_scheduler(self.evening + datetime.timedelta(minutes=35))
        self.assertEqual(self.reminders(late), [])
        self.assertEqual(len(self.reminders()), 1)

    def test_a_rescheduled_job_gets_its_reminder_the_evening_before_its_new_date(self):
        self.consent()
        new_day = self.day + datetime.timedelta(days=3)
        if new_day.weekday() == 6:
            new_day += datetime.timedelta(days=1)
        self.move(self.job, local(new_day, 10), self.evening - datetime.timedelta(days=2))
        self.run_scheduler(self.evening)
        self.assertEqual(self.reminders(), [])
        self.run_scheduler(local(new_day - datetime.timedelta(days=1), 17))
        [reminder] = self.reminders()
        self.assertIn("arriving at 10:00 AM", reminder.body)

    def test_a_reminder_queued_for_the_old_time_isnt_sent(self):
        self.consent()
        self.run_scheduler(self.evening)
        self.move(self.job, local(self.day, 13), self.evening + datetime.timedelta(seconds=30))
        self.run_worker(self.evening + datetime.timedelta(minutes=1))
        [reminder] = self.reminders()
        self.assertEqual(reminder.status, Message.Status.BLOCKED)
        self.assertEqual(reminder.reason, "The job was moved after this reminder was queued.")
        # Moved after that evening's reminder time: no new reminder.
        self.run_scheduler(self.evening + datetime.timedelta(minutes=5))
        self.assertEqual(len(self.reminders()), 1)

    def test_a_canceled_job_gets_none_and_a_queued_one_isnt_sent(self):
        self.consent()
        self.run_scheduler(self.evening)
        with at(self.evening):
            booking.cancel(self.job, Appointment.CanceledBy.CUSTOMER, None)
        self.run_worker(self.evening + datetime.timedelta(minutes=1))
        [reminder] = self.reminders()
        self.assertEqual((reminder.status, reminder.reason), (Message.Status.BLOCKED, "The job is canceled."))
        other = booking.book(self.customer, self.vehicle, local(self.day + datetime.timedelta(days=7), 9),
                             booking.JobInputs(self.monthly, self.crossover, self.two_rows), address=self.address)
        booking.cancel(other, Appointment.CanceledBy.BUSINESS, None)
        self.run_scheduler(local(timezone.localtime(other.scheduled_start).date() - datetime.timedelta(days=1), 17))
        self.assertEqual(self.reminders(other), [])

    def test_an_unconfirmed_jobs_reminder_asks_for_a_yes_and_a_yes_confirms_it(self):
        self.consent()
        Appointment.objects.filter(pk=self.job.pk).update(
            confirmation=Appointment.Confirmation.UNCONFIRMED, unconfirmed_reason=Appointment.UnconfirmedReason.TEXT_REPLY,
        )
        self.job.refresh_from_db()
        self.run_scheduler(self.evening)
        [reminder] = self.reminders()
        self.assertTrue(reminder.body.endswith("replace this in the control app. Reply YES to confirm. Reply STOP to stop texts."))
        with override_settings(TEXTS_QUIET_START="00:00", TEXTS_QUIET_END="00:00"):
            response = post_webhook(PublicClient(origin=None, visitor="203.0.113.50"), received("Yes", phone="4235550101"),
                                    templates.settings.QUO_WEBHOOK_SECRET)
        self.assertEqual(response.status_code, 200)
        self.job.refresh_from_db()
        self.assertFalse(self.job.is_unconfirmed)
        self.assertEqual(self.job.confirmed_how, Appointment.ConfirmedHow.TEXT_REPLY)

    def test_without_consent_it_is_recorded_as_not_sent(self):
        self.run_scheduler(self.evening)
        self.run_worker(self.evening + datetime.timedelta(minutes=1))
        [reminder] = self.reminders()
        self.assertEqual((reminder.status, reminder.reason), (Message.Status.BLOCKED, "No appointment-text consent recorded."))

    def test_none_is_queued_in_quiet_hours_and_one_held_overnight_isnt_sent(self):
        self.consent()
        Appointment.objects.filter(pk=self.job.pk).update(scheduled_start=local(self.day, 11))
        # The worker was down from before 5 PM until 9 PM.
        self.run_scheduler(self.evening + datetime.timedelta(hours=4))
        self.assertEqual(self.reminders(), [])
        # One queued at 7:59 PM that couldn't go until morning says "tomorrow" on the day itself.
        self.run_scheduler(self.evening + datetime.timedelta(hours=2, minutes=59))
        self.run_worker(local(self.day, 8, 1))
        [reminder] = self.reminders()
        self.assertEqual((reminder.status, reminder.reason), (Message.Status.BLOCKED, "The evening before the job has passed."))

    def test_the_time_and_the_switch_are_settings(self):
        self.consent()
        TextSchedule.objects.update_or_create(pk=1, defaults={"reminder_time": datetime.time(18, 30)})
        self.run_scheduler(self.evening + datetime.timedelta(minutes=89))
        self.assertEqual(self.reminders(), [])
        self.run_scheduler(self.evening + datetime.timedelta(minutes=90))
        [reminder] = self.reminders()
        TextSchedule.objects.filter(pk=1).update(reminder_on=False)
        self.run_worker(self.evening + datetime.timedelta(minutes=91))
        self.assertEqual(self.fresh(reminder).reason, "Reminders are switched off (Account, Texts).")
        Message.objects.all().delete()
        self.run_scheduler(self.evening + datetime.timedelta(minutes=95))
        self.assertEqual(self.reminders(), [])


class PreparationNoteTests(ScheduledTestCase):
    def lines(self, *names):
        self.job.lines.all().delete()
        for position, name in enumerate(names):
            service = Service.objects.get(name=name)
            kind = AppointmentLine.Kind.ADD_ON if service.kind == Service.Kind.ADD_ON else AppointmentLine.Kind.SERVICE
            AppointmentLine.objects.create(appointment=self.job, kind=kind, description=name, service=service,
                                           amount=Decimal("100.00"), position=position)

    def note(self, key, text):
        PreparationNote.objects.update_or_create(key=key, defaults={"text": text})

    def test_each_service_gets_its_note(self):
        for key in templates.all_notes():
            self.note(key, f"Note {key}.")
        cases = {
            ("Full Detail",): "Note full_detail.",
            ("Monthly Maintenance",): "Note full_detail.",
            ("Quarterly Maintenance",): "Note full_detail.",
            ("Interior Only",): "Note interior_only.",
            ("Exterior Only",): "Note exterior_only.",
            ("1-Step Paint Correction",): "Note paint_correction.",
            ("2-Step Paint Correction",): "Note paint_correction.",
            ("Motorcycle Detail",): "Note general.",
            ("Full Detail", "Carpet Extraction", "Headlight Restoration"): "Note full_detail.",
            ("Interior Only", "Exterior Only"): "Note interior_only. Note exterior_only.",
            ("1-Step Paint Correction", "Full Detail"): "Note paint_correction. Note full_detail.",
            ("Full Detail", "Monthly Maintenance"): "Note full_detail.",
        }
        for names, expected in cases.items():
            with self.subTest(names=names):
                self.lines(*names)
                self.assertEqual(templates.notes_for(self.job), expected)

    def test_a_service_added_later_gets_the_general_note(self):
        Service.objects.create(name="Boat Detail", kind=Service.Kind.MAIN)
        self.note("general", "General note.")
        self.lines("Boat Detail")
        self.assertEqual(templates.notes_for(self.job), "General note.")

    def test_an_empty_note_leaves_nothing(self):
        self.note("full_detail", "")
        self.lines("Full Detail")
        self.assertEqual(templates.notes_for(self.job), "")

    def test_the_reminder_gives_the_saved_note(self):
        self.note("full_detail", "Please clear out the cabin.")
        self.run_scheduler(self.evening)
        [reminder] = self.reminders()
        self.assertIn("at 100 Sample Rd. Please clear out the cabin. Reply STOP to stop texts.", reminder.body)


@LIVE
class ReviewRequestTests(ScheduledTestCase):
    def setUp(self):
        super().setUp()
        self.done = local(self.day, 13)

    def test_two_hours_after_completing_once_with_the_link(self):
        self.consent()
        self.complete(self.job, self.done)
        self.run_scheduler(self.done + datetime.timedelta(minutes=5))
        self.run_scheduler(self.done + datetime.timedelta(minutes=10))
        [review] = self.reviews()
        self.assertEqual(
            review.body,
            f"Dixie Detail: Thanks for choosing us today! If you have a minute, a Google review helps a small business a lot: {REVIEW_URL}",
        )
        self.assertEqual(review.due_at, self.done + datetime.timedelta(hours=2))
        self.run_worker(self.done + datetime.timedelta(hours=1, minutes=59))
        self.assertEqual(self.fresh(review).status, Message.Status.QUEUED)
        self.run_worker(self.done + datetime.timedelta(hours=2))
        self.assertEqual(self.fresh(review).status, Message.Status.SENT)

    def test_in_quiet_hours_it_waits_until_10_am(self):
        self.consent()
        late = local(self.day, 19)
        self.complete(self.job, late)
        self.run_scheduler(late + datetime.timedelta(minutes=5))
        [review] = self.reviews()
        ten = local(self.day + datetime.timedelta(days=1), 10)
        self.assertEqual((review.due_at, review.send_after), (ten, ten))
        self.run_worker(local(self.day + datetime.timedelta(days=1), 8, 30))
        self.assertEqual(self.fresh(review).status, Message.Status.QUEUED)
        self.run_worker(ten)
        self.assertEqual(self.fresh(review).status, Message.Status.SENT)

    def test_early_in_the_morning_it_waits_until_10_am_the_same_day(self):
        self.assertEqual(scheduled.review_due(local(self.day, 5), TextSchedule.get()), local(self.day, 10))
        self.assertEqual(scheduled.review_due(local(self.day, 6, 30), TextSchedule.get()), local(self.day, 8, 30))

    def another_job(self, days):
        return booking.book(self.customer, self.vehicle, local(self.day + datetime.timedelta(days=days), 9),
                            booking.JobInputs(self.monthly, self.crossover, self.two_rows), address=self.address)

    def test_at_most_one_to_a_customer_in_90_days(self):
        self.consent()
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        self.run_worker(self.done + datetime.timedelta(hours=2))
        self.assertEqual(self.reviews()[0].status, Message.Status.SENT)
        for days, expected in ((30, Message.Status.BLOCKED), (91, Message.Status.SENT)):
            with self.subTest(days=days):
                job = self.another_job(days)
                done = local(self.day + datetime.timedelta(days=days), 13)
                self.complete(job, done)
                self.run_scheduler(done)
                self.run_worker(done + datetime.timedelta(hours=2))
                [review] = self.reviews(job)
                self.assertEqual(review.status, expected)
                if expected == Message.Status.BLOCKED:
                    sent = timezone.localtime(self.done + datetime.timedelta(hours=2))
                    self.assertEqual(review.reason, f"Asked for a review on {sent:%b %-d, %Y}: at most one in 90 days.")

    def test_the_90_days_are_a_setting(self):
        self.consent()
        TextSchedule.objects.update_or_create(pk=1, defaults={"review_once_in_days": 20})
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        self.run_worker(self.done + datetime.timedelta(hours=2))
        job = self.another_job(30)
        done = local(self.day + datetime.timedelta(days=30), 13)
        self.complete(job, done)
        self.run_scheduler(done)
        self.run_worker(done + datetime.timedelta(hours=2))
        self.assertEqual(self.reviews(job)[0].status, Message.Status.SENT)

    def test_never_for_a_canceled_job(self):
        self.consent()
        with at(self.done):
            booking.cancel(self.job, Appointment.CanceledBy.CUSTOMER, None)
        self.run_scheduler(self.done + datetime.timedelta(hours=3))
        self.assertEqual(self.reviews(), [])

    def test_a_job_marked_booked_again_sends_none(self):
        self.consent()
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        with at(self.done + datetime.timedelta(minutes=10)):
            booking.set_status(self.job, Appointment.Status.BOOKED)
        self.run_worker(self.done + datetime.timedelta(hours=2))
        self.assertEqual(self.reviews()[0].reason, "The job is booked.")

    def test_an_old_job_marked_completed_now_asks_no_one(self):
        self.consent()
        old = local(self.day - datetime.timedelta(days=20), 9)
        Appointment.objects.filter(pk=self.job.pk).update(scheduled_start=old)
        self.job.refresh_from_db()
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        self.assertEqual(self.reviews(), [])

    def test_a_job_unchecked_sends_none(self):
        self.consent()
        Appointment.objects.filter(pk=self.job.pk).update(no_review_request=True)
        self.job.refresh_from_db()
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        self.assertEqual(self.reviews(), [])

    def test_unchecking_the_job_stops_one_already_queued(self):
        self.consent()
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        response = self.client.post(reverse("appointment-review-switch", args=[self.job.pk]), {})
        self.assertRedirects(response, reverse("appointment", args=[self.job.pk]) + "#texts", fetch_redirect_response=False)
        [review] = self.reviews()
        self.assertEqual((review.status, review.reason), (Message.Status.BLOCKED, '"Request Google review" was turned off for this job.'))
        self.job.refresh_from_db()
        self.assertTrue(self.job.no_review_request)
        self.assertEqual(self.job.history.order_by("-history_id").first().history_change_reason, "Request Google review: off")
        # Running the scheduler again queues no other.
        self.run_scheduler(self.done + datetime.timedelta(minutes=5))
        self.assertEqual(len(self.reviews()), 1)

    def test_the_job_box_is_checked_by_default_and_for_managers_only(self):
        self.assertFalse(self.job.no_review_request)
        page = self.client.get(reverse("appointment", args=[self.job.pk]))
        self.assertContains(page, 'name="request_google_review" value="on" checked>')
        self.assertContains(page, "A Google review request text will be sent to the customer 2 hours after the job is marked completed.")
        helper = TailnetClient()
        helper.force_login(self.helper_user)
        self.assertContains(helper.get(reverse("appointment", args=[self.job.pk])), 'value="on" checked disabled>')
        helper.post(reverse("appointment-review-switch", args=[self.job.pk]), {})
        self.job.refresh_from_db()
        self.assertFalse(self.job.no_review_request)

    def test_the_job_box_unchecked_says_why(self):
        Appointment.objects.filter(pk=self.job.pk).update(no_review_request=True)
        page = self.client.get(reverse("appointment", args=[self.job.pk]))
        self.assertContains(page, 'name="request_google_review" value="on">')
        self.assertContains(page, "No review request will be sent: it is unchecked for this job.")

    def test_inside_the_90_days_the_job_box_is_grayed_out_and_unchecked(self):
        self.consent()
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        self.run_worker(self.done + datetime.timedelta(hours=2))
        job = self.another_job(30)
        with at(local(self.day + datetime.timedelta(days=1), 9)):
            page = self.client.get(reverse("appointment", args=[job.pk]))
        self.assertContains(page, 'value="on" disabled>')
        sent = timezone.localtime(self.done + datetime.timedelta(hours=2))
        self.assertContains(page, f"No review request will be sent: Asked for a review on {sent:%b %-d, %Y}: at most one in 90 days.")
        # The job that sent it says so. The expected text is worked out at
        # the same moment as the page, since a date in another year shows it.
        with at(local(self.day + datetime.timedelta(days=1), 9)):
            own = self.client.get(reverse("appointment", args=[self.job.pk]))
            when = formats.short_when(self.done + datetime.timedelta(hours=2))
        self.assertContains(own, 'value="on" checked disabled>')
        self.assertContains(own, f"A Google review request text was sent to the customer {when}.")

    def box_on(self, job, moment):
        with at(moment):
            # Signed in at that moment: a session lasts two weeks, and moment can be later.
            self.client.force_login(self.owner_user)
            return self.client.get(reverse("appointment", args=[job.pk]))

    def test_the_90_days_count_from_the_jobs_date_not_today(self):
        """A request sent today doesn't gray out a job more than 90 days
        out, since its own request would go after the 90 days are up, and
        the send at the real date agrees (decision 0163)."""
        self.consent()
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        self.run_worker(self.done + datetime.timedelta(hours=2))
        far = self.another_job(100)
        near = self.another_job(60)
        tomorrow = local(self.day + datetime.timedelta(days=1), 9)
        self.assertContains(self.box_on(far, tomorrow), 'name="request_google_review" value="on" checked>')
        self.assertContains(self.box_on(near, tomorrow), 'name="request_google_review" value="on" disabled>')
        done = local(self.day + datetime.timedelta(days=100), 13)
        self.complete(far, done)
        self.run_scheduler(done)
        self.run_worker(done + datetime.timedelta(hours=2))
        self.assertEqual(self.reviews(far)[0].status, Message.Status.SENT)

    def test_a_completed_job_says_what_happened(self):
        self.consent()
        self.complete(self.job, self.done)
        due = self.done + datetime.timedelta(hours=2)
        # Each expected time is worked out at the moment its page is
        # opened, since a date in another year shows it.
        with at(self.done):
            when = formats.short_when(due)
        # Completed, before the scheduler's next run: when it will go.
        self.assertContains(self.box_on(self.job, self.done), f"will be sent to the customer {when}.")
        self.run_scheduler(self.done)
        page = self.box_on(self.job, self.done + datetime.timedelta(minutes=10))
        self.assertContains(page, f"A Google review request text is queued for {when}. Uncheck to stop it.")
        self.assertContains(page, 'name="request_google_review" value="on" checked>')
        self.assertNotContains(page, "after the job is marked completed")
        self.run_worker(due)
        with at(due + datetime.timedelta(minutes=5)):
            sent = formats.short_when(self.fresh(self.reviews()[0]).sent_at)
        self.assertContains(self.box_on(self.job, due + datetime.timedelta(minutes=5)),
                            f"A Google review request text was sent to the customer {sent}.")

    def test_a_completed_job_whose_request_was_stopped_says_why(self):
        self.consent()
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        with at(self.done + datetime.timedelta(minutes=10)):
            self.client.post(reverse("appointment-review-switch", args=[self.job.pk]), {})
        page = self.box_on(self.job, self.done + datetime.timedelta(minutes=15))
        self.assertContains(page, 'name="request_google_review" value="on" disabled>')
        self.assertContains(page, "The review request wasn&#x27;t sent: &quot;Request Google review&quot; was turned off for this job.")

    def test_a_job_completed_too_late_says_none_was_sent(self):
        self.consent()
        self.complete(self.job, self.done)
        page = self.box_on(self.job, self.done + datetime.timedelta(days=3))
        self.assertContains(page, 'value="on" disabled>')
        self.assertContains(page, "No review request was sent: only a job completed in the last 2 days gets one.")

    def test_switched_off_sends_none(self):
        self.consent()
        TextSchedule.objects.update_or_create(pk=1, defaults={"review_on": False})
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        self.assertEqual(self.reviews(), [])


@LIVE
class CustomerReviewSwitchTests(ScheduledTestCase):
    """The customer's "Request Google review" (decision 0163)."""

    def setUp(self):
        super().setUp()
        self.done = local(self.day, 13)
        self.consent()

    def switch(self, client=None, on=False):
        return (client or self.client).post(reverse("customer-review-switch", args=[self.customer.pk]),
                                            {"request_google_review": "on"} if on else {})

    def test_on_by_default_on_the_customer_page(self):
        self.assertTrue(self.customer.request_google_review)
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, 'role="switch" data-saves name="request_google_review" value="on" checked>')

    def test_with_the_customer_switch_off_nothing_is_queued(self):
        self.switch()
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.request_google_review)
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        self.assertEqual(self.reviews(), [])

    def test_turning_it_off_stops_one_queued_and_nothing_is_sent(self):
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        [review] = self.reviews()
        self.assertEqual(review.status, Message.Status.QUEUED)
        response = self.switch()
        self.assertRedirects(response, reverse("customer", args=[self.customer.pk]) + "#texts", fetch_redirect_response=False)
        self.run_worker(self.done + datetime.timedelta(hours=2))
        review = self.fresh(review)
        self.assertEqual((review.status, review.reason),
                         (Message.Status.BLOCKED, 'The customer\'s "Request Google review" was turned off.'))
        self.assertIsNone(review.sent_at)
        self.assertEqual(self.customer.history.order_by("-history_id").first().history_change_reason, "Request Google review: off")

    def test_checked_again_at_send_time(self):
        """Switched off another way, a queued request still doesn't go."""
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        type(self.customer).objects.filter(pk=self.customer.pk).update(request_google_review=False)
        self.run_worker(self.done + datetime.timedelta(hours=2))
        [review] = self.reviews()
        self.assertEqual((review.status, review.reason), (Message.Status.BLOCKED, 'The customer\'s "Request Google review" is off.'))

    def test_the_job_box_is_grayed_out_and_unchecked(self):
        self.switch()
        page = self.client.get(reverse("appointment", args=[self.job.pk]))
        self.assertContains(page, 'name="request_google_review" value="on" disabled>')
        self.assertContains(page, "No review request will be sent: the customer&#x27;s &quot;Request Google review&quot; is off on their page.")
        self.client.post(reverse("appointment-review-switch", args=[self.job.pk]), {"request_google_review": "on"})
        self.job.refresh_from_db()
        self.assertFalse(self.job.no_review_request)

    def test_turning_it_on_again_lets_requests_go(self):
        self.switch()
        self.switch(on=True)
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.request_google_review)
        self.complete(self.job, self.done)
        self.run_scheduler(self.done)
        self.assertEqual(len(self.reviews()), 1)

    def test_non_managers_cant_change_it(self):
        helper = TailnetClient()
        helper.force_login(self.helper_user)
        page = helper.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, 'value="on" checked disabled>')
        self.assertContains(page, "Managers only.")
        self.switch(client=helper)
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.request_google_review)


class SettingsScreenTests(ScheduledTestCase):
    def test_the_screen_shows_each_scheduled_text_with_its_switch_and_timing(self):
        page = self.client.get(reverse("texts-settings"))
        self.assertContains(page, "at 5:00 PM the evening before each booked job")
        self.assertContains(page, "120 minutes after a job is marked completed")
        self.assertContains(page, "in quiet hours it waits until 10:00 AM")
        self.assertContains(page, "At most one to a customer in 90 days")
        self.assertContains(page, REVIEW_URL)

    def post(self, client=None, **changes):
        data = {"reminder_on": "on", "reminder_time": "17:00", **ADVANCE_FIELDS, "review_on": "on", "review_delay_minutes": "120",
                "review_quiet_hours_time": "10:00", "review_once_in_days": "90", **changes}
        return (client or self.client).post(reverse("texts-settings"), data)

    def test_a_manager_changes_them_with_history(self):
        self.post(reminder_time="18:00", review_on="")
        schedule = TextSchedule.get()
        self.assertEqual((schedule.reminder_time, schedule.review_on), (datetime.time(18, 0), False))
        self.assertEqual(schedule.history.first().history_user, self.owner_user)
        self.assertContains(self.client.get(reverse("texts-settings")), "no review requests are sent")

    def test_a_time_in_quiet_hours_is_refused(self):
        response = self.post(reminder_time="21:00")
        self.assertContains(response, "Pick a time outside quiet hours")
        self.assertEqual(TextSchedule.get().reminder_time, datetime.time(17, 0))

    def test_only_a_manager_changes_them(self):
        helper = TailnetClient()
        helper.force_login(self.helper_user)
        self.post(client=helper, reminder_on="")
        self.assertTrue(TextSchedule.get().reminder_on)


class KeywordReplySwitchTests(ScheduledTestCase):
    """The switches for the system's replies to HELP and START, beside
    their wording on the Texts screen (decision 0162)."""

    def test_both_are_off_by_default_with_the_carriers_reply_noted(self):
        schedule = TextSchedule.get()
        self.assertEqual((schedule.help_reply_on, schedule.opt_in_reply_on), (False, False))
        page = self.client.get(reverse("texts-settings"))
        self.assertContains(page, "the customer gets only the carrier's reply", count=2)
        self.assertContains(page, "The carrier already sends its own standard reply to HELP.")
        self.assertContains(page, "The carrier already sends its own standard reply to START and UNSTOP.")
        self.assertContains(page, "The system never replies: nothing may follow the carrier's opt-out confirmation.")
        self.assertContains(page, "<strong>Reply to START</strong>")

    def test_a_manager_turns_one_on_without_touching_the_scheduled_texts(self):
        self.client.post(reverse("texts-settings"), {"form": "keywords", "help_reply_on": "on"})
        schedule = TextSchedule.get()
        self.assertEqual((schedule.help_reply_on, schedule.opt_in_reply_on), (True, False))
        self.assertTrue(schedule.reminder_on)
        self.assertTrue(schedule.review_on)
        self.assertEqual(schedule.history.first().history_user, self.owner_user)
        page = self.client.get(reverse("text-template", args=["help_reply"]))
        self.assertContains(page, "The carrier already sends its own reply.")
        self.assertContains(page, '<span class="badge state-ok">On</span>')

    def test_saving_the_scheduled_texts_leaves_the_switches_alone(self):
        TextSchedule.objects.update_or_create(pk=1, defaults={"opt_in_reply_on": True})
        self.client.post(reverse("texts-settings"), {
            "form": "schedule", "reminder_on": "on", "reminder_time": "17:00", **ADVANCE_FIELDS, "review_on": "on",
            "review_delay_minutes": "120", "review_quiet_hours_time": "10:00", "review_once_in_days": "90",
        })
        self.assertTrue(TextSchedule.get().opt_in_reply_on)

    def test_only_a_manager_changes_them(self):
        helper = TailnetClient()
        helper.force_login(self.helper_user)
        helper.post(reverse("texts-settings"), {"form": "keywords", "help_reply_on": "on", "opt_in_reply_on": "on"})
        schedule = TextSchedule.get()
        self.assertEqual((schedule.help_reply_on, schedule.opt_in_reply_on), (False, False))


class NoteScreenTests(ScheduledTestCase):
    def test_the_wording_screen_lists_the_notes_as_placeholders(self):
        page = self.client.get(reverse("texts-settings"))
        self.assertContains(page, "Full Detail, Monthly and Quarterly Maintenance")
        self.assertContains(page, "Placeholder: replace before texts go live", count=5)

    def test_a_manager_saves_a_note_made_plain_with_history(self):
        url = reverse("preparation-note", args=["full_detail"])
        response = self.client.post(url, {"text": "Please park where we can reach water — thanks.", "action": "save"}, follow=True)
        self.assertContains(response, "1 em dash made plain")
        note = PreparationNote.objects.get(key="full_detail")
        self.assertEqual(note.text, "Please park where we can reach water - thanks.")
        self.assertEqual(note.history.first().history_user, self.owner_user)
        self.assertContains(self.client.get(reverse("texts-settings")), "Placeholder: replace before texts go live", count=4)

    def test_the_preview_is_the_whole_reminder(self):
        response = self.client.post(reverse("preparation-note", args=["interior_only"]), {"text": "Empty the cup holders.", "action": "preview"})
        self.assertContains(response, "10450 Old Long Example Mountain Road NE. Empty the cup holders. Reply YES to confirm. Reply STOP to stop texts.")
        self.assertFalse(PreparationNote.objects.exists())

    def test_braces_and_a_note_too_long_for_two_parts_are_refused(self):
        url = reverse("preparation-note", args=["general"])
        self.assertContains(self.client.post(url, {"text": "Bring {service}.", "action": "save"}), "can&#x27;t use braces")
        self.assertContains(self.client.post(url, {"text": "Please " * 20, "action": "save"}), "keep it to 2 parts")
        self.assertFalse(PreparationNote.objects.exists())

    def test_only_a_manager_saves_a_note(self):
        helper = TailnetClient()
        helper.force_login(self.helper_user)
        helper.post(reverse("preparation-note", args=["general"]), {"text": "Changed.", "action": "save"})
        self.assertFalse(PreparationNote.objects.exists())

    def test_the_reminder_wording_is_checked_with_the_longest_note(self):
        PreparationNote.objects.create(key="general", text="x" * 60)
        self.assertEqual(templates.check_wording("reminder", templates.get("reminder").text), [])
        PreparationNote.objects.filter(key="general").update(text="x" * 140)
        self.assertTrue(templates.check_wording("reminder", templates.get("reminder").text))


class WorkerTests(ScheduledTestCase):
    def test_the_worker_runs_the_scheduler(self):
        import io

        from django.core.management import call_command

        with at(self.evening):
            call_command("calendar_worker", "--once", stdout=io.StringIO())
        self.assertEqual(len(self.reminders()), 1)


class WordingMigrationTests(ScheduledTestCase):
    """Migration 0009 gives the reminder and review request their new
    wording only where the saved one is still the old starting wording."""

    def test_only_unedited_wording_changes_with_history_and_back(self):
        import importlib

        from django.apps import apps

        migration = importlib.import_module("messaging.migrations.0009_step_2_wording")
        MessageTemplate = apps.get_model("messaging", "MessageTemplate")
        MessageTemplate.objects.update_or_create(key="reminder", defaults={"text": migration.OLD["reminder"]})
        MessageTemplate.objects.update_or_create(key="review_request", defaults={"text": "Dixie Detail: the owner's own words."})
        migration.forwards(apps, None)
        reminder = MessageTemplate.objects.get(key="reminder")
        self.assertIn("{preparation}", reminder.text)
        self.assertEqual(reminder.history.order_by("-history_id").first().history_change_reason, "Phase 4, Step 2 starting wording")
        self.assertEqual(MessageTemplate.objects.get(key="review_request").text, "Dixie Detail: the owner's own words.")
        migration.backwards(apps, None)
        self.assertEqual(MessageTemplate.objects.get(key="reminder").text, migration.OLD["reminder"])
