"""Closed days (decision 0192, closed-days.md): a date, a range and a yearly
repeat, the days already on the list, the booked jobs they leave on Alerts,
the customer note that rebuilds the website, and Update Manually. The Jobs
calendar's events are tested in calendars/tests.py, the public API in
publicapi/test_closed_days.py. Every name and note is made up."""

import datetime
import re
from html import unescape
from unittest import mock

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from scheduling import availability, changes
from scheduling.models import AffectedJob, DateException, RuleOverride, SchedulingSettings, add_months, closed_days, exceptions_between

from . import action_items
from .fixtures import JobsTestCase, TailnetClient, open_day
from .scheduling_forms import DateExceptionForm

D = datetime.date
DAY = datetime.timedelta(days=1)

UPDATE_MANUALLY = [
    ("Google Business Profile", "Set the closed days by hand in your profile under Edit profile, Hours, Special hours. Google shows special hours for up to 6 days in a row, and only when the profile is “Open with main hours.”"),
    ("Bing Places", "Set the closed days by hand in Bing Places. The listing isn’t linked to Google, so nothing copies over."),
    ("Apple Maps (Apple Business)", "Apple’s listing API is open only to approved partners. Set the closed days by hand in Apple Business as special hours."),
    ("Facebook", "Listing tools can’t send closed days to Facebook, and a Page keeps showing its regular hours. Post an update on the Page instead of changing your regular hours."),
    ("Yelp", "There’s no API for business owners. Set the closed days by hand as Special Hours in the Yelp for Business app, one day at a time."),
]


def closed(date, last=None, **values):
    return DateException.objects.create(date=date, last_date=last, kind=DateException.Kind.CLOSED, **values)


def local(day, hour=8):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time(hour)))


class ClosedDaysTestCase(JobsTestCase):
    def setUp(self):
        super().setUp()
        SchedulingSettings.get()
        self.staff = TailnetClient()
        self.staff.force_login(self.helper_user)

    def add(self, date, follow=True, client=None, **values):
        data = {"date": date.isoformat(), "kind": "closed", **values}
        return (client or self.client).post(reverse("date-exception-add"), data, follow=follow)

    def job_on(self, day, hour=8):
        inputs = booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1)
        return booking.book(self.customer, self.vehicle, local(day, hour), inputs, address=self.address)

    def alerts(self, user=None):
        return [item for item in action_items.items(user) if item.kind == "closed_day"]


class DaysClosedTests(ClosedDaysTestCase):
    def test_a_date_and_every_day_of_a_range(self):
        closed(D(2027, 3, 2))
        trip = closed(D(2027, 7, 4), D(2027, 7, 7))
        self.assertEqual(sorted(closed_days(D(2027, 1, 1), D(2027, 12, 31))), [D(2027, 3, 2), *(D(2027, 7, day) for day in (4, 5, 6, 7))])
        # Asked from inside the range, and for one day of it.
        self.assertEqual(sorted(closed_days(D(2027, 7, 6), D(2027, 7, 6))), [D(2027, 7, 6)])
        self.assertEqual(closed_days(D(2027, 7, 7))[D(2027, 7, 7)], trip)

    def test_a_yearly_repeat_closes_each_year_from_its_first(self):
        closed(D(2026, 12, 25), repeats_yearly=True)
        self.assertEqual(sorted(closed_days(D(2020, 1, 1), D(2029, 6, 1))), [D(2026, 12, 25), D(2027, 12, 25), D(2028, 12, 25)])

    def test_a_yearly_range_over_new_year(self):
        closed(D(2026, 12, 30), D(2027, 1, 2), repeats_yearly=True)
        self.assertEqual(sorted(closed_days(D(2029, 1, 1), D(2029, 1, 31))), [D(2029, 1, 1), D(2029, 1, 2)])

    def test_february_29_falls_on_the_28th_in_other_years(self):
        closed(D(2028, 2, 29), repeats_yearly=True)
        self.assertEqual(sorted(closed_days(D(2028, 1, 1), D(2032, 12, 31))),
                         [D(2028, 2, 29), D(2029, 2, 28), D(2030, 2, 28), D(2031, 2, 28), D(2032, 2, 29)])

    def test_a_closed_day_wins_over_different_hours(self):
        hours = {"opens_at": datetime.time(9), "closes_at": datetime.time(12), "latest_start": datetime.time(9)}
        for day in (6, 9):
            DateException.objects.create(date=D(2027, 7, day), kind=DateException.Kind.HOURS, **hours)
        closed(D(2027, 7, 4), D(2027, 7, 7))
        found = exceptions_between(D(2027, 7, 6), D(2027, 7, 9))
        self.assertEqual({day: row.kind for day, row in found.items()}, {D(2027, 7, 6): "closed", D(2027, 7, 7): "closed", D(2027, 7, 9): "hours"})

    def test_the_check_refuses_every_day_of_a_range_and_a_repeat(self):
        first = open_day(10)
        closed(first, first + 2 * DAY, reason="Away")
        long_ago = add_months(open_day(20), -24)
        closed(long_ago, repeats_yearly=True)
        job = booking.job_to_place(booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1), first)
        for day in (first, first + DAY, first + 2 * DAY):
            self.assertIn("Open day: Closed: Away", [str(reason) for reason in availability.check(job, local(day))])
        self.assertIn("Open day: Closed on this date", [str(reason) for reason in availability.check(job, local(add_months(long_ago, 24)))])
        days = availability.open_times(job, first, first + 2 * DAY)
        self.assertEqual([slot for day in days for slot in day.open_slots], [])


class TheListTests(ClosedDaysTestCase):
    def test_a_range_with_a_note_that_repeats_is_saved_shown_and_logged(self):
        first = open_day(12)
        last = first + 2 * DAY
        page = self.add(first, last_date=last.isoformat(), repeats_yearly="on", reason="Family", customer_note="a holiday")
        entry = DateException.objects.get()
        self.assertEqual((entry.date, entry.last_date, entry.repeats_yearly, entry.reason, entry.customer_note),
                         (first, last, True, "Family", "a holiday"))
        self.assertContains(page, "are closed all day, every year")
        self.assertContains(page, "Closed every year · Family · Website: a holiday")
        self.client.post(reverse("date-exception-delete", args=[entry.pk]))
        logged = DateException.history.order_by("history_id")
        self.assertEqual([(row.history_type, row.history_user, row.history_change_reason) for row in logged],
                         [("+", self.owner_user, "Set in the control app"), ("-", self.owner_user, "Removed in the control app")])

    def test_the_reason_for_customers_is_only_the_reason(self):
        page = self.client.get(reverse("scheduling-settings")).content.decode()
        self.assertIn("Reason for customers</label>", page)
        self.assertNotIn("Customer note", page)
        # The finished sentence goes right under the field (app.js writes it).
        after = page[page.index("Such as Christmas. The website writes the sentence."):]
        self.assertLess(after.index("data-closed-sentence"), after.index("Add day"))
        # The whole phrase, typed out of habit, is saved as the reason.
        self.add(open_day(12), customer_note="Closed for New Year’s Day")
        self.assertEqual(DateException.objects.get().customer_note, "New Year’s Day")

    def test_a_closure_under_way_and_a_yearly_one_stay_listed_and_can_change(self):
        today = timezone.localdate()
        trip = closed(today - DAY, today + DAY)
        yearly = closed(today - 400 * DAY, repeats_yearly=True)
        closed(today - DAY * 9, today - DAY * 7)
        rows = self.client.get(reverse("scheduling-settings")).context["exceptions"]
        self.assertEqual([row["exception"] for row in rows], [trip, yearly])
        self.add(trip.date, last_date=(today + 2 * DAY).isoformat())
        self.add(yearly.date, repeats_yearly="on", reason="Reworded")
        trip.refresh_from_db()
        yearly.refresh_from_db()
        self.assertEqual((trip.last_date, yearly.reason, DateException.objects.count()), (today + 2 * DAY, "Reworded", 3))

    def test_what_the_form_refuses(self):
        today, day = timezone.localdate(), open_day(10)
        covering = closed(day, day + 2 * DAY)
        hours = {"kind": "hours", "opens_at": "09:00", "closes_at": "15:00", "latest_start": "10:00"}
        for name, date, values, words in (
            ("a last day before the first", day + 9 * DAY, {"last_date": day.isoformat()}, "The last day comes after the first."),
            ("a range of over a year", day + 9 * DAY, {"last_date": (day + 400 * DAY).isoformat()}, "Pick a last day within a year."),
            ("a new date in the past", today - DAY, {"last_date": day.isoformat()}, "Pick today or a later date."),
            ("other hours on a closed day", day + DAY, hours, "Another entry closes that date."),
        ):
            with self.subTest(name):
                self.assertContains(self.add(date, **values), words)
        self.assertEqual(DateException.objects.get(), covering)

    def test_a_day_with_different_hours_stays_one_date(self):
        day = open_day(10)
        self.add(day, kind="hours", opens_at="09:00", closes_at="15:00", latest_start="10:00", last_date=(day + DAY).isoformat(),
                 repeats_yearly="on", customer_note="Short day")
        entry = DateException.objects.get()
        self.assertEqual((entry.kind, entry.last_date, entry.repeats_yearly, entry.customer_note), ("hours", None, False, ""))

    def test_only_a_manager_changes_the_list(self):
        self.assertEqual(self.add(open_day(10), client=self.staff).status_code, 403)
        entry = closed(open_day(10))
        self.assertEqual(self.staff.post(reverse("date-exception-delete", args=[entry.pk])).status_code, 403)
        self.assertTrue(DateException.objects.exists())

    def test_the_schedule_shows_every_day_of_a_range(self):
        first = open_day(8)
        entry = closed(first, first + 2 * DAY, reason="Away")
        page = self.client.get(reverse("schedule"), {"view": "list", "date": first.isoformat()})
        for n in range(3):
            self.assertContains(page, f"{reverse('schedule-closed-date', args=[entry.pk])}?date={first + n * DAY}")
        detail = self.client.get(reverse("schedule-closed-date", args=[entry.pk]), {"date": str(first + DAY)})
        self.assertEqual((detail.context["first_day"], detail.context["last_day"], detail.context["back_date"]), (first, first + 2 * DAY, first + DAY))

    def test_update_manually_reads_exactly_as_worded(self):
        html = self.client.get(reverse("scheduling-settings")).content.decode()
        fold = html[html.index('id="exceptions"'):html.index("Setup and breakdown")]
        section = fold[fold.index('<section class="update-manually"'):fold.index("</section>")]
        self.assertGreater(fold.index("update-manually"), fold.index("Add day"))
        self.assertEqual(re.findall(r"<h3[^>]*>(.*?)</h3>", section), ["Update Manually"])
        items = [unescape(item) for item in re.findall(r"<li>(.*?)</li>", section)]
        self.assertEqual(items, [f"<strong>{name}</strong>: {words}" for name, words in UPDATE_MANUALLY])
        self.assertNotRegex(section, r"<(input|button|select|a)\b")


class BookedJobsTests(ClosedDaysTestCase):
    def setUp(self):
        super().setUp()
        self.first = open_day(10)
        self.job = self.job_on(self.first)

    def close(self, **values):
        return self.add(self.first - DAY, last_date=(self.first + DAY).isoformat(), **values)

    def test_a_booked_job_is_listed_and_on_alerts_with_move(self):
        self.assertEqual(self.alerts(), [])
        self.assertContains(self.close(reason="Away"), "1 booked job now falls outside the rules")
        affected = AffectedJob.objects.get()
        self.assertEqual(list(changes.waiting()), [affected])
        [item] = self.alerts()
        self.assertEqual((item.appointment_id, item.button, item.button_url), (self.job.pk, "Move", reverse("appointment-move", args=[self.job.pk])))
        page = self.client.get(reverse("alerts"))
        self.assertContains(page, "Booked, now closed")
        self.assertContains(page, item.button_url)
        # Nothing happens to the job by itself.
        start = self.job.scheduled_start
        self.job.refresh_from_db()
        self.assertEqual((self.job.scheduled_start, self.job.status), (start, "booked"))

    def test_the_alert_clears_when_the_job_is_moved(self):
        self.close()
        later = open_day((self.first - timezone.localdate()).days + 5)
        self.client.post(reverse("appointment-move", args=[self.job.pk]), {"start": f"{later}T08:00"})
        self.job.refresh_from_db()
        self.assertEqual((self.job.scheduled_start, self.alerts()), (local(later), []))

    def test_the_alert_clears_when_the_job_is_kept_and_stays_clear(self):
        self.close()
        affected = AffectedJob.objects.get()
        self.client.post(reverse("scheduling-change", args=[affected.change_id]), {f"keep-{affected.pk}": "on"})
        self.assertEqual(self.alerts(), [])
        # Rewording the entry, or closing the day twice over, asks nothing again.
        self.close(reason="Reworded")
        self.add(self.first)
        self.assertEqual((self.alerts(), AffectedJob.objects.count()), ([], 1))

    def test_the_alert_clears_when_the_job_is_canceled(self):
        self.close()
        self.client.post(reverse("appointment-cancel", args=[self.job.pk]), {"cancel": "customer"})
        self.job.refresh_from_db()
        self.assertEqual((self.job.status, self.alerts()), ("canceled", []))

    def test_the_alert_goes_with_the_closure_and_comes_back_once(self):
        self.close()
        self.client.post(reverse("date-exception-delete", args=[DateException.objects.get().pk]))
        self.assertEqual(self.alerts(), [])
        self.close()
        self.assertEqual(len(self.alerts()), 1)
        latest = AffectedJob.objects.latest("pk")
        self.client.post(reverse("scheduling-change", args=[latest.change_id]), {f"keep-{latest.pk}": "on"})
        self.assertEqual(self.alerts(), [])

    def test_a_job_other_rules_leave_out_is_not_a_closed_day_alert(self):
        change = changes.SettingsChange.objects.create(summary="Invented")
        AffectedJob.objects.create(change=change, appointment=self.job, rules_broken=[f"Open day: {self.first:%A} is a closed day"])
        self.assertEqual((changes.waiting().count(), self.alerts()), (1, []))

    def test_move_wins_over_the_jobs_other_alerts(self):
        type(self.job).objects.filter(pk=self.job.pk).update(confirmation="unconfirmed", unconfirmed_reason="call")
        self.close()
        [item] = [item for item in action_items.items() if item.appointment_id == self.job.pk]
        self.assertEqual((item.kind, item.button, item.also), ("closed_day", "Move", ["Call to confirm"]))

    def test_a_closed_day_takes_a_job_only_with_a_managers_reason(self):
        self.close(reason="Away")
        day = self.first + DAY
        link = reverse("appointment-new", args=[self.customer.pk])
        booked = type(self.job).objects.count
        self.staff.post(link, self.booking_data(day, override_reason="Invented"))
        self.client.post(link, self.booking_data(day))
        self.assertEqual(booked(), 1)
        self.client.post(link, self.booking_data(day, override_reason="An invented favor"))
        self.assertEqual(booked(), 2)
        override = RuleOverride.objects.get()
        self.assertEqual((override.reason, override.made_by), ("An invented favor", self.owner_user))
        self.assertIn("Closed: Away", override.rules_broken)
        # Booked there on purpose: nothing to settle.
        self.assertEqual([item.appointment_id for item in self.alerts()], [self.job.pk])


class RebuildTests(ClosedDaysTestCase):
    def rebuilds(self, act):
        with mock.patch("control.scheduling_views.request_rebuild") as rebuild, self.captureOnCommitCallbacks(execute=True):
            act()
        return rebuild.call_count

    def test_a_note_added_changed_or_removed_rebuilds_the_website(self):
        day = open_day(10)
        self.assertEqual(self.rebuilds(lambda: self.add(day, reason="Private only")), 0)
        self.assertEqual(self.rebuilds(lambda: self.add(day, customer_note="Closed")), 1)
        self.assertEqual(self.rebuilds(lambda: self.add(day, customer_note="Closed", last_date=(day + DAY).isoformat())), 1)
        self.assertEqual(self.rebuilds(lambda: self.add(day)), 1)
        self.assertEqual(self.rebuilds(lambda: self.add(day)), 0)
        remove = lambda: self.client.post(reverse("date-exception-delete", args=[DateException.objects.get().pk]))  # noqa: E731
        self.assertEqual(self.rebuilds(remove), 0)
        self.add(day, customer_note="Closed")
        self.assertEqual(self.rebuilds(remove), 1)

    def test_a_refused_save_rebuilds_nothing(self):
        day = open_day(10)
        self.assertEqual(self.rebuilds(lambda: self.add(day, customer_note="Closed", last_date=(day - DAY).isoformat())), 0)

    def test_the_note_has_a_length(self):
        form = DateExceptionForm({"date": open_day(10).isoformat(), "kind": "closed", "customer_note": "x" * 121})
        self.assertIn("customer_note", form.errors)


class DaysAlreadyOnTheListTests(TransactionTestCase):
    """Migration 0012 leaves every day on the list as it was."""

    def migrate(self, name):
        executor = MigrationExecutor(connection)
        executor.migrate([("scheduling", name)])
        return MigrationExecutor(connection).loader.project_state([("scheduling", name)]).apps

    def test_they_stay_closed_one_date_each(self):
        latest = [key for key in MigrationExecutor(connection).loader.graph.leaf_nodes("scheduling")]
        try:
            old = self.migrate("0011_two_scheduling_windows").get_model("scheduling", "DateException")
            old.objects.create(date=D(2027, 11, 25), kind="closed", reason="Thanksgiving")
            old.objects.create(date=D(2027, 11, 26), kind="hours", opens_at=datetime.time(9), closes_at=datetime.time(12), latest_start=datetime.time(9))
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(latest)
        found = exceptions_between(D(2027, 11, 20), D(2027, 11, 30))
        self.assertEqual({day: row.kind for day, row in found.items()}, {D(2027, 11, 25): "closed", D(2027, 11, 26): "hours"})
        entry = found[D(2027, 11, 25)]
        self.assertEqual((entry.last_date, entry.repeats_yearly, entry.reason, entry.customer_note), (None, False, "Thanksgiving", ""))
        self.assertEqual(closed_days(D(2028, 11, 1), D(2028, 11, 30)), {})

    def test_a_saved_note_keeps_only_its_reason(self):
        latest = [key for key in MigrationExecutor(connection).loader.graph.leaf_nodes("scheduling")]
        notes = ["Closed for Christmas", "closed for  the holidays", "Family wedding", "Closed for", "We are closed for July 4", ""]
        try:
            old = self.migrate("0012_closed_ranges_and_notes").get_model("scheduling", "DateException")
            for n, note in enumerate(notes):
                old.objects.create(date=D(2027, 3, 1 + n), kind="closed", customer_note=note)
        finally:
            MigrationExecutor(connection).migrate(latest)
        self.assertEqual([entry.customer_note for entry in DateException.objects.order_by("date")],
                         ["Christmas", "the holidays", "Family wedding", "", "We are closed for July 4", ""])
