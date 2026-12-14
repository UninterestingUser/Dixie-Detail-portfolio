"""The two scheduling windows in the control app (decision 0172): booking
between the website's window and the control app's needs no override, past
the control app's needs a manager's reason, Check availability runs to the
control app's, and the settings form keeps the control app's the longer."""

import datetime
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment, RecurringSeries
from scheduling.models import CONTROL_APP, OpenWeekday, RuleOverride, SchedulingSettings, add_months

from .fixtures import JobsTestCase, open_day
from . import test_availability


def set_windows(website=(30, "days"), control_app=(13, "months")):
    settings = SchedulingSettings.get()
    settings.website_window, settings.website_window_unit = website
    settings.control_app_window, settings.control_app_window_unit = control_app
    settings.save()
    return settings


def weekday_past(day):
    """The first Monday to Saturday after day."""
    day += datetime.timedelta(days=1)
    return day + datetime.timedelta(days=1) if day.weekday() == 6 else day


class ControlAppBookingTests(JobsTestCase):
    def setUp(self):
        super().setUp()
        set_windows()

    def post(self, data):
        return self.client.post(reverse("appointment-new", args=[self.customer.pk]), data)

    def test_a_booking_between_the_two_windows_needs_no_override(self):
        day = open_day(60)  # past the website's 30 days, inside the control app's 13 months
        response = self.post(self.booking_data(day))
        appointment = Appointment.objects.get()
        self.assertRedirects(response, reverse("appointment", args=[appointment.pk]))
        self.assertFalse(RuleOverride.objects.exists())

    def test_past_the_control_app_window_a_manager_books_with_a_reason(self):
        last = add_months(timezone.localdate(), 13)
        data = self.booking_data(weekday_past(last))
        page = self.post(data)
        self.assertContains(page, f"Past the control app scheduling window: bookings go up to 13 months ahead, to {last:%a %b %-d}")
        self.assertFalse(Appointment.objects.exists())
        self.post({**data, "override_reason": "Booked a year out at the customer's request"})
        override = RuleOverride.objects.get()
        self.assertEqual((override.reason, override.made_by), ("Booked a year out at the customer's request", self.owner_user))
        self.assertTrue(any(text.startswith("Past the control app scheduling window") for text in override.rules_broken))

    def test_past_the_control_app_window_a_non_manager_cant_book(self):
        self.client.force_login(self.helper_user)
        data = self.booking_data(weekday_past(add_months(timezone.localdate(), 13)), override_reason="Customer asked")
        page = self.post(data)
        self.assertContains(page, "Past the control app scheduling window")
        self.assertNotContains(page, 'name="override_reason"')
        self.assertFalse(Appointment.objects.exists())

    def test_a_twelve_visit_monthly_series_inside_the_window_books_with_no_override(self):
        # Every weekday open, so only the windows can stand in a visit's way.
        OpenWeekday.objects.filter(weekday=6).update(is_open=True, opens_at=datetime.time(8), closes_at=datetime.time(18),
                                                     latest_start=datetime.time(9))
        data = self.booking_data(open_day(14), service=self.monthly.pk, condition_level="", repeat="monthly", visits="12", time="09:00")
        response = self.post(data)
        series = RecurringSeries.objects.get()
        visits = list(series.appointments.order_by("scheduled_start"))
        self.assertRedirects(response, reverse("appointment", args=[visits[0].pk]))
        self.assertEqual(len(visits), 12)
        self.assertFalse(RuleOverride.objects.exists())
        # The last visit is past the website's window.
        self.assertGreater(timezone.localtime(visits[-1].scheduled_start).date(), timezone.localdate() + datetime.timedelta(days=30))

    def test_moving_a_job_between_the_two_windows_needs_no_override(self):
        self.post(self.booking_data(open_day(14)))
        appointment = Appointment.objects.get()
        day = open_day(200)
        self.client.post(reverse("appointment-edit", args=[appointment.pk]), self.booking_data(day, crew_size="1"))
        appointment.refresh_from_db()
        self.assertEqual(timezone.localtime(appointment.scheduled_start).date(), day)
        self.assertFalse(RuleOverride.objects.exists())


class CheckAvailabilityWindowTests(test_availability.AvailabilityTestCase):
    def test_check_availability_runs_to_the_control_app_window(self):
        set_windows(website=(10, "days"), control_app=(45, "days"))
        rows = self.rows(self.search())
        self.assertEqual(len(rows), 46)
        last = SchedulingSettings.get().last_bookable_date(timezone.localdate(), CONTROL_APP)
        self.assertEqual(last, timezone.localdate() + datetime.timedelta(days=45))


class WindowSettingsTests(JobsTestCase):
    def form_data(self, **changes):
        """The settings form as saved, with changes."""
        settings = SchedulingSettings.get()
        data = {name: getattr(settings, name) for name in (
            "lead_time", "lead_time_unit", "website_window", "website_window_unit", "control_app_window",
            "control_app_window_unit", "setup_minutes_one_person", "breakdown_minutes_one_person",
            "time_on_site_rounding_minutes", "minimum_gap_minutes", "round_start_up_to_minutes", "time_off_buffer_minutes",
            "time_off_check_minutes", "stale_copy_warning_minutes", "leave_buffer_minutes", "drive_change_note_minutes",
            "unconfirmed_per_number", "unconfirmed_new_customers", "unconfirmed_banner_hours")}
        data["drive_refresh_time"] = settings.drive_refresh_time.strftime("%H:%M")
        for row in OpenWeekday.objects.filter(is_open=True):
            data[f"day{row.weekday}-is_open"] = "on"
            for name in ("opens_at", "closes_at", "latest_start"):
                data[f"day{row.weekday}-{name}"] = getattr(row, name).strftime("%H:%M")
        data.update(changes)
        return data

    def save(self, **changes):
        return self.client.post(reverse("scheduling-settings"), self.form_data(**changes))

    def test_both_windows_are_saved_with_history(self):
        with mock.patch("control.scheduling_views.request_rebuild") as rebuild, self.captureOnCommitCallbacks(execute=True):
            self.save(website_window=60, control_app_window=13, control_app_window_unit="months")
        settings = SchedulingSettings.get()
        self.assertEqual((settings.website_window, settings.control_app_window, settings.control_app_window_unit), (60, 13, "months"))
        latest = settings.history.first()
        self.assertEqual((latest.website_window, latest.control_app_window, latest.history_user), (60, 13, self.owner_user))
        rebuild.assert_called_once_with("website scheduling window changed")

    def test_the_website_is_rebuilt_only_when_its_window_changes(self):
        with mock.patch("control.scheduling_views.request_rebuild") as rebuild, self.captureOnCommitCallbacks(execute=True):
            self.save(control_app_window=6, control_app_window_unit="months")
        self.assertEqual(SchedulingSettings.get().control_app_window, 6)
        rebuild.assert_not_called()

    def test_the_control_app_window_cant_be_shorter_than_the_websites(self):
        page = self.save(website_window=60, control_app_window=45)
        self.assertContains(page, "The control app window can&#x27;t be shorter than the website window, 60 days.")
        self.assertEqual(SchedulingSettings.get().website_window, 90)

    def test_in_months_against_days_the_shortest_reach_counts(self):
        page = self.save(website_window=90, control_app_window=3, control_app_window_unit="months")
        self.assertContains(page, "From some dates 3 months reach only 89 days ahead.")
        self.save(website_window=89, control_app_window=3, control_app_window_unit="months")
        self.assertEqual(SchedulingSettings.get().control_app_window_unit, "months")

    def test_each_window_must_reach_past_the_lead_time(self):
        page = self.save(lead_time=5, website_window=3, control_app_window=4)
        self.assertContains(page, "The window ends before the lead time allows a booking.", count=2)
