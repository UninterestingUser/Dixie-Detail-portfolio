"""Time Off and closed dates on the Schedule screen (decision 0167)."""

import datetime

from django.urls import reverse
from django.utils import timezone

from calendars import sync
from calendars.models import CalendarFlag, SyncState
from calendars.tests import TIME_OFF, SyncTestCase, all_day, timed
from scheduling.models import AffectedJob, DateException, RuleOverride, SettingsChange, TimeOffEvent

from . import action_items, schedule_views
from .blocked_time import rule_text
from .fixtures import local

VIEWS = tuple(schedule_views.VIEWS)
DAY = datetime.timedelta(days=1)


def a_tuesday():
    """A Tuesday at least two weeks ahead whose week is all in one month."""
    today = timezone.localdate()
    day = today + datetime.timedelta(days=(1 - today.weekday()) % 7 + 14)
    while (day - 2 * DAY).month != (day + 4 * DAY).month:
        day += 7 * DAY
    return day


class BlockedTimeTestCase(SyncTestCase):
    def setUp(self):
        super().setUp()
        self.day = a_tuesday()

    def add(self, body):
        """Add an event in Google and let the regular check copy it."""
        event_id = self.google.add_by_hand(TIME_OFF, body)
        self.assertTrue(sync.refresh_time_off())
        return event_id

    def get(self, view, day=None):
        return self.client.get(reverse("schedule"), {"view": view, "date": (day or self.day).isoformat()})

    def shown(self, page):
        """{date: [(label, times)]} of the blocked time a view shows; a bar's times are ""."""
        found, view = {}, page.context["view"]
        if view == "schedule":
            for day, entry in page.context["days"]:
                found[day] = entry["bars"] + [item["off"] for item in entry["entries"] if "off" in item]
        elif view == "month":
            for week in page.context["weeks"]:
                for cell in week:
                    found[cell["day"]] = [item["off"] for item in cell["entries"] if "off" in item]
        else:
            for column in page.context["columns"]:
                found[column.day] = column.bars + [block.off for block in column.blocks if block.off]
        return {day: [(off.label, off.times) for off in offs] for day, offs in found.items() if offs}

    def days_in(self, view, days):
        """The days of days the view shows when opened on self.day."""
        count = {"day": 1, "3day": 3, "week": 5}.get(view)
        return [day for day in days if count is None or self.day <= day < self.day + count * DAY]


class EveryViewTests(BlockedTimeTestCase):
    def test_a_timed_event_is_a_gray_block_at_its_times(self):
        self.add(timed(local(self.day, 14), local(self.day, 15, 30), summary="Dentist"))
        for view in VIEWS:
            with self.subTest(view=view):
                page = self.get(view)
                self.assertEqual(self.shown(page), {self.day: [("Dentist", "2:00 PM to 3:30 PM")]})
                self.assertContains(page, "blocked")
                self.assertContains(page, "Dentist")
                self.assertContains(page, "2:00 PM to 3:30 PM")
        column = self.get("day").context["columns"][0]
        self.assertEqual((column.blocks[0].start, column.blocks[0].end), (14 * 60, 15 * 60 + 30))
        self.assertFalse(column.closed)

    def test_an_all_day_event_is_a_bar_and_closes_the_day(self):
        self.add(all_day(self.day, summary="Beach"))
        for view in VIEWS:
            with self.subTest(view=view):
                page = self.get(view)
                self.assertEqual(self.shown(page), {self.day: [("Time off: Beach", "")]})
                self.assertContains(page, "Time off: Beach")
                self.assertContains(page, "losed")
        self.assertContains(self.get("schedule"), '<span class="badge state-off">Closed</span>', count=1)
        self.assertContains(self.get("day"), 'class="timegrid-column closed')
        cell = next(c for week in self.get("month").context["weeks"] for c in week if c["day"] == self.day)
        self.assertTrue(cell["closed"])

    def test_a_multi_day_event_is_on_every_day_it_covers(self):
        self.add(all_day(self.day, 4, summary="Beach"))
        days = [self.day + n * DAY for n in range(4)]
        for view in VIEWS:
            with self.subTest(view=view):
                wanted = {day: [("Time off: Beach", "")] for day in self.days_in(view, days)}
                self.assertEqual(self.shown(self.get(view)), wanted)

    def test_a_timed_event_over_several_days_has_its_part_of_each(self):
        self.add(timed(local(self.day, 20), local(self.day + 2 * DAY, 10), summary="Trip"))
        parts = {self.day: "From 8:00 PM", self.day + DAY: "All day", self.day + 2 * DAY: "Until 10:00 AM"}
        for view in VIEWS:
            with self.subTest(view=view):
                wanted = {day: [("Trip", parts[day])] for day in self.days_in(view, parts)}
                self.assertEqual(self.shown(self.get(view)), wanted)
        blocks = [column.blocks[0] for column in self.get("3day").context["columns"]]
        self.assertEqual([(b.start, b.end) for b in blocks], [(20 * 60, 24 * 60), (0, 24 * 60), (0, 10 * 60)])

    def test_every_occurrence_of_a_repeating_event_shows(self):
        self.add(timed(local(self.day, 12), local(self.day, 13), summary="Class", recurrence=["RRULE:FREQ=DAILY;COUNT=3"]))
        self.add(all_day(self.day, summary="Off", recurrence=["RRULE:FREQ=DAILY;COUNT=3"]))
        days = [self.day + n * DAY for n in range(3)]
        for view in VIEWS:
            with self.subTest(view=view):
                wanted = {day: [("Time off: Off", ""), ("Class", "12:00 PM to 1:00 PM")] for day in self.days_in(view, days)}
                self.assertEqual(self.shown(self.get(view)), wanted)

    def test_an_event_ending_at_midnight_stays_off_the_next_day(self):
        self.add(timed(local(self.day, 22), local(self.day + DAY, 0), summary="Late"))
        self.assertEqual(self.shown(self.get("3day")), {self.day: [("Late", "10:00 PM to 12:00 AM")]})

    def test_dates_closed_in_the_control_app_show_the_same_way(self):
        closed = DateException.objects.create(date=self.day, kind=DateException.Kind.CLOSED, reason="Holiday")
        url = reverse("schedule-closed-date", args=[closed.pk])
        for view in VIEWS:
            with self.subTest(view=view):
                page = self.get(view)
                self.assertEqual(self.shown(page), {self.day: [("Closed: Holiday", "")]})
                self.assertContains(page, url)
        detail = self.client.get(url)
        self.assertContains(detail, "Holiday")
        self.assertContains(detail, "Closed in the control app")
        self.assertNotContains(detail, "Open in Google Calendar")

    def test_no_view_calls_google(self):
        self.add(all_day(self.day, summary="Beach"))
        before = list(self.google.calls)
        for view in VIEWS:
            self.get(view)
        self.client.get(reverse("schedule-time-off", args=[TimeOffEvent.objects.get().pk]))
        self.assertEqual(self.google.calls, before)

    def test_the_schedule_list_pages_through_blocked_days(self):
        self.add(all_day(self.day, schedule_views.CHUNK + 5, summary="Long trip"))
        page = self.get("schedule")
        self.assertEqual(len(page.context["days"]), schedule_views.CHUNK)
        after = page.context["after"]
        more = self.client.get(reverse("schedule-more"), {"after": after.isoformat()})
        self.assertEqual(len(more.context["days"]), 5)
        earlier = self.client.get(reverse("schedule-more"), {"before": after.isoformat()})
        self.assertEqual(earlier.context["days"][-1][0], after - DAY)

    def test_a_full_month_box_counts_what_it_leaves_out(self):
        for hour in (9, 11, 13, 15):
            self.add(timed(local(self.day, hour), local(self.day, hour + 1), summary=f"Errand {hour}"))
        self.assertContains(self.get("month"), "+2 more")


class LabelTests(BlockedTimeTestCase):
    def test_only_managers_see_titles(self):
        self.book(self.day)
        self.add(timed(local(self.day, 10), local(self.day, 11), summary="Dentist"))
        self.add(all_day(self.day, summary="Beach"))
        for view in VIEWS:
            page = self.get(view)
            self.assertContains(page, "Dentist")
            self.assertContains(page, "Beach")
        self.client.force_login(self.helper_user)
        for view in VIEWS:
            with self.subTest(view=view):
                page = self.get(view)
                self.assertNotContains(page, "Dentist")
                self.assertNotContains(page, "Beach")
                self.assertContains(page, "Time off")
        more = self.client.get(reverse("schedule-more"), {"after": self.day.isoformat()})
        self.assertContains(more, "Time off")
        self.assertNotContains(more, "Dentist")
        for event in TimeOffEvent.objects.all():
            detail = self.client.get(reverse("schedule-time-off", args=[event.pk]))
            self.assertContains(detail, "<h1>Time off</h1>")
            self.assertNotContains(detail, event.summary)

    def test_an_event_with_no_title_is_time_off(self):
        self.add(all_day(self.day))
        self.assertEqual(self.shown(self.get("day")), {self.day: [("Time off", "")]})


class TitlesElsewhereTests(BlockedTimeTestCase):
    """Titles are for managers on every other screen too."""

    def seen_by(self, get):
        """The page as the manager and then as the helper gets it."""
        pages = []
        for user in (self.owner_user, self.helper_user):
            self.client.force_login(user)
            pages.append(get())
        return pages

    def assert_hidden(self, get, title="Dentist"):
        manager, helper = self.seen_by(get)
        self.assertContains(manager, title)
        self.assertNotContains(helper, title)
        self.assertContains(helper, "ime off")

    def test_the_rules_words(self):
        for text, plain in (
            ("Time Off all day: Beach, then home", "Time off all day"),
            ("Overlaps Dentist, 9:00 AM to 10:00 AM checkup, 10:00 AM to 11:30 AM", "Overlaps time off, 10:00 AM to 11:30 AM"),
            ("Sunday is a closed day", "Sunday is a closed day"),
        ):
            self.assertEqual(rule_text(text, True), text)
            self.assertEqual(rule_text(text, False), plain)

    def test_a_jobs_page_and_alerts(self):
        job = self.book(self.day)
        self.add(timed(local(self.day, 10), local(self.day, 11), summary="Dentist"))
        RuleOverride.objects.create(appointment=job, start=job.scheduled_start, reason="Asked for it", made_by=self.owner_user,
                                    rules_broken=["Overlaps Dentist, 10:00 AM to 11:00 AM"])
        self.assert_hidden(lambda: self.client.get(reverse("appointment", args=[job.pk])))
        self.assert_hidden(lambda: self.client.get(reverse("alerts")))
        [clash] = [item for item in action_items.items(self.helper_user) if item.kind == "clash"]
        self.assertEqual(clash.detail, "Time off")

    def test_the_off_hours_alert(self):
        self.add(timed(local(self.day, 10), local(self.day, 11), summary="Dentist"))
        url = reverse("appointment-new", args=[self.customer.pk])
        self.assert_hidden(lambda: self.client.post(url, self.booking_data(self.day)))
        self.add(all_day(self.day, summary="Beach"))
        self.assert_hidden(lambda: self.client.post(url, self.booking_data(self.day)), "Beach")

    def test_a_job_a_settings_change_affects(self):
        change = SettingsChange.objects.create(summary="Hours changed", made_by=self.owner_user)
        AffectedJob.objects.create(change=change, appointment=self.book(self.day), rules_broken=["Time Off all day: Dentist"])
        self.assert_hidden(lambda: self.client.get(reverse("scheduling-change", args=[change.pk])))


class DetailTests(BlockedTimeTestCase):
    def test_the_detail_is_read_only_with_a_link_to_google(self):
        event_id = self.add(timed(local(self.day, 14), local(self.day, 15), summary="Dentist"))
        event = TimeOffEvent.objects.get()
        self.assertEqual(event.event_id, event_id)
        url = reverse("schedule-time-off", args=[event.pk])
        self.assertContains(self.get("day"), f'href="{url}?date={self.day.isoformat()}"')
        page = self.client.get(url, {"date": self.day.isoformat()})
        for text in ("Dentist", "2:00 PM", "3:00 PM", "Dixie Detail Time Off calendar", "Open in Google Calendar"):
            self.assertContains(page, text)
        self.assertContains(page, f'href="https://www.google.com/calendar/event?eid={event_id}"')
        self.assertContains(page, f'href="{reverse("schedule")}?date={self.day.isoformat()}"')
        self.assertNotContains(page, "<textarea")
        self.assertEqual(self.client.post(url).status_code, 405)

    def test_only_an_https_link_is_kept(self):
        self.add(all_day(self.day, summary="Off", htmlLink="javascript:alert(1)"))
        event = TimeOffEvent.objects.get()
        self.assertEqual(event.link, "")
        self.assertNotContains(self.client.get(reverse("schedule-time-off", args=[event.pk])), "Open in Google Calendar")

    def test_an_event_added_to_jobs_by_hand_says_so(self):
        self.google.add_by_hand("jobs", timed(local(self.day, 14), local(self.day, 15), summary="By hand"))
        sync.check_round()
        self.assertEqual(self.shown(self.get("day")), {self.day: [("By hand", "2:00 PM to 3:00 PM")]})
        page = self.client.get(reverse("schedule-time-off", args=[TimeOffEvent.objects.get().pk]))
        self.assertContains(page, "Dixie Detail Jobs calendar, added by hand")


class ClashTests(BlockedTimeTestCase):
    def setUp(self):
        super().setUp()
        self.job = self.book(self.day)
        self.event_id = self.add(timed(local(self.day, 10), local(self.day, 11), summary="Dentist"))
        self.url = reverse("appointment", args=[self.job.pk])

    def test_a_job_and_the_block_over_it_both_show_with_the_flag_on_the_job(self):
        for view in VIEWS:
            with self.subTest(view=view):
                page = self.get(view)
                self.assertEqual(self.shown(page), {self.day: [("Dentist", "10:00 AM to 11:00 AM")]})
                html = page.content.decode()
                view_html = html[html.index('class="schedule-view'):]
                job = view_html[view_html.index(f'href="{self.url}"'):]
                self.assertIn("Time Off clash</span>", job[:job.index("</a>")])
        blocks = self.get("day").context["columns"][0].blocks
        self.assertEqual([(b.lane, b.lanes) for b in blocks], [(0, 2), (1, 2)])

    def test_a_kept_clash_says_kept_while_they_overlap(self):
        flag = CalendarFlag.objects.get(kind=CalendarFlag.Kind.CLASH)
        self.client.post(reverse("calendar-flag", args=[flag.pk]), {"action": "keep"})
        for view in VIEWS:
            self.assertContains(self.get(view), "Time Off clash, kept")
        self.google.edit_by_hand(TIME_OFF, self.event_id, **timed(local(self.day, 19), local(self.day, 20)))
        sync.refresh_time_off()
        for view in VIEWS:
            self.assertNotContains(self.get(view), "Time Off clash")


class CopyTests(BlockedTimeTestCase):
    def test_the_out_of_date_warning_is_first_in_every_view(self):
        self.add(all_day(self.day, summary="Beach"))
        for minutes, warned in ((59, False), (61, True)):
            SyncState.objects.update(time_off_copied_at=self.later(minutes=-minutes))
            for view in VIEWS:
                with self.subTest(view=view, minutes=minutes):
                    html = self.get(view).content.decode()
                    main = html[html.index("<main "):]
                    self.assertEqual("The Time Off calendar was last copied" in main, warned)
                    if warned:
                        self.assertLess(main.index("last copied 61 minutes ago"), main.index('<div class="schedule-view'))

    def test_past_time_off_stays_on_the_schedule(self):
        today = timezone.localdate()
        past = today - 5 * DAY
        fields = {"calendar": "time_off", "copied_at": timezone.now()}
        TimeOffEvent.objects.create(event_id="past-day", summary="Past day", all_day=True, first_date=past, last_date=past, **fields)
        TimeOffEvent.objects.create(event_id="past-hour", summary="Past hour", starts_at=local(past, 9), ends_at=local(past, 10),
                                    first_date=past, last_date=past, **fields)
        TimeOffEvent.objects.create(event_id="deleted", summary="Deleted in Google", all_day=True, first_date=self.day,
                                    last_date=self.day, **fields)
        sync.refresh_time_off()
        self.assertEqual(self.shown(self.get("day", past)), {past: [("Time off: Past day", ""), ("Past hour", "9:00 AM to 10:00 AM")]})
        self.assertEqual(self.shown(self.get("day")), {})


class DaylightSavingTests(BlockedTimeTestCase):
    """Fixed dates either side of the 2027 clock changes, as Google sends
    them, in UTC."""

    def store(self, *spans):
        found = {}
        for number, (start, end) in enumerate(spans):
            event = {"summary": "Class", "start": {"dateTime": start}, "end": {"dateTime": end}}
            found[f"visit{number}"] = sync.busy_copy(event, TimeOffEvent.Calendar.TIME_OFF)
        sync.replace_copy(TimeOffEvent.Calendar.TIME_OFF, found)

    def test_a_weekly_event_keeps_its_eastern_time_across_both_changes(self):
        for before, after, utc_before, utc_after in (
            (datetime.date(2027, 3, 13), datetime.date(2027, 3, 14), 14, 13),
            (datetime.date(2027, 11, 6), datetime.date(2027, 11, 7), 13, 14),
        ):
            self.store(*[(f"{day}T{hour}:00:00Z", f"{day}T{hour + 1}:00:00Z") for day, hour in ((before, utc_before), (after, utc_after))])
            for view in VIEWS:
                with self.subTest(view=view, change=after):
                    shown = {}
                    for day in (before, after):
                        shown.update(self.shown(self.get(view, day)))
                    self.assertEqual(shown, {day: [("Class", "9:00 AM to 10:00 AM")] for day in (before, after)})
            block = self.get("day", after).context["columns"][0].blocks[0]
            self.assertEqual((block.start, block.end), (9 * 60, 10 * 60))

    def test_an_event_through_the_repeated_hour_still_has_a_block(self):
        # 1:30 AM daylight time to 1:15 AM standard time, 45 minutes later.
        day = datetime.date(2027, 11, 7)
        self.store((f"{day}T05:30:00Z", f"{day}T06:15:00Z"))
        block = self.get("day", day).context["columns"][0].blocks[0]
        self.assertEqual((block.start, block.end), (90, 105))
        self.assertEqual(block.off.times, "1:30 AM to 1:15 AM")
