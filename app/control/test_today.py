"""Today (decision 0178): the job at hand in each state with its button, the
day's other jobs, the alerts and the next jobs, what "/" opens, and
"Completed" shown where the stored word is departed. Everything is made up."""

import datetime
import re
from decimal import Decimal
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from appointments import booking, day_of
from appointments.models import Appointment, Recorded, VisitTimeEdit
from billing import payments
from core.scheduling import format_running
from core import formats
from customers.models import Consent
from messaging.models import Message
from notifications import notify
from notifications.models import Log
from billing.models import PaymentMethod
from scheduling.models import DateException, SchedulingSettings, TimeOffEvent
from staff.models import Assignment

from . import schedule_views
from .fixtures import JobsTestCase, local, open_day
from .test_schedule import a_tuesday

DAY = datetime.timedelta(days=1)


def at(moment):
    return mock.patch("django.utils.timezone.now", return_value=moment)


# The days these tests go to are up to 3 weeks ahead, past the 2 weeks a sign-in lasts.
@override_settings(SESSION_COOKIE_AGE=60 * 24 * 60 * 60)
class TodayTestCase(JobsTestCase):
    def setUp(self):
        super().setUp()
        self.day = a_tuesday()
        self.job = self.book(self.day)
        Appointment.objects.filter(pk=self.job.pk).update(drive_minutes=25)

    def book(self, day, hour=8):
        """A job at any hour; booking's own rules are tested elsewhere."""
        return booking.book(self.customer, self.vehicle, local(day, hour), booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1), address=self.address)

    def consent(self):
        Consent.objects.create(customer=self.customer, kind=Consent.Kind.APPOINTMENT, granted=True, agreed_at=timezone.now() - DAY, source=Consent.Source.PHONE)

    def today(self, hour=7, minute=0, day=None):
        with at(local(day or self.day, hour, minute)):
            page = self.client.get(reverse("today"))
        self.assertEqual(page.status_code, 200)
        return page

    def tap(self, act, hour, minute=0, **data):
        with at(local(self.day, hour, minute)):
            return self.client.post(reverse("appointment-day-of", args=[self.job.pk, act]), {"next": reverse("today"), **data})

    def now(self, page):
        """The job at hand, as text."""
        html = page.content.decode().split('<section class="now"')[1].split("</section>")[0]
        return html

    def main_button(self, page):
        found = re.findall(r'<(?:button|a)[^>]*class="(?:button )?primary"[^>]*>([^<]+)<', self.now(page))
        return found

    def rail(self, page):
        return re.findall(r'<li class="(\w*)">(\w+)', self.now(page))


class StateTests(TodayTestCase):
    def test_before_leaving(self):
        self.job.refresh_from_db()
        leave = day_of.leave_at(self.job)
        page = self.today()
        hand = page.context["hand"]
        self.assertEqual((hand.state, hand.label), ("before", "Leave by"))
        self.assertEqual(f"{hand.big} {hand.small}", formats.clock(leave))
        self.assertEqual(hand.beside, ["25 min drive", "8:00 AM–1:00 PM"])
        self.assertEqual(self.main_button(page), ["Arrived"])
        self.assertEqual(self.rail(page), [("next", "Arrived"), ("", "Completed"), ("", "Paid")])
        self.assertContains(page, "100 Sample Rd, Calhoun")
        self.assertContains(page, reverse("appointment-directions", args=[self.job.pk]))
        self.assertContains(page, f"<h1>{self.day:%b} {self.day.day} – Tuesday</h1>")

    def test_with_no_drive_time_it_says_when_the_job_starts(self):
        Appointment.objects.filter(pk=self.job.pk).update(drive_minutes=None)
        hand = self.today().context["hand"]
        self.assertEqual((hand.label, hand.big, hand.small), ("Starts", "8:00", "AM"))

    def test_once_on_my_way_is_sent(self):
        self.consent()
        response = self.tap("on_my_way", 7, 24)
        self.assertRedirects(response, reverse("today"), fetch_redirect_response=False)
        page = self.today(7, 30)
        hand = page.context["hand"]
        self.assertEqual((hand.state, hand.label, hand.big, hand.beside[0]), ("sent", "Arrive", "8:00", "Texted 7:24 AM"))
        self.assertEqual(self.main_button(page), ["Arrived"])
        self.assertEqual([label for _, label in self.rail(page)], ["Arrived", "Completed", "Paid"])

    def test_a_text_that_did_not_go_is_not_called_texted(self):
        self.consent()
        self.tap("on_my_way", 7, 24)
        Message.objects.filter(kind=Message.Kind.ON_MY_WAY).update(status=Message.Status.FAILED)
        self.assertEqual(self.today(7, 30).context["hand"].beside[0], "Text not sent")

    def test_on_my_way_again_asks_first(self):
        self.consent()
        self.tap("on_my_way", 7, 24)
        page = self.today(7, 30)
        self.assertContains(page, 'data-opens="again-dialog"')
        self.assertContains(page, "Send it again?")
        self.assertEqual(Message.objects.filter(kind=Message.Kind.ON_MY_WAY).count(), 1)
        # Without the dialog (no script), the tap opens the job, which asks.
        self.assertRedirects(self.tap("on_my_way", 7, 31), reverse("appointment", args=[self.job.pk]) + "#on-my-way", fetch_redirect_response=False)
        self.assertEqual(Message.objects.filter(kind=Message.Kind.ON_MY_WAY).count(), 1)
        self.assertRedirects(self.tap("on_my_way", 7, 32, again="yes"), reverse("today"), fetch_redirect_response=False)
        self.assertEqual(Message.objects.filter(kind=Message.Kind.ON_MY_WAY).count(), 2)

    def test_opening_today_sends_nothing(self):
        self.consent()
        before = Message.objects.count()
        self.today()
        self.assertEqual(Message.objects.count(), before)

    def test_without_text_consent_no_text_is_offered(self):
        now = self.now(self.today())
        self.assertNotIn("On my way", now)
        self.assertNotIn("sms:", now)
        self.assertIn("tel:+14235550101", now)

    def test_on_site(self):
        Appointment.objects.filter(pk=self.job.pk).update(arrived_at=local(self.day, 7, 58), arrived_how=Recorded.JOB_SCREEN)
        page = self.today(12, 10)
        hand = page.context["hand"]
        self.assertEqual((hand.state, hand.label, hand.big, hand.small), ("on_site", "Done by", "1:00", "PM"))
        self.assertEqual(hand.beside, ["On site 4 h 12 min"])
        self.assertEqual(self.main_button(page), ["Completed"])
        self.assertIn(reverse("appointment-day-of", args=[self.job.pk, "departed"]), self.now(page))
        self.assertEqual(self.rail(page), [("done", "Arrived"), ("next", "Completed"), ("", "Paid")])
        self.assertNotIn("On my way", self.now(page))

    def test_arrived_completed_and_paid_with_on_my_way_never_sent(self):
        self.assertRedirects(self.tap("arrived", 7, 58, latitude="35.4", longitude="-84.7"), reverse("today"), fetch_redirect_response=False)
        # Completed still opens the payment.
        self.assertRedirects(self.tap("departed", 14, 52), reverse("appointment-payments", args=[self.job.pk]), fetch_redirect_response=False)
        page = self.today(15)
        hand = page.context["hand"]
        self.job.refresh_from_db()
        balance = payments.balance(self.job)
        self.assertEqual((hand.state, hand.label, hand.big), ("owed", "Balance", f"${balance:,.2f}"))
        self.assertEqual(hand.beside, ["Completed 2:52 PM"])
        self.assertEqual(self.main_button(page), ["Take payment"])
        self.assertEqual(self.rail(page), [("done", "Arrived"), ("done", "Completed"), ("next", "Paid")])
        self.assertContains(page, "<small>2:52 PM</small>")
        self.assertFalse(Message.objects.filter(kind=Message.Kind.ON_MY_WAY).exists())
        with at(local(self.day, 15, 5)):
            payments.record(self.job, PaymentMethod.CASH, balance, user=self.owner_user)
        page = self.today(15, 10)
        self.assertIsNone(page.context["hand"])
        self.assertContains(page, "Next job")

    def test_a_completed_job_booked_again_offers_completed_again(self):
        self.tap("arrived", 8)
        self.tap("departed", 13)
        self.job.refresh_from_db()
        booking.set_status(self.job, Appointment.Status.BOOKED)
        page = self.today(13, 30)
        self.assertEqual(page.context["hand"].state, "on_site")
        self.assertEqual(self.main_button(page), ["Completed"])

    def test_no_job_today_shows_the_next_one(self):
        page = self.today(day=self.day - DAY)
        hand = page.context["hand"]
        self.assertEqual((hand.state, hand.label, hand.big, hand.beside), ("next", "Next job", f"{self.day:%b} {self.day.day}", ["Tue, 8:00 AM"]))
        self.assertEqual(self.main_button(page), ["Open job"])
        self.assertEqual(self.rail(page), [])
        self.assertEqual(page.context["coming"], [])

    def test_no_job_at_all(self):
        booking.cancel(self.job, "customer", self.owner_user)
        page = self.today()
        self.assertIsNone(page.context["hand"])
        self.assertContains(page, "Nothing else booked.")
        self.assertContains(page, f'<a class="button primary" href="{reverse("check-availability")}">Book</a>')

    def test_a_clock_still_running(self):
        for minutes, text in {0: "0 min", 59: "59 min", 60: "1 h 0 min", 252: "4 h 12 min"}.items():
            self.assertEqual(format_running(minutes), text)


class UnconfirmedTests(TodayTestCase):
    def setUp(self):
        super().setUp()
        Appointment.objects.filter(pk=self.job.pk).update(
            confirmation="unconfirmed", unconfirmed_reason="call", confirmed_how="", confirmed_at=None)

    def test_call_and_mark_confirmed_come_first_on_yellow(self):
        for day in (self.day, self.day - DAY):
            with self.subTest(day=day):
                now = self.now(self.today(day=day))
                yellow, rest = now.index('class="card unconfirmed"'), now.index('class="lead"')
                self.assertLess(yellow, now.index(">Call</a>"))
                self.assertLess(now.index("Mark confirmed"), rest)

    def test_mark_confirmed_comes_back_to_today(self):
        response = self.client.post(reverse("appointment-confirm", args=[self.job.pk]), {"next": reverse("today")})
        self.assertRedirects(response, reverse("today"), fetch_redirect_response=False)
        self.assertNotIn("card unconfirmed", self.now(self.today()))

    def test_staff_can_call_but_not_confirm(self):
        self.client.force_login(self.helper_user)
        now = self.now(self.today())
        self.assertIn(">Call</a>", now)
        self.assertNotIn("Mark confirmed", now)
        self.client.post(reverse("appointment-confirm", args=[self.job.pk]), {"next": reverse("today")})
        self.job.refresh_from_db()
        self.assertTrue(self.job.is_unconfirmed)


class ListTests(TodayTestCase):
    def test_a_second_job_today_is_listed_and_takes_its_turn(self):
        second = self.book(self.day, 14)
        page = self.today()
        self.assertEqual((page.context["hand"].job, page.context["later"]), (self.job, [second]))
        self.assertContains(page, "Later today")
        self.tap("arrived", 8)
        self.tap("departed", 13)
        page = self.today(13, 5)
        # The next job comes before the first one's balance, which shows once both are done.
        self.assertEqual((page.context["hand"].job, page.context["hand"].state, page.context["later"]), (second, "before", []))
        self.assertNotContains(page, "Later today")
        with at(local(self.day, 18)):
            self.client.post(reverse("appointment-day-of", args=[second.pk, "departed"]))
        self.assertEqual((self.today(18, 5).context["hand"].job, self.today(18, 5).context["hand"].state), (self.job, "owed"))

    def test_the_next_three_jobs(self):
        ahead = [self.book(self.day + n * DAY) for n in (1, 2, 3, 6)]
        self.assertEqual(self.today().context["coming"], ahead[:3])
        # With none today, the first is the job at hand, and the next three follow it.
        page = self.today(day=self.day - DAY)
        self.assertEqual((page.context["hand"].job, page.context["coming"]), (self.job, ahead[:3]))
        self.assertContains(page, f"{self.day + DAY:%a} {(self.day + DAY).day}<small>8:00 AM</small>")

    def test_everyone_sees_every_job(self):
        Assignment.objects.create(appointment=self.job, staff_member=self.owner)
        self.client.force_login(self.helper_user)
        self.assertEqual(self.today().context["hand"].job, self.job)

    def test_canceled_jobs_are_not_there(self):
        second = self.book(self.day, 14)
        booking.cancel(second, "customer", self.owner_user)
        self.assertEqual(self.today().context["later"], [])

    def test_the_first_five_alerts_are_the_rows_of_alerts(self):
        for number in range(7):
            Message.objects.create(direction="inbound", kind=Message.Kind.HELP, phone=f"423555020{number}", body="HELP", status="received")
        page = self.client.get(reverse("today"))
        self.assertEqual((len(page.context["alert_items"]), page.context["alerts_open"]), (5, 7))
        full = self.client.get(reverse("alerts")).content.decode()
        def rows(html):
            return re.findall(r'<a class="row alert-detail" href="([^"]+)"', html)
        self.assertEqual(rows(page.content.decode()), rows(full)[:5])
        self.assertContains(page, '<button type="submit" class="alert-button">Done</button>', count=5)

    def test_no_alerts(self):
        self.assertContains(self.client.get(reverse("today")), "All clear.")

    def test_a_closed_day_is_one_gray_line(self):
        DateException.objects.create(date=self.day, kind=DateException.Kind.CLOSED, reason="Holiday")
        self.assertContains(self.today(), ">Closed: Holiday</a>")
        sunday = self.day + 5 * DAY
        with at(local(sunday)):
            self.client.force_login(self.owner_user)  # signed in that week
        page = self.today(day=sunday)
        self.assertTrue(page.context["off"][0])
        self.assertContains(page, "blocked off-line", count=1)

    def test_time_off_is_one_gray_line_with_its_title_for_managers_only(self):
        TimeOffEvent.objects.create(calendar="time_off", event_id="made-up", summary="Dentist", all_day=False, starts_at=local(self.day, 14),
                                    ends_at=local(self.day, 15), first_date=self.day, last_date=self.day, copied_at=timezone.now())
        self.assertContains(self.today(), "Dentist, 2:00 PM to 3:00 PM")
        self.client.force_login(self.helper_user)
        page = self.today()
        self.assertNotContains(page, "Dentist")
        self.assertContains(page, "Time off, 2:00 PM to 3:00 PM")

    def test_an_open_day_has_no_line(self):
        self.assertIsNone(self.today().context["off"])


class NextTests(TodayTestCase):
    def test_next_accepts_only_this_apps_own_addresses(self):
        home = reverse("appointment", args=[self.job.pk]) + "#day-of"
        for back, wanted in (("https://example.com/today/", home), ("//example.com/", home), ("javascript:alert(1)", home), ("", home),
                             (reverse("today"), reverse("today")), ("http://testserver/today/", "http://testserver/today/")):
            with self.subTest(back=back):
                Appointment.objects.filter(pk=self.job.pk).update(arrived_at=None)
                response = self.tap("arrived", 8, next=back)
                self.assertEqual(response["Location"], wanted)

    def test_a_refused_tap_comes_back_too(self):
        booking.cancel(self.job, "customer", self.owner_user)
        self.assertEqual(self.tap("arrived", 8)["Location"], reverse("today"))


class OpensOnTests(TodayTestCase):
    def choose(self, screen):
        return self.client.post(reverse("opens-on"), {"opens_on": screen})

    def test_it_opens_on_today_until_a_device_says_schedule(self):
        self.assertRedirects(self.client.get("/"), reverse("today"))
        self.assertRedirects(self.choose("schedule"), reverse("settings"))
        self.assertRedirects(self.client.get("/"), reverse("schedule"))
        self.assertContains(self.client.get(reverse("settings")), 'value="schedule" aria-current="true">Schedule</button>')
        # Another device keeps its own.
        phone = self.client_class()
        phone.force_login(self.owner_user)
        self.assertRedirects(phone.get("/"), reverse("today"))
        self.choose("today")
        self.assertRedirects(self.client.get("/"), reverse("today"))

    def test_the_cookie_lasts_like_the_schedules_view(self):
        cookie = self.choose("schedule").cookies["opens_on"]
        self.assertEqual((cookie["max-age"], cookie["httponly"], cookie["samesite"]), (schedule_views.COOKIE_AGE, True, "Lax"))

    def test_anything_else_changes_nothing(self):
        self.assertNotIn("opens_on", self.choose("elsewhere").cookies)
        self.client.cookies["opens_on"] = "elsewhere"
        self.assertRedirects(self.client.get("/"), reverse("today"))
        self.assertEqual(self.client.get(reverse("opens-on")).status_code, 405)

    def test_the_schedule_tab_still_opens_in_the_last_view_used(self):
        self.client.get(reverse("schedule"), {"view": "week"})
        self.choose("schedule")
        self.assertEqual(self.client.get("/", follow=True).context["view"], "week")


class NoticeTests(TodayTestCase):
    def test_old_time_off_and_used_up_lookups_are_one_line_each_on_both(self):
        with mock.patch("geo.google.public_share_used", return_value=True):
            for name in ("today", "schedule"):
                with self.subTest(name=name):
                    page = self.client.get(reverse(name))
                    self.assertContains(page, "<summary>Google calendars not connected.</summary>")
                    self.assertContains(page, "<summary>Website address lookups used up today.</summary>")
        for name in ("today", "schedule"):
            self.assertNotContains(self.client.get(reverse(name)), "data-lookups-used-up")

    def test_the_line_says_how_old_the_copy_is(self):
        from calendars import sync
        from calendars.models import SyncState

        now = timezone.now()
        with mock.patch("calendars.google.connected", return_value=True):
            self.assertEqual(sync.time_off_line(now), "Time Off not copied yet.")
            for minutes, line in ((30, None), (61, "Time Off last copied 61 minutes ago."), (200, "Time Off last copied 3 hours ago.")):
                SyncState.objects.update(time_off_copied_at=now - datetime.timedelta(minutes=minutes))
                self.assertEqual(sync.time_off_line(now), line)


class ToSettleTests(TodayTestCase):
    def test_unconfirmed_jobs_and_calendar_flags_are_one_line_in_every_view(self):
        from calendars.models import CalendarFlag

        Appointment.objects.filter(pk=self.job.pk).update(
            confirmation="unconfirmed", unconfirmed_reason="call", scheduled_start=timezone.now() + datetime.timedelta(hours=5))
        CalendarFlag.objects.create(kind=CalendarFlag.Kind.CLASH, appointment=self.job, summary="Dentist", starts_at=timezone.now())
        for view in schedule_views.VIEWS:
            with self.subTest(view=view):
                html = self.client.get(reverse("schedule"), {"view": view}).content.decode()
                fold = html.split('<details class="fold to-settle">')[1].split("</details>")[0]
                self.assertIn("<summary>2 to settle</summary>", fold)
                self.assertIn('id="calendar-flags-heading"', fold)
                self.assertIn('id="unconfirmed-heading"', fold)

    def test_nothing_to_settle_shows_no_line(self):
        self.assertNotContains(self.client.get(reverse("schedule")), "to settle")


class EveryViewTests(TodayTestCase):
    def test_each_view_shows_the_job_and_names_itself(self):
        for view, label in schedule_views.VIEWS.items():
            with self.subTest(view=view):
                page = self.client.get(reverse("schedule"), {"view": view, "date": self.day.isoformat()})
                self.assertContains(page, "Pat Example")
                self.assertContains(page, f"</svg>{label}\n")
                self.assertContains(page, 'class="date-bar"')

    def test_a_row_of_the_list(self):
        Assignment.objects.create(appointment=self.job, staff_member=self.helper)
        page = self.client.get(reverse("schedule"), {"view": "schedule", "date": self.day.isoformat()})
        self.assertContains(page, "8:00 AM<small>to 1:00</small>")
        self.assertContains(page, "Full Detail · 2019 Toyota RAV4, blue")
        self.assertContains(page, f"Calhoun · ${self.job.total_before_tax:,.2f} · Helper One")

    def test_the_date_bar_says_the_days(self):
        for first, last, title in ((20, 26, "Mar 20 – 26"), (30, 36, "Mar 30 – Apr 5"), (22, 22, None)):
            start = datetime.date(timezone.localdate().year, 3, 1)
            first, last = start + (first - 1) * DAY, start + (last - 1) * DAY
            self.assertEqual(schedule_views.span_title(first, last), title or formats.long_date(first))

    def test_times_in_one_half_of_the_day_say_it_once(self):
        self.assertEqual(formats.time_span(local(self.day, 8), local(self.day, 11)), "8:00–11:00 AM")
        self.assertEqual(formats.time_span(local(self.day, 8), local(self.day, 12)), "8:00 AM–12:00 PM")


class CompletedWordTests(TodayTestCase):
    """Departed is stored; Completed shows."""

    def words(self, page):
        """What a person reads: the page without its tags' insides."""
        return re.sub(r"<[^>]+>", " ", page.content.decode())

    def test_a_button_on_a_push_sent_before_the_change_still_works(self):
        moment = local(self.day, 14, 52)
        with at(moment):
            answer = self.client.post(notify.action_url(self.job, "departed")).json()
        self.assertEqual(answer, {"message": "Completed at 2:52 PM.", "open": reverse("appointment-payments", args=[self.job.pk])})
        self.job.refresh_from_db()
        self.assertEqual((self.job.status, self.job.departed_at), (Appointment.Status.COMPLETED, moment))

    def test_no_departed_on_any_screen(self):
        self.tap("arrived", 8)
        self.tap("departed", 13)
        self.job.refresh_from_db()
        day_of.edit_time(self.job, "departed", local(self.day, 13, 15), self.owner_user)
        # What is stored keeps the old word.
        self.assertTrue(self.job.history.filter(history_change_reason__startswith="Departed recorded").exists())
        self.assertEqual(VisitTimeEdit.objects.get().which, "departed")
        Log.objects.create(user=self.owner_user, category="departed", title="Departed? (test)", outcome="sent", at=timezone.now(), devices=1)
        for name, args, shown in (("appointment", [self.job.pk], "Completed edited"), ("notifications", [], "Completed? (test)"),
                                  ("time-on-site", [], "Arrived to Completed"), ("settings", [], ""), ("today", [], ""), ("schedule", [], ""),
                                  ("appointment-payments", [self.job.pk], ""), ("alerts", [], "")):
            with self.subTest(name=name):
                words = self.words(self.client.get(reverse(name, args=args)))
                self.assertNotRegex(words, r"(?i)\bdeparted\b")
                self.assertIn(shown, words)

    def test_no_template_or_push_says_departed(self):
        from pathlib import Path

        for path in (Path(__file__).parent / "templates/control").glob("*.html"):
            text = re.sub(r"{#.*?#}|{%.*?%}|{{.*?}}", "", path.read_text(), flags=re.S)
            self.assertNotRegex(re.sub(r"<[^>]+>", " ", text), r"(?i)\bdeparted\b", path.name)
        for category in notify.JOB_ALERTS:
            title, body, actions = notify.job_alert(self.fresh(), category, local(self.day, 13))
            self.assertNotRegex(" ".join([title, body, *(action.title for action in actions)]), r"(?i)\bdeparted\b")

    def fresh(self):
        return Appointment.objects.get(pk=self.job.pk)

    def test_errors_and_edits_say_completed(self):
        self.tap("arrived", 8)
        page = self.client.post(reverse("appointment-visit-edit", args=[self.job.pk]),
                                {"arrived_at": f"{self.day}T08:00", "departed_at": f"{self.day}T13:15"}, follow=True)
        self.assertContains(page, "Changed Completed.")
        self.assertContains(page, "Completed: none to")
