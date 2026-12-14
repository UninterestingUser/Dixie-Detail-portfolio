"""The scheduling settings, the availability check's six conditions, the
manager override and settings changes (decisions 0056 and 0158); Check
availability is tested in control/test_availability.py."""

import datetime
import time
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment
from control.fixtures import JobsTestCase, open_day
from customers.models import Address
from geo.drive import Drive
from pricebook.models import Service
from vehicles.models import Vehicle, VehicleClass

from . import availability
from .availability import Job, check, open_times
from .models import (
    CONTROL_APP, AffectedJob, DateException, OpenWeekday, SchedulingSettings, TimeOffEvent, add_months, launch_rules, window_spans,
)

UTC = datetime.timezone.utc


def eastern(day, hour, minute=0, fold=0):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time(hour, minute)).replace(fold=fold))


# A Tuesday, and "now" a week before it, so the day is after the lead time
# and inside the scheduling window.
TUESDAY = datetime.date(2026, 12, 8)
NOW = eastern(datetime.date(2026, 12, 1), 12)


def rules_text(reasons):
    return [str(reason) for reason in reasons]


class SchedulingTestCase(JobsTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.motorcycle = Service.objects.get(name="Motorcycle Detail")
        cls.motorcycles = VehicleClass.objects.get(name="Motorcycles")
        cls.bike = Vehicle.objects.create(customer=cls.customer, year=2020, make="Honda", model="Gold Wing", vehicle_class=cls.motorcycles)
        cls.second = Address.objects.create(customer=cls.customer, line1="200 Sample Rd", city="Calhoun", state="TN", zip_code="37309")

    def setUp(self):
        super().setUp()
        SchedulingSettings.get()  # seeded from data/booking-rules.yaml

    def settings(self, **values):
        row = SchedulingSettings.get()
        for name, value in values.items():
            setattr(row, name, value)
        row.save()
        return row

    def book(self, service, start, minutes=None, address=None, status=Appointment.Status.BOOKED):
        """Book a job, with its time on site set to minutes when given."""
        if service == self.motorcycle:
            inputs = booking.JobInputs(service, self.motorcycles)
            vehicle = self.bike
        else:
            inputs = booking.JobInputs(service, self.crossover, self.two_rows, 1)
            vehicle = self.vehicle
        appointment = booking.book(self.customer, vehicle, start, inputs, address=address)
        if minutes is not None:
            setup = appointment.setup_minutes
            appointment.service_minutes = minutes - setup - appointment.breakdown_minutes
            appointment.save()
        if status != Appointment.Status.BOOKED:
            appointment.status = status
            appointment.save()
        return appointment

    def job(self, service=None, minutes=180, point=None):
        service = service or self.monthly
        return Job(minutes, service.pk, service.name, point)

    def located(self, address, latitude, longitude):
        address.latitude, address.longitude = Decimal(latitude), Decimal(longitude)
        address.save()
        return address.point


class SettingsSeedTests(SchedulingTestCase):
    def test_the_settings_are_seeded_from_booking_rules(self):
        rules = launch_rules()
        row = SchedulingSettings.get()
        self.assertEqual(
            (row.lead_time, row.lead_time_unit, row.website_window, row.website_window_unit, row.control_app_window,
             row.control_app_window_unit, row.setup_minutes_one_person, row.breakdown_minutes_one_person, row.minimum_gap_minutes,
             row.round_start_up_to_minutes, row.time_off_buffer_minutes),
            (rules["lead_time"]["amount"], "days", rules["website_scheduling_window"]["amount"], "days",
             rules["control_app_scheduling_window"]["amount"], "days", 30, 30, 60, 15, 0),
        )
        self.assertEqual((row.lead_time, row.website_window, row.control_app_window), (2, 90, 90))
        self.assertEqual(row.round_start_up_to_minutes, 15)  # confirmed by the owner on 2026-11-04 (decision 0093)
        days = list(OpenWeekday.objects.order_by("weekday"))
        self.assertEqual([day.is_open for day in days], [True] * 6 + [False])
        self.assertEqual((days[0].opens_at, days[0].latest_start), (datetime.time(8), datetime.time(9)))
        self.assertEqual((days[5].opens_at, days[5].closes_at), (datetime.time(8), datetime.time(18)))

    def test_setup_and_breakdown_come_from_the_settings(self):
        from core.scheduling import time_on_site

        self.assertEqual(time_on_site(300, 1).total_minutes, 360)
        self.settings(setup_minutes_one_person=60)
        self.assertEqual(time_on_site(300, 1).setup_minutes, 60)
        self.assertEqual(time_on_site(300, 1).total_minutes, 390)


class OpenDayTests(SchedulingTestCase):
    """Condition 1."""

    def test_a_launch_weekday_is_open_at_its_start_times(self):
        day = open_times(self.job(), TUESDAY, TUESDAY, now=NOW)[0]
        self.assertEqual([slot.local_time for slot in day.open_slots], [datetime.time(8), datetime.time(8, 30), datetime.time(9)])

    def test_sunday_is_closed(self):
        sunday = TUESDAY - datetime.timedelta(days=2)
        day = open_times(self.job(), sunday, sunday, now=NOW)[0]
        self.assertEqual((rules_text(day.reasons), day.slots), (["Open day: Sunday is a closed day"], []))

    def test_a_date_exception_closes_the_day(self):
        DateException.objects.create(date=TUESDAY, kind=DateException.Kind.CLOSED, reason="Family wedding")
        self.assertEqual(rules_text(check(self.job(), eastern(TUESDAY, 8), now=NOW)), ["Open day: Closed: Family wedding"])

    def test_an_all_day_time_off_event_closes_every_day_it_covers(self):
        TimeOffEvent.objects.create(event_id="invented-1", summary="Vacation", all_day=True, first_date=TUESDAY,
                                    last_date=TUESDAY + datetime.timedelta(days=1), copied_at=NOW)
        days = open_times(self.job(), TUESDAY, TUESDAY + datetime.timedelta(days=2), now=NOW)
        self.assertEqual([bool(day.open_slots) for day in days], [False, False, True])
        self.assertIn("Open day: Time Off all day: Vacation", rules_text(days[0].reasons))

    def test_the_lead_time_and_the_scheduling_window_in_days(self):
        today = timezone.localdate(NOW)
        days = open_times(self.job(), today, today + datetime.timedelta(days=92), now=NOW)
        open_dates = [day.date for day in days if day.open_slots]
        self.assertEqual(open_dates[0], today + datetime.timedelta(days=2))  # no same-day or next-day booking
        self.assertEqual(open_dates[-1], today + datetime.timedelta(days=90))
        self.assertTrue(rules_text(days[1].reasons)[0].startswith("Open day: Too soon: bookings need 2 days' notice"))
        self.assertTrue(rules_text(days[91].reasons)[0].startswith(
            "Open day: Past the website scheduling window: bookings go up to 90 days ahead"))

    def test_the_lead_time_turns_over_at_midnight_eastern(self):
        # 11:59 PM Eastern on Monday is already Tuesday in UTC. The lead time
        # in days still counts from Monday, so Wednesday is open.
        monday, wednesday = TUESDAY - datetime.timedelta(days=1), TUESDAY + datetime.timedelta(days=1)
        before_midnight = eastern(monday, 23, 59)
        self.assertEqual(before_midnight.astimezone(UTC).date(), TUESDAY)
        self.assertEqual(check(self.job(), eastern(wednesday, 8), now=before_midnight), [])
        after_midnight = eastern(TUESDAY, 0, 1)
        self.assertEqual(rules_text(check(self.job(), eastern(wednesday, 8), now=after_midnight)),
                         ["Open day: Too soon: bookings need 2 days' notice, so the first date is Thu Dec 10"])

    def test_a_lead_time_in_hours_counts_from_the_moment_of_booking(self):
        self.settings(lead_time=20, lead_time_unit="hours")
        # Monday at 12:30 PM: 20 hours on is Tuesday at 8:30 AM.
        now = eastern(TUESDAY - datetime.timedelta(days=1), 12, 30)
        day = open_times(self.job(), TUESDAY, TUESDAY, now=now)[0]
        self.assertEqual([slot.local_time for slot in day.open_slots], [datetime.time(8, 30), datetime.time(9)])
        self.assertEqual(rules_text(check(self.job(), eastern(TUESDAY, 8), now=now)),
                         ["Open day: Too soon: bookings need 20 hours' notice, so the first start is Tue Dec 8, 8:30 AM"])
        # The day before is too soon all day.
        monday = open_times(self.job(), TUESDAY - datetime.timedelta(days=1), TUESDAY - datetime.timedelta(days=1), now=now)[0]
        self.assertEqual(monday.open_slots, [])
        self.assertTrue(rules_text(monday.reasons)[0].startswith("Open day: Too soon"))
        # Same-day booking: 2 hours ahead.
        self.settings(lead_time=2)
        self.assertEqual(check(self.job(), eastern(TUESDAY, 9), now=eastern(TUESDAY, 7)), [])

    def test_a_scheduling_window_in_months_is_the_same_date_months_ahead(self):
        self.settings(website_window=3, website_window_unit="months")
        today = timezone.localdate(NOW)  # Tue Dec 1, 2026
        last = datetime.date(2027, 3, 1)
        self.assertEqual(add_months(today, 3), last)
        self.assertEqual(check(self.job(), eastern(last, 8), now=NOW), [])
        self.assertEqual(rules_text(check(self.job(), eastern(last + datetime.timedelta(days=1), 8), now=NOW)),
                         ["Open day: Past the website scheduling window: bookings go up to 3 months ahead, to Mon Mar 1"])
        self.assertEqual(add_months(datetime.date(2027, 1, 31), 1), datetime.date(2027, 2, 28))
        self.assertEqual(add_months(datetime.date(2027, 11, 30), 3), datetime.date(2028, 2, 29))


class StartTimeTests(SchedulingTestCase):
    """Condition 2: the first job of a day starts every half hour from Open to Latest start."""

    def test_a_time_off_the_half_hours_is_closed(self):
        self.assertEqual(rules_text(check(self.job(), eastern(TUESDAY, 10), now=NOW)),
                         ["Start times: 10:00 AM is not a start time on Tuesdays: the first job starts every half hour from 8:00 AM to 9:00 AM"])
        self.assertEqual([r.rule for r in check(self.job(), eastern(TUESDAY, 8, 15), now=NOW)], ["start_time"])

    def test_start_times_from_open_and_latest_start(self):
        OpenWeekday.objects.filter(weekday=5).update(opens_at=datetime.time(8), latest_start=datetime.time(10))
        saturday = TUESDAY + datetime.timedelta(days=4)
        day = open_times(self.job(), saturday, saturday, now=NOW)[0]
        self.assertEqual([slot.local_time for slot in day.open_slots],
                         [datetime.time(8), datetime.time(8, 30), datetime.time(9), datetime.time(9, 30), datetime.time(10)])
        OpenWeekday.objects.filter(weekday=5).update(opens_at=datetime.time(9), latest_start=datetime.time(9))
        day = open_times(self.job(), saturday, saturday, now=NOW)[0]
        self.assertEqual([slot.local_time for slot in day.open_slots], [datetime.time(9)])

    def test_different_hours_have_their_own_open_and_latest_start(self):
        DateException.objects.create(date=TUESDAY, kind=DateException.Kind.HOURS, opens_at=datetime.time(10),
                                     closes_at=datetime.time(15), latest_start=datetime.time(11))
        day = open_times(self.job(), TUESDAY, TUESDAY, now=NOW)[0]
        self.assertEqual([slot.local_time for slot in day.open_slots], [datetime.time(10), datetime.time(10, 30), datetime.time(11)])
        self.assertEqual(rules_text(check(self.job(), eastern(TUESDAY, 9), now=NOW)),
                         ["Start times: 9:00 AM is not a start time on this date: the first job starts every half hour from 10:00 AM to 11:00 AM"])


class TimeOffTests(SchedulingTestCase):
    """Condition 3."""

    def setUp(self):
        super().setUp()
        TimeOffEvent.objects.create(event_id="invented-2", summary="Dentist", starts_at=eastern(TUESDAY, 11), ends_at=eastern(TUESDAY, 12), copied_at=NOW)

    def test_a_timed_event_blocks_only_its_own_time(self):
        self.assertEqual(rules_text(check(self.job(minutes=240), eastern(TUESDAY, 8), now=NOW)),
                         ["Time Off: Overlaps Dentist, 11:00 AM to 12:00 PM"])
        # Three hours from 8:00 ends at 11:00, as the event starts.
        self.assertEqual(check(self.job(minutes=180), eastern(TUESDAY, 8), now=NOW), [])

    def test_the_buffer_setting(self):
        self.settings(time_off_buffer_minutes=30)
        self.assertEqual([r.rule for r in check(self.job(minutes=180), eastern(TUESDAY, 8), now=NOW)], ["time_off"])
        self.assertEqual(check(self.job(minutes=150), eastern(TUESDAY, 8), now=NOW), [])


class TwoJobsTests(SchedulingTestCase):
    """Condition 4: a day holds at most two jobs, of any services, when both
    fit (decision 0158). With a 3-hour first job at 8:00 and no locations,
    a second starts at 11:00 plus the 60-minute minimum buffer: 12:00."""

    def later(self, service, minutes=180, hour=12, minute=0):
        return check(self.job(service, minutes), eastern(TUESDAY, hour, minute), now=NOW)

    def test_a_second_job_of_each_kind_fits(self):
        services = (self.full_detail, self.monthly, self.motorcycle, Service.objects.get(name="Exterior Only"))
        for first in services:
            for second in services:
                with self.subTest(first=first.name, second=second.name):
                    booked = self.book(first, eastern(TUESDAY, 8), minutes=180)
                    self.assertEqual(self.later(second), [])
                    day = open_times(self.job(second), TUESDAY, TUESDAY, now=NOW)[0]
                    self.assertEqual([slot.local_time for slot in day.open_slots], [datetime.time(12)])
                    booked.delete()

    def test_a_second_job_of_each_kind_that_runs_past_close_does_not_fit(self):
        for first in (self.full_detail, self.monthly, self.motorcycle):
            for second in (self.full_detail, self.monthly, self.motorcycle):
                with self.subTest(first=first.name, second=second.name):
                    booked = self.book(first, eastern(TUESDAY, 8), minutes=180)
                    # From 12:00, 6 hours ends at 6:00 PM, at Close; 6.25 hours doesn't fit.
                    self.assertEqual(self.later(second, minutes=360), [])
                    self.assertEqual([r.rule for r in self.later(second, minutes=375)], ["closing"])
                    day = open_times(self.job(second, 375), TUESDAY, TUESDAY, now=NOW)[0]
                    self.assertEqual(day.open_slots, [])
                    booked.delete()

    def test_the_latest_start_applies_only_to_the_first_job(self):
        self.book(self.full_detail, eastern(TUESDAY, 8), minutes=180)
        self.assertEqual(self.later(self.full_detail, hour=14), [])  # long after 9:00, the Latest start
        self.assertEqual([r.rule for r in self.later(self.full_detail, hour=14, minute=5)], ["start_time"])  # off the 15-minute step

    def test_not_a_third(self):
        self.book(self.monthly, eastern(TUESDAY, 8), minutes=120)
        self.book(self.motorcycle, eastern(TUESDAY, 11), minutes=120)
        reasons = check(self.job(self.motorcycle, 60), eastern(TUESDAY, 15), now=NOW)
        self.assertEqual(rules_text(reasons), ["Two jobs a day: The day already has 2 jobs; a day holds at most 2"])
        day = open_times(self.job(self.motorcycle, 60), TUESDAY, TUESDAY, now=NOW)[0]
        self.assertEqual(day.open_slots, [])

    def test_a_full_day_first_job_blocks_a_second(self):
        self.book(self.full_detail, eastern(TUESDAY, 8), minutes=8 * 60)  # to 4:00 PM, so a second could start at 5:00 PM
        day = open_times(self.job(self.motorcycle, 90), TUESDAY, TUESDAY, now=NOW)[0]
        self.assertEqual(day.open_slots, [])
        self.assertEqual(rules_text(check(self.job(self.motorcycle, 90), eastern(TUESDAY, 17), now=NOW)),
                         ["Closing time: With 2 jobs the day would run to 6:30 PM, past closing at 6:00 PM; only a job alone may run past closing"])
        # The next day is still open.
        self.assertEqual(check(self.job(self.motorcycle, 90), eastern(TUESDAY + datetime.timedelta(days=1), 8), now=NOW), [])

    def test_a_canceled_job_does_not_count(self):
        self.book(self.full_detail, eastern(TUESDAY, 8), minutes=180, status=Appointment.Status.CANCELED)
        self.assertEqual(check(self.job(self.full_detail), eastern(TUESDAY, 8), now=NOW), [])


class GapTests(SchedulingTestCase):
    """Condition 5: the longer of the drive and the 60-minute minimum buffer, rounded up to the quarter hour."""

    def setUp(self):
        super().setUp()
        self.first_point = self.located(self.address, "35.161200", "-84.877000")
        self.second_point = self.located(self.second, "35.200000", "-84.800000")
        # An 8:00 Monthly Maintenance job of 3 hours on site, ending at 11:00.
        self.first = self.book(self.monthly, eastern(TUESDAY, 8), minutes=180, address=self.address)

    def drive(self, minutes):
        return mock.patch.object(availability.drive, "drive_time", return_value=Drive(minutes, 1000, False, "google"))

    def placed_start(self, minutes):
        with self.drive(minutes):
            day = open_times(self.job(point=self.second_point), TUESDAY, TUESDAY, now=NOW)[0]
        return [slot for slot in day.slots if slot.placed_after][0]

    def test_a_drive_longer_than_the_minimum_sets_the_buffer(self):
        slot = self.placed_start(72)  # 11:00 + 72 minutes = 12:12, rounded up to 12:15
        self.assertEqual((slot.local_time, slot.is_open, slot.placed_after), (datetime.time(12, 15), True, self.first.scheduled_start))
        # The 8:00 to 9:00 first-job times fall inside the first job.
        with self.drive(72):
            day = open_times(self.job(point=self.second_point), TUESDAY, TUESDAY, now=NOW)[0]
        self.assertEqual([s.local_time for s in day.open_slots], [datetime.time(12, 15)])
        self.assertEqual([r.rule for s in day.closed_slots for r in s.reasons], ["gap", "gap", "gap"])

    def test_the_drive_is_asked_from_the_first_address_leaving_at_its_end(self):
        with self.drive(42) as drive_time:
            check(self.job(point=self.second_point), eastern(TUESDAY, 12), now=NOW)
        origin, destination, departure = drive_time.call_args.args
        self.assertEqual((origin, destination, departure), (self.first_point, self.second_point, eastern(TUESDAY, 11)))

    def test_a_drive_shorter_than_the_minimum_leaves_the_60_minute_buffer(self):
        self.assertEqual(self.placed_start(42).local_time, datetime.time(12))
        self.assertEqual(self.placed_start(10).local_time, datetime.time(12))
        with self.drive(42):
            reasons = check(self.job(point=self.second_point), eastern(TUESDAY, 11, 45), now=NOW)
        self.assertIn("Job buffer window: Too close to the 8:00 AM job, which ends at 11:00 AM: the earliest start after it is 12:00 PM "
                      "(a 42-minute drive, so the 60-minute minimum buffer)", rules_text(reasons))
        self.settings(minimum_gap_minutes=30)
        self.assertEqual(self.placed_start(42).local_time, datetime.time(11, 45))

    def test_the_rounding(self):
        self.assertEqual(self.placed_start(61).local_time, datetime.time(12, 15))
        self.assertEqual(self.placed_start(75).local_time, datetime.time(12, 15))
        self.assertEqual(self.placed_start(76).local_time, datetime.time(12, 30))
        self.settings(round_start_up_to_minutes=1)
        self.assertEqual(self.placed_start(61).local_time, datetime.time(12, 1))

    def test_without_locations_the_buffer_is_the_minimum(self):
        day = open_times(self.job(), TUESDAY, TUESDAY, now=NOW)[0]
        self.assertEqual([slot.local_time for slot in day.open_slots], [datetime.time(12)])

    def test_the_owner_can_book_later_than_the_placed_start(self):
        with self.drive(42):
            self.assertEqual(check(self.job(point=self.second_point), eastern(TUESDAY, 13), now=NOW), [])
            self.assertEqual([r.rule for r in check(self.job(point=self.second_point), eastern(TUESDAY, 13, 5), now=NOW)], ["start_time"])

    def test_a_job_before_a_booked_one_leaves_the_gap_too(self):
        self.first.scheduled_start = eastern(TUESDAY, 12)
        self.first.save()
        with self.drive(20):
            # 8:00 + 3 hours = 11:00, + 60 minutes = 12:00, as the 12:00 job starts: fine.
            self.assertEqual(check(self.job(point=self.second_point), eastern(TUESDAY, 8), now=NOW), [])
            reasons = check(self.job(point=self.second_point), eastern(TUESDAY, 8, 30), now=NOW)
        self.assertEqual(rules_text(reasons), ["Job buffer window: Ends at 11:30 AM, too close to the 12:00 PM job, which would have to "
                                               "start at 12:30 PM or later (a 20-minute drive, so the 60-minute minimum buffer)"])


class ClosingTimeTests(SchedulingTestCase):
    """Condition 6."""

    def test_a_lone_job_may_run_past_closing(self):
        self.assertEqual(check(self.job(self.full_detail, minutes=11 * 60), eastern(TUESDAY, 9), now=NOW), [])

    def test_with_two_jobs_the_last_ends_by_closing(self):
        self.book(self.monthly, eastern(TUESDAY, 8), minutes=360)  # to 2:00 PM, so a second starts at 3:00
        self.assertEqual(check(self.job(minutes=180), eastern(TUESDAY, 15), now=NOW), [])  # ends at 6:00 PM
        self.assertEqual(rules_text(check(self.job(minutes=195), eastern(TUESDAY, 15), now=NOW)),
                         ["Closing time: With 2 jobs the day would run to 6:15 PM, past closing at 6:00 PM; only a job alone may run past closing"])

    def test_a_placed_start_at_or_after_closing_is_not_offered(self):
        self.book(self.monthly, eastern(TUESDAY, 8), minutes=600)  # to 6:00 PM
        day = open_times(self.job(), TUESDAY, TUESDAY, now=NOW)[0]
        self.assertFalse([slot for slot in day.slots if slot.placed_after])


class DaylightSavingTimeTests(SchedulingTestCase):
    """Start times are Eastern clock times; lengths of time are real minutes."""

    END = datetime.date(2027, 11, 7)  # a Sunday: clocks go back from 2:00 AM EDT to 1:00 AM EST
    START = datetime.date(2027, 3, 14)  # a Sunday: clocks go forward from 2:00 AM EST to 3:00 AM EDT

    def open_all_night(self, day, opens, latest):
        DateException.objects.create(date=day, kind=DateException.Kind.HOURS, opens_at=opens, closes_at=datetime.time(23), latest_start=latest)

    def test_the_day_daylight_saving_time_ends(self):
        now = eastern(self.END - datetime.timedelta(days=10), 12)
        self.open_all_night(self.END, datetime.time(0, 30), datetime.time(0, 30))
        # A 2-hour job from 12:30 AM EDT ends at 1:30 AM EST, after the clocks go back.
        first = self.book(self.motorcycle, eastern(self.END, 0, 30), minutes=120)
        self.assertEqual(first.ends_at.astimezone(UTC), datetime.datetime(2027, 11, 7, 6, 30, tzinfo=UTC))
        day = open_times(self.job(self.motorcycle, 120), self.END, self.END, now=now)[0]
        placed = [slot for slot in day.slots if slot.placed_after][0]
        # 1:30 AM EST + the 60-minute buffer = 2:30 AM EST, 3 real hours after the 12:30 AM EDT start.
        self.assertEqual(placed.start, datetime.datetime(2027, 11, 7, 7, 30, tzinfo=UTC))
        self.assertEqual((placed.local_time, placed.is_open), (datetime.time(2, 30), True))
        # A second job at 8:00 AM EST is fine too: the Latest start is only for the first.
        self.assertEqual(check(self.job(self.motorcycle, 120), eastern(self.END, 8), now=now), [])

    def test_a_weekday_start_time_keeps_its_clock_time_across_the_change(self):
        now = eastern(datetime.date(2027, 10, 20), 12)
        friday, monday = datetime.date(2027, 11, 5), datetime.date(2027, 11, 8)
        days = open_times(self.job(), friday, monday, now=now)
        self.assertEqual(days[0].open_slots[0].start, datetime.datetime(2027, 11, 5, 12, 0, tzinfo=UTC))  # 8:00 AM EDT
        self.assertEqual(days[3].open_slots[0].start, datetime.datetime(2027, 11, 8, 13, 0, tzinfo=UTC))  # 8:00 AM EST

    def test_a_start_time_the_clocks_skip(self):
        now = eastern(self.START - datetime.timedelta(days=10), 12)
        self.open_all_night(self.START, datetime.time(2), datetime.time(3))
        day = open_times(self.job(), self.START, self.START, now=now)[0]
        self.assertEqual([rules_text(slot.reasons) for slot in day.closed_slots],
                         [["Start times: 2:00 AM does not happen on Mar 14: the clocks go forward"],
                          ["Start times: 2:30 AM does not happen on Mar 14: the clocks go forward"]])
        self.assertEqual([slot.start for slot in day.open_slots], [datetime.datetime(2027, 3, 14, 7, 0, tzinfo=UTC)])  # 3:00 AM EDT


class NinetyDaysTests(SchedulingTestCase):
    def test_ninety_days_at_once_in_a_few_queries(self):
        for offset in range(2, 90, 3):
            day = TUESDAY + datetime.timedelta(days=offset)
            if day.weekday() != 6:
                self.book(self.monthly, eastern(day, 8), minutes=180)
        SchedulingSettings.get()
        started = time.monotonic()
        with CaptureQueriesContext(connection) as queries:
            days = open_times(self.job(), TUESDAY, TUESDAY + datetime.timedelta(days=89), now=NOW)
        self.assertEqual(len(days), 90)
        self.assertLessEqual(len(queries), 10)
        self.assertLess(time.monotonic() - started, 2)


class WebsiteBookingTests(SchedulingTestCase):
    """The website can only book an open time; it can never override."""

    def inputs(self):
        return booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1)

    def test_an_open_time_books_from_the_website(self):
        day = timezone.localdate() + datetime.timedelta(days=5)
        day += datetime.timedelta(days=1) if day.weekday() == 6 else datetime.timedelta()
        appointment = booking.book_online(self.customer, self.vehicle, eastern(day, 8), self.inputs(), address=self.address)
        self.assertEqual(appointment.source, Appointment.Source.WEBSITE)

    def test_a_second_job_books_from_the_website_after_the_buffer(self):
        day = timezone.localdate() + datetime.timedelta(days=5)
        day += datetime.timedelta(days=1) if day.weekday() == 6 else datetime.timedelta()
        self.book(self.monthly, eastern(day, 8), minutes=120)  # to 10:00, so a second may start at 11:00
        with self.assertRaises(booking.RulesBroken) as raised:
            booking.book_online(self.customer, self.vehicle, eastern(day, 10, 30), self.inputs(), address=self.address)
        self.assertIn("Too close to the 8:00 AM job", str(raised.exception))
        appointment = booking.book_online(self.customer, self.vehicle, eastern(day, 11), self.inputs(), address=self.address)
        self.assertEqual(appointment.source, Appointment.Source.WEBSITE)
        with self.assertRaises(booking.RulesBroken) as raised:
            booking.book_online(self.customer, self.vehicle, eastern(day, 16), self.inputs(), address=self.address)
        self.assertIn("a day holds at most 2", str(raised.exception))

    def test_a_closed_time_is_refused(self):
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)
        with self.assertRaises(booking.RulesBroken) as raised:
            booking.book_online(self.customer, self.vehicle, eastern(tomorrow, 10, 15), self.inputs())
        self.assertIn("Too soon", str(raised.exception))
        self.assertFalse(Appointment.objects.exists())


class TwoWindowsTests(SchedulingTestCase):
    """The website's scheduling window and the control app's (decision 0172)."""

    def setUp(self):
        super().setUp()
        self.settings(website_window=30, website_window_unit="days", control_app_window=13, control_app_window_unit="months")

    def test_each_channel_opens_days_to_the_end_of_its_own_window(self):
        today = timezone.localdate(NOW)  # Tue Dec 1, 2026
        last = today + datetime.timedelta(days=60)
        website = open_times(self.job(), today, last, now=NOW, channel=availability.WEBSITE)
        control_app = open_times(self.job(), today, last, now=NOW, channel=CONTROL_APP)
        self.assertEqual(max(day.date for day in website if day.open_slots), today + datetime.timedelta(days=30))
        self.assertEqual(max(day.date for day in control_app if day.open_slots), last)
        self.assertEqual(rules_text(website[31].reasons),
                         ["Open day: Past the website scheduling window: bookings go up to 30 days ahead, to Thu Dec 31"])

    def test_the_control_app_window_names_itself_and_its_last_date(self):
        past = datetime.date(2028, 1, 3)  # a Monday past Sat Jan 1, 2028
        self.assertEqual(rules_text(check(self.job(), eastern(past, 8), now=NOW, channel=CONTROL_APP)),
                         ["Open day: Past the control app scheduling window: bookings go up to 13 months ahead, to Sat Jan 1"])
        self.assertEqual(check(self.job(), eastern(datetime.date(2027, 12, 31), 8), now=NOW, channel=CONTROL_APP), [])

    def test_a_check_that_doesnt_say_whose_uses_the_website_window(self):
        day = datetime.date(2027, 1, 5)  # a Tuesday, 35 days ahead
        self.assertTrue(rules_text(check(self.job(), eastern(day, 8), now=NOW))[0].startswith("Open day: Past the website"))

    def test_a_website_booking_past_its_window_is_refused(self):
        day = open_day(40)
        inputs = booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1)
        with self.assertRaises(booking.RulesBroken) as raised:
            booking.book_online(self.customer, self.vehicle, eastern(day, 8), inputs, address=self.address)
        self.assertIn("Past the website scheduling window: bookings go up to 30 days ahead", str(raised.exception))
        self.assertFalse(Appointment.objects.exists())
        # The same time is open in the control app.
        self.assertEqual(booking.rules_broken(inputs, [eastern(day, 8)], self.address), [])

    def test_a_window_in_months_reaches_a_different_number_of_days_from_each_date(self):
        self.assertEqual(window_spans(3, "months"), (89, 92))  # Jan 31 to Apr 30; Jul 31 to Oct 31
        self.assertEqual(window_spans(90, "days"), (90, 90))

    def test_changing_a_window_leaves_booked_jobs_alone(self):
        from . import changes

        appointment = self.book(self.full_detail, eastern(open_day(40), 8))
        before = changes.snapshot()
        self.settings(website_window=10, control_app_window=20, control_app_window_unit="days")
        self.assertIsNone(changes.record(before, "Shorter windows", self.owner_user))
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.BOOKED)


class SettingsScreenTests(SchedulingTestCase):
    def form_data(self, **changes):
        settings = SchedulingSettings.get()
        data = {name: getattr(settings, name) for name in (
            "lead_time", "lead_time_unit", "website_window", "website_window_unit", "control_app_window",
            "control_app_window_unit", "setup_minutes_one_person",
            "breakdown_minutes_one_person", "time_on_site_rounding_minutes", "minimum_gap_minutes", "round_start_up_to_minutes",
            "time_off_buffer_minutes", "time_off_check_minutes", "stale_copy_warning_minutes", "leave_buffer_minutes",
            "drive_change_note_minutes", "unconfirmed_per_number", "unconfirmed_new_customers", "unconfirmed_banner_hours")}
        data["drive_refresh_time"] = settings.drive_refresh_time.strftime("%H:%M")
        for row in OpenWeekday.objects.all():
            if row.is_open:
                data[f"day{row.weekday}-is_open"] = "on"
                for name in ("opens_at", "closes_at", "latest_start"):
                    data[f"day{row.weekday}-{name}"] = getattr(row, name).strftime("%H:%M")
        data.update(changes)
        return data

    def test_the_screens_load(self):
        for name in ("scheduling-settings", "check-availability", "scheduling-waiting"):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_a_change_is_saved_with_history(self):
        self.client.post(reverse("scheduling-settings"), self.form_data(lead_time=36, lead_time_unit="hours", **{"day5-latest_start": "10:00"}))
        settings = SchedulingSettings.get()
        self.assertEqual((settings.lead_time, settings.lead_time_unit), (36, "hours"))
        self.assertEqual(OpenWeekday.objects.get(weekday=5).latest_start, datetime.time(10))
        self.assertEqual(settings.history.first().history_user, self.owner_user)
        self.assertEqual(OpenWeekday.objects.get(weekday=5).history.count(), 2)

    def test_the_scheduling_windows_in_months(self):
        self.client.post(reverse("scheduling-settings"), self.form_data(
            website_window=3, website_window_unit="months", control_app_window=13, control_app_window_unit="months"))
        settings = SchedulingSettings.get()
        self.assertEqual((settings.website_window, settings.website_window_unit), (3, "months"))
        self.assertEqual((settings.control_app_window, settings.control_app_window_unit), (13, "months"))

    def test_lead_time_and_window_take_digits_only(self):
        response = self.client.post(reverse("scheduling-settings"), self.form_data(lead_time="2.5"))
        self.assertContains(response, "Enter digits only, such as 2.")
        self.assertContains(response, 'inputmode="numeric" pattern="[0-9]*"')

    def test_opening_sunday(self):
        data = self.form_data(**{"day6-is_open": "on", "day6-opens_at": "10:00", "day6-closes_at": "16:00", "day6-latest_start": "11:00"})
        self.client.post(reverse("scheduling-settings"), data)
        sunday = OpenWeekday.objects.get(weekday=6)
        self.assertEqual((sunday.is_open, sunday.opens_at, sunday.latest_start), (True, datetime.time(10), datetime.time(11)))

    def test_closing_a_day_keeps_no_hours(self):
        data = self.form_data()
        for name in ("is_open", "opens_at", "closes_at", "latest_start"):
            data.pop(f"day5-{name}")
        self.client.post(reverse("scheduling-settings"), data)
        saturday = OpenWeekday.objects.get(weekday=5)
        self.assertEqual((saturday.is_open, saturday.opens_at, saturday.latest_start), (False, None, None))

    def test_a_latest_start_outside_the_hours_is_refused(self):
        response = self.client.post(reverse("scheduling-settings"), self.form_data(**{"day0-latest_start": "07:30"}))
        self.assertContains(response, "The latest start is from the Open time to before Close.")
        response = self.client.post(reverse("scheduling-settings"), self.form_data(**{"day0-latest_start": "18:00"}))
        self.assertContains(response, "The latest start is from the Open time to before Close.")

    def test_a_date_with_different_hours_has_its_own_latest_start(self):
        day = timezone.localdate() + datetime.timedelta(days=10)
        data = {"date": day.isoformat(), "kind": "hours", "opens_at": "10:00", "closes_at": "15:00", "reason": "Invented event"}
        response = self.client.post(reverse("date-exception-add"), data, follow=True)
        self.assertContains(response, "Latest start: Pick the latest start.")
        self.client.post(reverse("date-exception-add"), {**data, "latest_start": "11:00"})
        exception = DateException.objects.get(date=day)
        self.assertEqual((exception.opens_at, exception.latest_start), (datetime.time(10), datetime.time(11)))
        self.assertContains(self.client.get(reverse("scheduling-settings")), "latest start 11:00 AM")

    def test_only_a_manager_changes_them(self):
        self.client.force_login(self.helper_user)
        self.assertEqual(self.client.get(reverse("scheduling-settings")).status_code, 200)
        self.assertEqual(self.client.post(reverse("scheduling-settings"), self.form_data(lead_time=5)).status_code, 403)

    def test_a_change_lists_the_booked_jobs_it_leaves_outside_the_rules(self):
        day = timezone.localdate() + datetime.timedelta(days=10)
        day += datetime.timedelta(days=1) if day.weekday() == 6 else datetime.timedelta()
        at_eight = self.book(self.full_detail, eastern(day, 8))
        at_nine = self.book(self.full_detail, eastern(day + datetime.timedelta(days=1 if day.weekday() != 5 else 2), 9))
        times = {f"day{n}-opens_at": "09:00" for n in range(6)}
        response = self.client.post(reverse("scheduling-settings"), self.form_data(**times), follow=True)
        affected = AffectedJob.objects.get()
        self.assertEqual((affected.appointment, affected.rules_broken),
                         (at_eight, [f"Start times: 8:00 AM is not a start time on {day:%A}s: the first job starts at 9:00 AM"]))
        self.assertContains(response, "1 booked job now falls outside the rules")
        self.assertContains(response, "Keep as booked")
        # The job never moves on its own.
        at_eight.refresh_from_db()
        self.assertEqual(timezone.localtime(at_eight.scheduled_start).time(), datetime.time(8))
        self.client.post(reverse("scheduling-change", args=[affected.change.pk]), {f"keep-{affected.pk}": "on"})
        affected.refresh_from_db()
        self.assertEqual((affected.choice, affected.decided_by), ("keep", self.owner_user))
        self.assertFalse(AffectedJob.objects.filter(appointment=at_nine).exists())

    def test_closing_a_booked_date_lists_its_job_and_moving_it_records_the_reschedule(self):
        day = timezone.localdate() + datetime.timedelta(days=10)
        day += datetime.timedelta(days=1) if day.weekday() == 6 else datetime.timedelta()
        job = self.book(self.full_detail, eastern(day, 8), address=self.address)
        self.client.post(reverse("date-exception-add"), {"date": day.isoformat(), "kind": "closed", "reason": "Truck in the shop"})
        affected = AffectedJob.objects.get()
        self.assertEqual(affected.rules_broken, ["Open day: Closed: Truck in the shop"])
        later = day + datetime.timedelta(days=1 if day.weekday() != 5 else 2)
        self.client.post(reverse("appointment-edit", args=[job.pk]), self.booking_data(later, crew_size="1"))
        affected.refresh_from_db()
        self.assertEqual(affected.choice, "rescheduled")


class BusinessHoursMigrationTests(SchedulingTestCase):
    """Migration 0009 turns each list of start times into a Latest start that
    keeps the same bookable times (decision 0158)."""

    class Rows:
        def __init__(self, rows):
            self.rows = rows

        def all(self):
            return self.rows

        def filter(self, kind):
            return [row for row in self.rows if row.kind == kind]

    class Row:
        def __init__(self, **values):
            self.__dict__.update(values)

        def save(self, update_fields):
            pass

    def migrate(self, weekdays, exceptions=()):
        import importlib
        from types import SimpleNamespace

        migration = importlib.import_module("scheduling.migrations.0009_business_hours")
        models = {"OpenWeekday": SimpleNamespace(objects=self.Rows(weekdays)), "DateException": SimpleNamespace(objects=self.Rows(list(exceptions)))}
        migration.latest_start_from_start_times(SimpleNamespace(get_model=lambda app, name: models[name]), None)

    def test_todays_start_times_keep_the_same_bookable_times(self):
        from .models import half_hours

        t = datetime.time
        monday = self.Row(weekday=0, is_open=True, opens_at=t(8), closes_at=t(18), start_times=[t(8), t(8, 30), t(9)])
        sunday = self.Row(weekday=6, is_open=False, opens_at=None, closes_at=None, start_times=[], latest_start=None)
        # Different hours without their own list took Monday's times within them.
        short = self.Row(kind="hours", date=datetime.date(2026, 12, 14), opens_at=t(8, 30), closes_at=t(12), start_times=[])
        own = self.Row(kind="hours", date=datetime.date(2026, 12, 15), opens_at=t(10), closes_at=t(15), start_times=[t(10), t(10, 30)])
        self.migrate([monday, sunday], [short, own])
        self.assertEqual(monday.latest_start, t(9))
        self.assertEqual(half_hours(monday.opens_at, monday.latest_start), monday.start_times)
        self.assertIsNone(sunday.latest_start)
        self.assertEqual(half_hours(short.opens_at, short.latest_start), [t(8, 30), t(9)])
        self.assertEqual(half_hours(own.opens_at, own.latest_start), own.start_times)

    def test_the_launch_values_offer_8_00_8_30_and_9_00(self):
        for weekday in range(6):
            day = TUESDAY + datetime.timedelta(days=weekday - 1)
            with self.subTest(day=f"{day:%A}"):
                slots = open_times(self.job(), day, day, now=NOW)[0].open_slots
                self.assertEqual([slot.local_time for slot in slots], [datetime.time(8), datetime.time(8, 30), datetime.time(9)])
