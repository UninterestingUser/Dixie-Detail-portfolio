"""The day of a job (decision 0141): the morning drive refresh with a second
job that day, the leave time and its push, On my way (twice), Arrived and
Departed from a notification and the job screen, Departed completing the
job, edits, and the time-on-site report. Google's Routes and the push
service are replaced. Every name, place and number is made up."""

import datetime
import json
from decimal import Decimal
from unittest import mock

from cryptography.hazmat.primitives.asymmetric import ec
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from core import formats
from appointments import booking, day_of
from appointments.models import Appointment, Recorded, VisitTimeEdit
from calendars.events import drive_event
from calendars.models import SyncTask
from control.fixtures import JobsTestCase, TailnetClient, local, open_day
from customers.models import Address, Consent
from geo.models import LocationSettings
from messaging import outbox, scheduled
from messaging.models import Message, TextSchedule
from messaging.testing import FakeQuo
from notifications import notify, webpush
from notifications.models import JobAlert, Pending, State, Subscription
from notifications.tests import FCM, FakePushService, decrypt
from staff.models import Assignment

LIVE = override_settings(TEXTS_MODE="live")
HOME = (Decimal("35.300000"), Decimal("-84.800000"))
FIRST = (Decimal("35.400000"), Decimal("-84.700000"))
SECOND = (Decimal("35.500000"), Decimal("-84.600000"))
START = (Decimal("35.200000"), Decimal("-84.900000"))


def at(moment):
    return mock.patch("django.utils.timezone.now", return_value=moment)


class FakeRoutes:
    """geo.google.compute_route replaced: minutes by the pair of points."""

    def __init__(self, minutes):
        self.minutes, self.calls = minutes, []

    def __call__(self, origin, destination, departure=None):
        pair = (tuple(Decimal(str(v)).quantize(Decimal("0.000001")) for v in origin), tuple(Decimal(str(v)).quantize(Decimal("0.000001")) for v in destination))
        self.calls.append(pair)
        if self.minutes == "down":
            from geo.google import GoogleUnavailable

            raise GoogleUnavailable("made-up outage")
        return self.minutes.get(pair, 20) * 60, 30000

    def patch(self):
        return mock.patch("geo.google.compute_route", self)


class DayOfTestCase(JobsTestCase):
    def setUp(self):
        super().setUp()
        settings = LocationSettings.get()
        settings.home_latitude, settings.home_longitude = HOME
        settings.save()
        Address.objects.filter(pk=self.address.pk).update(latitude=FIRST[0], longitude=FIRST[1])
        self.address.refresh_from_db()
        self.second_address = Address.objects.create(customer=self.customer, line1="200 Made Up Ln", city="Calhoun", state="TN",
                                                     zip_code="37309", latitude=SECOND[0], longitude=SECOND[1])
        self.routes = FakeRoutes({(HOME, FIRST): 25, (FIRST, SECOND): 15, (HOME, SECOND): 40, (START, FIRST): 18})
        patch = self.routes.patch()
        patch.start()
        self.addCleanup(patch.stop)
        self.quo = FakeQuo()
        patch = self.quo.patch()
        patch.start()
        self.addCleanup(patch.stop)
        self.day = open_day(10)
        self.job = self.book(8)

    def book(self, hour, address=None, minute=0):
        job = booking.book(self.customer, self.vehicle, local(self.day, hour, minute),
                           booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1), address=address or self.address)
        Assignment.objects.get_or_create(appointment=job, staff_member=self.owner)
        return job

    def fresh(self, job):
        job.refresh_from_db()
        return job

    def consent(self):
        Consent.objects.create(customer=self.customer, kind=Consent.Kind.APPOINTMENT, granted=True, phone=self.customer.mobile,
                               source=Consent.Source.PHONE, recorded_at=timezone.now())


class LeaveTimeTests(DayOfTestCase):
    def test_the_drive_plus_the_buffer_before_arrival(self):
        self.assertEqual(self.job.drive_minutes, 25)
        self.assertEqual(timezone.localtime(day_of.leave_at(self.job)).time(), datetime.time(7, 25))
        self.assertEqual(timezone.localtime(day_of.leave_at(self.job, buffer_minutes=0)).time(), datetime.time(7, 35))

    def test_no_drive_no_leave_time(self):
        Appointment.objects.filter(pk=self.job.pk).update(drive_minutes=None)
        self.assertIsNone(day_of.leave_at(self.fresh(self.job)))


class MorningRefreshTests(DayOfTestCase):
    def test_a_second_job_that_day_is_measured_from_the_first_and_moves_its_drive_block(self):
        second = self.book(13, self.second_address)
        self.assertEqual(second.drive_minutes, 40, "booked from the home base")
        SyncTask.objects.all().delete()
        six = local(self.day, 6)
        with at(six):
            self.assertEqual(day_of.refresh_drives(six), 2)
        second = self.fresh(second)
        self.assertEqual((second.drive_minutes, second.drive_from), (15, "previous job"))
        self.assertEqual(self.fresh(self.job).drive_from, "home base")
        self.assertIn("was 40 min", second.drive_note)
        self.assertEqual(self.fresh(self.job).drive_note, "", "unchanged, so no note")
        event = drive_event(second, 10)
        self.assertEqual(event["start"]["dateTime"][11:16], "12:35")
        self.assertTrue(SyncTask.objects.filter(link=f"job:{second.calendar_key.hex}").exists())

    def test_once_a_day_and_not_before_the_refresh_time(self):
        with at(local(self.day, 5, 59)):
            self.assertIsNone(day_of.refresh_drives(local(self.day, 5, 59)))
        with at(local(self.day, 6)):
            self.assertEqual(day_of.refresh_drives(local(self.day, 6)), 1)
        calls = len(self.routes.calls)
        with at(local(self.day, 7)):
            self.assertIsNone(day_of.refresh_drives(local(self.day, 7)))
        self.assertEqual(len(self.routes.calls), calls)

    def test_it_asks_google_even_when_the_drive_is_cached(self):
        calls = len(self.routes.calls)
        with at(local(self.day, 6)):
            day_of.refresh_drives(local(self.day, 6))
        self.assertEqual(len(self.routes.calls), calls + 1)

    def test_when_google_cant_be_asked_the_drive_from_google_is_kept(self):
        self.routes.minutes = "down"
        with at(local(self.day, 6)):
            day_of.refresh_drives(local(self.day, 6))
        job = self.fresh(self.job)
        self.assertEqual((job.drive_minutes, job.drive_estimated), (25, False))
        self.assertIsNotNone(job.drive_checked_at)

    def test_the_assigned_persons_start_point(self):
        self.owner.start_latitude, self.owner.start_longitude = START
        self.owner.save()
        with at(local(self.day, 6)):
            day_of.refresh_drives(local(self.day, 6))
        job = self.fresh(self.job)
        self.assertEqual((job.drive_minutes, job.drive_from), (18, "start point"))

    def test_a_change_over_the_setting_notes_itself(self):
        self.routes.minutes[(HOME, FIRST)] = 40
        with at(local(self.day, 6)):
            day_of.refresh_drives(local(self.day, 6))
        job = self.fresh(self.job)
        self.assertEqual(job.drive_minutes, 40)
        self.assertTrue(job.drive_note.startswith("Drive 40 min from the home base on"))
        self.assertTrue(job.drive_note.endswith("was 25 min."))
        self.assertContains(self.client.get(reverse("appointment", args=[job.pk])), "was 25 min.")


class PushCase(DayOfTestCase):
    def setUp(self):
        super().setUp()
        self.service = FakePushService()
        patch = self.service.patch()
        patch.start()
        self.addCleanup(patch.stop)
        State.objects.create(pk=1, started_at=timezone.now() - datetime.timedelta(days=1))
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = b"made-up-auth-16b"
        Subscription.objects.create(user=self.owner_user, endpoint=FCM + "owner", p256dh=webpush.b64encode(webpush.public_bytes(self.key)),
                                    auth=webpush.b64encode(self.auth))
        self.helper_key = ec.generate_private_key(ec.SECP256R1())
        Subscription.objects.create(user=self.helper_user, endpoint=FCM + "helper", p256dh=webpush.b64encode(webpush.public_bytes(self.helper_key)),
                                    auth=webpush.b64encode(self.auth))

    def alerts(self, moment):
        with at(moment):
            notify.job_alerts(moment)
            notify.deliver(moment)
        found = []
        for endpoint, body, _ in self.service.pushes:
            key = self.key if endpoint.endswith("owner") else self.helper_key
            found.append((endpoint, json.loads(decrypt(body, key, self.auth))))
        self.service.pushes.clear()
        return found


class TimeToLeaveTests(PushCase):
    def test_at_the_leave_time_to_the_assigned_staff_with_on_my_way_and_directions(self):
        self.assertEqual(self.alerts(local(self.day, 7, 24)), [])
        [(endpoint, payload)] = self.alerts(local(self.day, 7, 25))
        self.assertTrue(endpoint.endswith("owner"), "the helper isn't on the job")
        self.assertEqual(payload["title"], "Time to leave")
        self.assertEqual(payload["body"], "Leave by 7:25 for Pat's Full Detail at 8:00 (25 min)")
        on_my_way, directions = payload["actions"]
        self.assertEqual((on_my_way["title"], on_my_way["post"]), ("On my way", True))
        self.assertEqual((directions["title"], directions["url"], directions["post"]), ("Directions", reverse("appointment-directions", args=[self.job.pk]), False))
        self.assertEqual(payload["url"], reverse("appointment", args=[self.job.pk]) + "#day-of")
        self.assertNotIn("Sample Rd", json.dumps(payload))
        # Once.
        self.assertEqual(self.alerts(local(self.day, 7, 30)), [])

    def test_the_second_job_of_the_day_leaves_from_the_first(self):
        second = self.book(13, self.second_address)
        with at(local(self.day, 6)):
            day_of.refresh_drives(local(self.day, 6))
        found = self.alerts(local(self.day, 12, 35))
        self.assertIn("Leave by 12:35 for Pat's Full Detail at 1:00 (15 min)", [payload["body"] for _, payload in found])
        self.assertTrue(JobAlert.objects.filter(appointment=second, kind=Pending.Category.LEAVE).exists())

    def test_a_missed_leave_time_isnt_sent_after_the_arrival(self):
        self.assertNotIn("Time to leave", [p["title"] for _, p in self.alerts(local(self.day, 8, 1))])

    def test_arrived_at_the_arrival_time_and_departed_at_the_expected_end(self):
        [(_, arrived)] = [found for found in self.alerts(local(self.day, 8)) if found[1]["title"] == "Arrived?"]
        self.assertEqual(arrived["body"], "Pat's Full Detail at 8:00 AM")
        self.assertEqual([a["title"] for a in arrived["actions"]], ["Arrived"])
        end = self.job.ends_at
        [(_, departed)] = self.alerts(end)
        self.assertEqual(departed["title"], "Completed?")
        self.assertEqual((departed["actions"][0]["action"], departed["actions"][0]["title"]), ("departed", "Completed"))

    def test_an_arrival_already_recorded_gets_no_arrived_alert(self):
        day_of.record(self.job, "arrived", Recorded.JOB_SCREEN, now=local(self.day, 7, 58))
        titles = [p["title"] for _, p in self.alerts(local(self.day, 8))]
        self.assertNotIn("Arrived?", titles)

    def test_job_alerts_turned_off(self):
        from notifications.models import Preference

        Preference.objects.create(user=self.owner_user, job_alerts=False)
        self.assertEqual(self.alerts(local(self.day, 7, 25)), [])

    def test_a_job_with_nobody_assigned_goes_to_the_default_staff(self):
        from scheduling.models import SchedulingSettings

        Assignment.objects.filter(appointment=self.job).delete()
        SchedulingSettings.get()
        SchedulingSettings.objects.filter(pk=1).update(default_staff=self.helper)
        [(endpoint, payload)] = self.alerts(local(self.day, 7, 25))
        self.assertTrue(endpoint.endswith("helper"))
        self.assertEqual(payload["title"], "Time to leave")

    def test_a_test_job_alerts_like_a_real_one_marked_test(self):
        Appointment.objects.filter(pk=self.job.pk).update(is_test=True)
        [(_, payload)] = self.alerts(local(self.day, 7, 25))
        self.assertEqual(payload["title"], "Time to leave (test)")

    def test_with_nobody_assigned_the_managers_are_told(self):
        from notifications.models import Log

        Assignment.objects.filter(appointment=self.job).delete()
        [(_, payload)] = self.alerts(local(self.day, 7, 25))
        self.assertEqual(payload["title"], "Time to leave")
        self.assertTrue(payload["body"].startswith("Nobody assigned: Leave by "), payload["body"])
        entry = Log.objects.get(title="Time to leave")
        self.assertEqual((entry.user, entry.to_managers),
                         (self.owner_user, "Nobody is assigned to the job and there is no default staff member"))


class NotificationButtonTests(PushCase):
    def button(self, act):
        return notify.action_url(self.job, act)

    def test_arrived_from_the_notification_records_the_time_only(self):
        moment = local(self.day, 8, 2)
        with at(moment):
            response = self.client.post(self.button("arrived"))
        self.assertEqual(response.json(), {"message": "Arrived at 8:02 AM."})
        job = self.fresh(self.job)
        self.assertEqual((job.arrived_at, job.arrived_how, job.arrived_distance_meters), (moment, Recorded.NOTIFICATION, None))
        with at(moment + datetime.timedelta(minutes=5)):
            self.assertEqual(self.client.post(self.button("arrived")).json()["message"], "Arrived was already recorded at 8:02 AM.")

    def test_departed_from_the_notification_completes_the_job_and_opens_its_payment_screen(self):
        moment = local(self.day, 13, 10)
        with at(moment):
            answer = self.client.post(self.button("departed")).json()
        self.assertEqual(answer["open"], reverse("appointment-payments", args=[self.job.pk]))
        job = self.fresh(self.job)
        self.assertEqual((job.status, job.completed_at, job.departed_how), (Appointment.Status.COMPLETED, moment, Recorded.NOTIFICATION))

    def test_an_altered_or_old_button_is_refused(self):
        token = self.button("arrived").rstrip("/").split("/")[-1]
        self.assertEqual(self.client.post(reverse("notification-act", args=[token[:-2] + "xx"])).status_code, 400)
        url = self.button("arrived")
        with mock.patch("django.core.signing.time.time", return_value=datetime.datetime.now().timestamp() + 2 * 86400):
            self.assertEqual(self.client.post(url).status_code, 400)
        self.assertIsNone(self.fresh(self.job).arrived_at)

    def test_signed_out_it_does_nothing(self):
        client = TailnetClient()
        response = client.post(self.button("arrived"))
        self.assertNotEqual(response.get("Content-Type"), "application/json")
        self.assertIsNone(self.fresh(self.job).arrived_at)

    def test_directions_go_to_google_maps_for_the_address(self):
        response = self.client.get(reverse("appointment-directions", args=[self.job.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("https://www.google.com/maps/dir/?api=1&destination=100+Sample+Rd"))


@LIVE
class OnMyWayTests(DayOfTestCase):
    def tap(self, moment, again=False):
        with at(moment):
            return self.client.post(reverse("appointment-day-of", args=[self.job.pk, "on_my_way"]), {"again": "yes"} if again else {}, follow=True)

    def texts(self):
        return list(Message.objects.filter(appointment=self.job, kind=Message.Kind.ON_MY_WAY).order_by("pk"))

    def test_now_plus_the_drive_rounded_up_to_5_minutes_with_the_first_name(self):
        self.consent()
        Appointment.objects.filter(pk=self.job.pk).update(drive_minutes=32)
        self.tap(local(self.day, 7, 31))
        [text] = self.texts()
        self.assertEqual(text.body, "Dixie Detail: Owner is on the way and should arrive around 8:05.")
        self.assertEqual(text.trigger, Message.Trigger.STAFF)
        with at(local(self.day, 7, 31)):
            outbox.send_due(local(self.day, 7, 31))
        text.refresh_from_db()
        self.assertEqual(text.status, Message.Status.SENT)

    def test_it_goes_in_quiet_hours(self):
        self.consent()
        Appointment.objects.filter(pk=self.job.pk).update(drive_minutes=20)
        moment = local(self.day, 7) - datetime.timedelta(hours=1)
        self.tap(moment)
        with at(moment):
            outbox.send_due(moment)
        self.assertEqual(self.texts()[0].status, Message.Status.SENT)
        self.assertIn("around 6:20.", self.texts()[0].body)

    def test_twice_asks_first_and_sends_again_only_when_asked(self):
        self.consent()
        self.tap(local(self.day, 7, 30))
        with at(local(self.day, 7, 30)):
            outbox.send_due(local(self.day, 7, 30))
        page = self.tap(local(self.day, 7, 33))
        self.assertContains(page, "On my way was already sent at 7:30 AM")
        self.assertContains(page, "Send it again</button>")
        self.assertEqual(len(self.texts()), 1)
        self.tap(local(self.day, 7, 33), again=True)
        with at(local(self.day, 7, 33)):
            outbox.send_due(local(self.day, 7, 33))
        self.assertEqual([text.status for text in self.texts()], [Message.Status.SENT, Message.Status.SENT])

    def test_from_the_notification_a_second_tap_opens_the_job(self):
        self.consent()
        url = notify.action_url(self.job, "on_my_way")
        with at(local(self.day, 7, 30)):
            first = self.client.post(url).json()
            second = self.client.post(url).json()
        self.assertEqual(first["message"], "On my way: texting Pat you'll arrive around 7:55 AM.")
        self.assertEqual(second["open"], reverse("appointment", args=[self.job.pk]) + "#on-my-way")
        self.assertEqual(len(self.texts()), 1)

    def test_without_consent_it_isnt_sent(self):
        self.tap(local(self.day, 7, 30))
        with at(local(self.day, 7, 30)):
            outbox.send_due(local(self.day, 7, 30))
        self.assertEqual(self.texts()[0].status, Message.Status.BLOCKED)

    @override_settings(TEXTS_MODE="off")
    def test_texts_off_it_isnt_sent(self):
        self.consent()
        self.tap(local(self.day, 7, 30))
        with at(local(self.day, 7, 30)):
            outbox.send_due(local(self.day, 7, 30))
        self.assertEqual(self.texts()[0].status, Message.Status.BLOCKED)

    def test_the_setting_for_no_name(self):
        schedule = TextSchedule.get()
        schedule.on_my_way_names_staff = False
        schedule.save()
        self.tap(local(self.day, 7, 30))
        self.assertEqual(self.texts()[0].body, "Dixie Detail: We're on the way and should arrive around 7:55.")


class ArrivedDepartedTests(DayOfTestCase):
    def tap(self, act, moment, **reading):
        with at(moment):
            return self.client.post(reverse("appointment-day-of", args=[self.job.pk, act]), reading)

    def test_the_job_screen_keeps_the_distance_never_the_coordinates(self):
        self.tap("arrived", local(self.day, 8, 3), latitude="35.4009", longitude="-84.7000")
        job = self.fresh(self.job)
        self.assertEqual((job.arrived_how, job.arrived_distance_meters), (Recorded.JOB_SCREEN, 100))
        stored = json.dumps([list(row.values()) for row in Appointment.history.filter(id=job.pk).values()], default=str)
        self.assertNotIn("35.4009", stored)
        self.assertContains(self.client.get(reverse("appointment", args=[job.pk])), "100 m from the address")

    def test_without_a_reading_the_time_only(self):
        self.tap("arrived", local(self.day, 8, 3))
        job = self.fresh(self.job)
        self.assertEqual((job.arrived_how, job.arrived_distance_meters), (Recorded.JOB_SCREEN, None))

    def test_departed_completes_the_job_starts_the_review_request_and_opens_the_price(self):
        self.consent()
        self.tap("arrived", local(self.day, 8, 3))
        response = self.tap("departed", local(self.day, 13, 0))
        self.assertEqual(response["Location"], reverse("appointment-payments", args=[self.job.pk]))
        job = self.fresh(self.job)
        self.assertEqual((job.status, job.completed_at), (Appointment.Status.COMPLETED, local(self.day, 13, 0)))
        self.assertEqual(job.minutes_on_site, 297)
        with at(local(self.day, 13, 5)):
            scheduled.run(local(self.day, 13, 5))
        review = Message.objects.get(appointment=job, kind=Message.Kind.REVIEW_REQUEST)
        self.assertEqual(review.due_at, local(self.day, 15, 0))

    def test_arrived_and_departed_never_text_the_customer(self):
        self.consent()
        before = Message.objects.count()
        self.tap("arrived", local(self.day, 8, 3))
        self.tap("departed", local(self.day, 13, 0))
        self.assertEqual(Message.objects.count(), before)

    def test_a_canceled_job_records_nothing(self):
        booking.cancel(self.job, Appointment.CanceledBy.CUSTOMER, self.owner_user)
        self.tap("arrived", local(self.day, 8, 3))
        self.assertIsNone(self.fresh(self.job).arrived_at)


class EditTests(DayOfTestCase):
    def edit(self, client=None, **times):
        return (client or self.client).post(reverse("appointment-visit-edit", args=[self.job.pk]), times, follow=True)

    def test_a_manager_edits_and_each_change_is_logged(self):
        day_of.record(self.job, "arrived", Recorded.NOTIFICATION, now=local(self.day, 8, 30))
        self.edit(arrived_at=f"{self.day}T08:05", departed_at=f"{self.day}T13:15")
        job = self.fresh(self.job)
        self.assertEqual((job.arrived_at, job.arrived_how), (local(self.day, 8, 5), Recorded.EDITED))
        self.assertEqual((job.departed_at, job.departed_how), (local(self.day, 13, 15), Recorded.EDITED))
        arrived = VisitTimeEdit.objects.get(which="arrived")
        self.assertEqual((arrived.before, arrived.before_how, arrived.after, arrived.edited_by),
                         (local(self.day, 8, 30), Recorded.NOTIFICATION, local(self.day, 8, 5), self.owner_user))
        self.assertTrue(VisitTimeEdit.objects.filter(which="departed", before=None).exists())
        self.assertContains(self.client.get(reverse("appointment", args=[job.pk])), f"Arrived: {formats.short_when(local(self.day, 8, 30))} to {formats.short_when(local(self.day, 8, 5))}")

    def test_departed_before_arrived_is_refused(self):
        self.assertContains(self.edit(arrived_at=f"{self.day}T09:00", departed_at=f"{self.day}T08:00"), "Completed can&#x27;t be before Arrived.")

    def test_only_a_manager_edits(self):
        helper = TailnetClient()
        helper.force_login(self.helper_user)
        self.edit(helper, arrived_at=f"{self.day}T08:05")
        self.assertIsNone(self.fresh(self.job).arrived_at)
        self.assertFalse(VisitTimeEdit.objects.exists())


class ReportTests(DayOfTestCase):
    def test_actual_against_the_estimate_per_job_and_averaged(self):
        other = self.book(8, self.second_address)
        Appointment.objects.filter(pk=other.pk).update(scheduled_start=local(self.day + datetime.timedelta(days=1), 8))
        estimate = self.job.time_on_site_minutes
        for job, minutes in ((self.job, estimate + 30), (self.fresh(other), estimate - 10)):
            Appointment.objects.filter(pk=job.pk).update(arrived_at=job.scheduled_start, departed_at=job.scheduled_start + datetime.timedelta(minutes=minutes))
        page = self.client.get(reverse("time-on-site"))
        averages = page.context["averages"]
        self.assertEqual(len(averages), 1)
        row = averages[0]
        self.assertEqual((row["service"], row["vehicle_class"], row["jobs"], row["estimate"], row["actual"], row["difference"]),
                         ("Full Detail", "Medium", 2, estimate, estimate + 10, 10))
        self.assertEqual(sorted(r["difference"] for r in page.context["rows"]), [-10, 30])
        self.assertContains(self.client.get(reverse("settings")), reverse("time-on-site"))


class StartPointTests(DayOfTestCase):
    def test_a_manager_sets_it_with_the_census_geocoder_and_clears_it(self):
        match = {"latitude": 35.2, "longitude": -84.9, "county": "McMinn", "matched_address": "1 MADE UP RD"}
        with mock.patch("geo.census.geocode", return_value=match):
            self.client.post(reverse("staff-start-point", args=[self.owner.pk]), {"line1": "1 Made Up Rd", "city": "Calhoun", "state": "tn", "zip_code": "37309"})
        self.owner.refresh_from_db()
        self.assertEqual((self.owner.start_latitude, self.owner.start_longitude), START)
        self.assertEqual(self.owner.starting_address, "1 Made Up Rd, Calhoun, TN 37309")
        self.client.post(reverse("staff-start-point", args=[self.owner.pk]), {"clear": "yes"})
        self.owner.refresh_from_db()
        self.assertIsNone(self.owner.start_latitude)
