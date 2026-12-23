"""The advance reminder (decision 0169): 5 days before a job that got its
date at least 14 days ahead, at the reminder time. Its lead time, moves to
another day and back, a new time on the same day, series visits, quiet
hours, the checks when it goes, the settings, an unconfirmed job's YES
line, and running the scheduler twice. Every name, number and text is
made up."""

import datetime

from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment, RecurringSeries
from control.fixtures import local, open_day

from . import placeholders, scheduled, templates
from .models import Message, MessageTemplate, TextSchedule
from .test_outbox import LIVE
from .test_scheduled import ADVANCE_FIELDS, ScheduledTestCase, at

DAYS = datetime.timedelta


class AdvanceTestCase(ScheduledTestCase):
    def setUp(self):
        super().setUp()
        # A job day far enough out that every booking below is in the past.
        self.far = open_day(60)
        self.sent_on = self.far - DAYS(5)
        self.moment = local(self.sent_on, 17)

    def book_on(self, booked_on, day, hour=8):
        """A job on day at hour, booked at noon on booked_on."""
        with at(local(booked_on, 12)):
            return booking.book(self.customer, self.vehicle, local(day, hour),
                                booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1), address=self.address)

    def advance(self, job):
        return self.texts(Message.Kind.ADVANCE_REMINDER, job)


@LIVE
class AdvanceReminderTests(AdvanceTestCase):
    def test_a_job_booked_30_days_ahead_gets_it_5_days_before_at_the_reminder_time(self):
        self.consent()
        job = self.book_on(self.far - DAYS(30), self.far)
        self.run_scheduler(self.moment - DAYS(minutes=1))
        self.assertEqual(self.advance(job), [])
        self.run_scheduler(self.moment)
        [text] = self.advance(job)
        start = timezone.localtime(job.scheduled_start)
        self.assertEqual(
            text.body,
            f"Dixie Detail: Just a heads-up, your Full Detail is coming up on {placeholders.date(start)}, arriving at 8:00 AM, "
            f"at 100 Sample Rd. Need to change it? Call or text {templates.business_phone()}. Reply STOP to stop texts.",
        )
        self.assertEqual(text.schedule_key, scheduled.advance_key(job))
        self.assertTrue(text.schedule_key.startswith("advance:"))
        self.run_worker(self.moment + DAYS(minutes=1))
        self.assertEqual(self.fresh(text).status, Message.Status.SENT)
        # The day-before reminder still goes, as before.
        self.run_scheduler(local(self.far - DAYS(1), 17))
        self.assertEqual(len(self.texts(Message.Kind.REMINDER, job)), 1)

    def test_14_days_ahead_is_enough_and_13_is_not(self):
        self.consent()
        enough = self.book_on(self.far - DAYS(14), self.far)
        short = self.book_on(self.far - DAYS(13), self.far, hour=13)
        self.run_scheduler(self.moment)
        self.assertEqual(len(self.advance(enough)), 1)
        self.assertEqual(self.advance(short), [])

    def test_a_move_to_a_day_13_days_off_gets_none(self):
        self.consent()
        job = self.book_on(self.far - DAYS(50), self.far - DAYS(20))
        # 13 days before its new day, it is moved there.
        self.move(job, local(self.far, 8), local(self.far - DAYS(13), 12))
        self.run_scheduler(self.moment)
        self.assertEqual(self.advance(job), [])
        # Nor on its old day's turn.
        self.run_scheduler(local(self.far - DAYS(25), 17))
        self.assertEqual(self.advance(job), [])

    def test_a_job_booked_10_days_ahead_then_moved_36_days_off_gets_it(self):
        self.consent()
        job = self.book_on(self.far - DAYS(40), self.far - DAYS(30))
        self.move(job, local(self.far, 8), local(self.far - DAYS(36), 12))
        self.run_scheduler(self.moment)
        self.assertEqual(len(self.advance(job)), 1)

    def test_a_new_time_on_the_same_day_keeps_it(self):
        self.consent()
        job = self.book_on(self.far - DAYS(30), self.far)
        self.move(job, local(self.far, 13), local(self.far - DAYS(7), 12))
        self.assertEqual(scheduled.lead_days(job), 30)
        self.run_scheduler(self.moment)
        [text] = self.advance(job)
        self.assertIn("arriving at 1:00 PM", text.body)
        self.assertEqual(text.schedule_key, scheduled.advance_key(job))

    def test_series_visits_count_like_any_other_job(self):
        self.consent()
        first = self.far - DAYS(30)
        with at(local(first - DAYS(10), 12)):
            series = booking.book_series(self.customer, self.vehicle, local(first, 8),
                                         booking.JobInputs(self.monthly, self.crossover, self.two_rows),
                                         RecurringSeries.Frequency.MONTHLY, 2, address=self.address)
        visit_one, visit_two = series.appointments.order_by("scheduled_start")
        self.run_scheduler(local(first - DAYS(5), 17))
        self.assertEqual(self.advance(visit_one), [])
        second = timezone.localtime(visit_two.scheduled_start).date()
        self.run_scheduler(local(second - DAYS(5), 17))
        self.assertEqual(len(self.advance(visit_two)), 1)

    def test_none_is_queued_in_quiet_hours(self):
        self.consent()
        job = self.book_on(self.far - DAYS(30), self.far)
        self.run_scheduler(local(self.sent_on, 21, 30))
        self.assertEqual(self.advance(job), [])

    def test_an_unconfirmed_job_gets_the_yes_line(self):
        self.consent()
        job = self.book_on(self.far - DAYS(30), self.far)
        Appointment.objects.filter(pk=job.pk).update(
            confirmation=Appointment.Confirmation.UNCONFIRMED, unconfirmed_reason=Appointment.UnconfirmedReason.TEXT_REPLY,
        )
        self.run_scheduler(self.moment)
        [text] = self.advance(job)
        self.assertTrue(text.body.endswith("Reply YES to confirm. Reply STOP to stop texts."))

    def test_running_the_scheduler_twice_queues_it_once(self):
        self.consent()
        job = self.book_on(self.far - DAYS(30), self.far)
        first = self.run_scheduler(self.moment)
        self.run_scheduler(self.moment)
        self.run_scheduler(self.moment + DAYS(minutes=5))
        self.assertEqual(first.advance_reminders, 1)
        self.assertIn("1 advance reminder(s)", first.line())
        self.assertEqual(len(self.advance(job)), 1)

    def test_the_switch_and_the_days_are_settings(self):
        self.consent()
        job = self.book_on(self.far - DAYS(30), self.far)
        TextSchedule.objects.update_or_create(pk=1, defaults={"advance_on": False})
        self.run_scheduler(self.moment)
        self.assertEqual(self.advance(job), [])
        TextSchedule.objects.filter(pk=1).update(advance_on=True, advance_days_before=7, advance_min_lead_days=31)
        self.run_scheduler(local(self.far - DAYS(7), 17))
        self.assertEqual(self.advance(job), [])
        TextSchedule.objects.filter(pk=1).update(advance_min_lead_days=30)
        self.run_scheduler(local(self.far - DAYS(7), 17, 5))
        self.assertEqual(len(self.advance(job)), 1)


@LIVE
class AdvanceSendTimeTests(AdvanceTestCase):
    def queued(self):
        self.consent()
        job = self.book_on(self.far - DAYS(30), self.far)
        self.run_scheduler(self.moment)
        [text] = self.advance(job)
        return job, text

    def test_a_job_canceled_after_it_was_queued(self):
        job, text = self.queued()
        with at(self.moment + DAYS(minutes=1)):
            booking.cancel(job, Appointment.CanceledBy.BUSINESS, None)
        self.run_worker(self.moment + DAYS(minutes=2))
        text = self.fresh(text)
        self.assertEqual((text.status, text.reason), (Message.Status.BLOCKED, "The job is canceled."))
        page = self.client.get(reverse("appointment", args=[job.pk]))
        self.assertContains(page, "<strong>Early reminder</strong>")
        self.assertContains(page, "The job is canceled.")

    def test_a_job_moved_after_it_was_queued(self):
        job, text = self.queued()
        self.move(job, local(self.far + DAYS(1), 8), self.moment + DAYS(minutes=1))
        self.run_worker(self.moment + DAYS(minutes=2))
        text = self.fresh(text)
        self.assertEqual((text.status, text.reason),
                         (Message.Status.BLOCKED, "The job was moved after this early reminder was queued."))
        page = self.client.get(reverse("appointment", args=[job.pk]))
        self.assertContains(page, "The job was moved after this early reminder was queued.")

    def test_a_job_moved_away_and_back_no_longer_qualifies(self):
        job, text = self.queued()
        self.move(job, local(self.far + DAYS(1), 8), self.moment + DAYS(minutes=1))
        self.move(job, local(self.far, 8), self.moment + DAYS(minutes=2))
        self.run_worker(self.moment + DAYS(minutes=3))
        text = self.fresh(text)
        self.assertEqual(
            (text.status, text.reason),
            (Message.Status.BLOCKED, "The job got its date 5 days ahead; the early reminder is only for jobs booked at least "
                                     "14 days ahead."),
        )

    def test_switched_off_after_it_was_queued(self):
        _, text = self.queued()
        TextSchedule.objects.filter(pk=1).update(advance_on=False)
        self.run_worker(self.moment + DAYS(minutes=1))
        self.assertEqual(self.fresh(text).reason, "Early reminders are switched off (More, Texts).")


class AdvanceSettingsTests(AdvanceTestCase):
    def post(self, **changes):
        return self.client.post(reverse("texts-settings"), {
            "reminder_on": "on", "reminder_time": "17:00", **ADVANCE_FIELDS, "review_on": "on", "review_delay_minutes": "120",
            "review_quiet_hours_time": "10:00", "review_once_in_days": "90", **changes,
        })

    def test_the_defaults_and_the_screen(self):
        schedule = TextSchedule.get()
        self.assertEqual((schedule.advance_on, schedule.advance_days_before, schedule.advance_min_lead_days), (True, 5, 14))
        page = self.client.get(reverse("texts-settings"))
        self.assertContains(page, "5 days ahead, if booked 14+")
        self.assertNotContains(page, "advance reminder")
        self.assertNotContains(page, "Advance reminder")
        self.assertContains(page, "<strong>Early reminder</strong>")

    def test_a_manager_changes_them_with_history(self):
        self.post(advance_days_before="7", advance_min_lead_days="21")
        schedule = TextSchedule.get()
        self.assertEqual((schedule.advance_days_before, schedule.advance_min_lead_days), (7, 21))
        self.assertEqual(schedule.history.first().history_user, self.owner_user)
        self.assertContains(self.client.get(reverse("texts-settings")), "early reminder on, 7 days before, for jobs booked 21 days ahead")
        self.post(advance_on="")
        self.assertNotRegex(self.client.get(reverse("texts-settings")).content.decode(), r'name="advance_on"[^>]* checked')

    def test_days_before_under_2_is_refused(self):
        response = self.post(advance_days_before="1")
        self.assertContains(response, "Pick 2 days or more")
        self.assertEqual(TextSchedule.get().advance_days_before, 5)

    def test_a_lead_time_not_more_than_the_days_before_is_refused(self):
        for lead in ("7", "6"):
            with self.subTest(lead=lead):
                response = self.post(advance_days_before="7", advance_min_lead_days=lead)
                self.assertContains(response, "Make this more than the days before the job (7).")
                self.assertEqual(TextSchedule.get().advance_min_lead_days, 14)


class AdvanceWordingTests(AdvanceTestCase):
    def test_its_wording_is_edited_previewed_and_checked_like_the_others(self):
        page = self.client.get(reverse("text-template", args=["advance_reminder"]))
        self.assertContains(page, "Just a heads-up")
        self.assertContains(page, "{prep}")
        too_long = "Dixie Detail: " + "Just a heads-up. " * 30 + "Reply STOP to stop texts."
        self.assertTrue(templates.check_wording("advance_reminder", too_long))
        self.assertTrue(templates.check_wording("advance_reminder", "Dixie Detail: Your {service} is soon."))

    def test_the_migration_copies_the_wording_in_with_history_and_back(self):
        import importlib

        from django.apps import apps

        migration = importlib.import_module("messaging.migrations.0018_advance_reminder")
        MessageTemplate.objects.filter(key="advance_reminder").delete()
        migration.forwards(apps, None)
        saved = MessageTemplate.objects.get(key="advance_reminder")
        self.assertEqual(saved.text, templates.rules_for("advance_reminder").default_text)
        self.assertEqual(saved.history.order_by("-history_id").first().history_change_reason, "The advance reminder (decision 0169)")
        # Saved wording is kept when it runs again.
        MessageTemplate.objects.filter(key="advance_reminder").update(text="Dixie Detail: the owner's own words. Reply STOP to stop texts.")
        migration.forwards(apps, None)
        self.assertIn("owner's own words", MessageTemplate.objects.get(key="advance_reminder").text)
        migration.backwards(apps, None)
        self.assertFalse(MessageTemplate.objects.filter(key="advance_reminder").exists())

    def test_a_long_note_is_refused_where_the_advance_reminder_uses_prep(self):
        # Fits the day-before reminder, not an advance reminder that uses it.
        note = "Clear the seats. " * 6
        self.assertEqual(templates.review_note("general", note).problems, [])
        MessageTemplate.objects.filter(key="advance_reminder").update(
            text="Dixie Detail: Just a heads-up, your {service} is coming up on {date}, arriving at {time}, at {street}. "
                 "{prep} Need to change it? Call or text {phone}. Reply STOP to stop texts.")
        self.assertIn("the early reminder is", " ".join(templates.review_note("general", note).problems))
