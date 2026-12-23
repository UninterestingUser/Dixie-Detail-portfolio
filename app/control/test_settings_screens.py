"""The settings screens (decision 0183): a closed fold sends its values and
never hides a mistake, the settings form and the Closed days forms inside
it stay apart, and Texts keeps its parts and its two forms. Each form is
read from the page and sent as a browser would send it. Every name and
number is made up."""

import datetime
from html.parser import HTMLParser
from unittest import mock

from django.forms.models import model_to_dict
from django.urls import reverse
from django.utils import timezone

from messaging.models import TextSchedule
from scheduling.models import DateException, OpenWeekday, SchedulingSettings, SettingsChange

from .fixtures import JobsTestCase, TailnetClient
from .scheduling_forms import SchedulingSettingsForm

VOID = {"input", "br", "hr", "img", "link", "meta", "use", "path"}


class Page(HTMLParser):
    """The forms of a page as a browser reads them: each control with the
    form it belongs to (its form attribute, or the form around it), whether
    it is off, and the folds around it, as {the fold's words: open or not}."""

    def __init__(self, html):
        super().__init__()
        self.stack, self.controls, self.actions, self.folds, self.errors = [], [], {}, [], []
        self.select = self.area = self.error = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.actions[attrs.get("id")] = attrs.get("action")
        if tag == "details":
            attrs["fold"] = {"open": "open" in attrs, "words": ""}
            self.folds.append(attrs["fold"])
        if tag in ("input", "select", "textarea", "button") and attrs.get("name"):
            around = [a for t, a in self.stack if t == "form"]
            control = {
                "tag": tag, "name": attrs["name"], "type": attrs.get("type", ""), "value": attrs.get("value", ""), "attrs": attrs,
                "form": attrs.get("form") or (around[-1].get("id") if around else None),
                "off": "disabled" in attrs or any(t == "fieldset" and "disabled" in a for t, a in self.stack),
                "folds": [a["fold"] for t, a in self.stack if t == "details"],
            }
            self.controls.append(control)
            if tag == "select":
                self.select, control["value"] = control, None
            if tag == "textarea":
                self.area, control["value"] = control, ""
        if tag == "option" and self.select is not None and ("selected" in attrs or self.select["value"] is None):
            self.select["value"] = attrs.get("value", "")
        if "error" in (attrs.get("class") or "").split():
            self.error = {"words": "", "folds": [a["fold"] for t, a in self.stack if t == "details"], "tag": tag}
            self.errors.append(self.error)
        if tag not in VOID:
            self.stack.append((tag, attrs))

    def handle_endtag(self, tag):
        if tag == "select":
            self.select = None
        if tag == "textarea":
            self.area = None
        if self.error and self.error["tag"] == tag:
            self.error = None
        if any(open_tag == tag for open_tag, _ in self.stack):
            while self.stack.pop()[0] != tag:
                pass

    def handle_data(self, data):
        if self.area is not None:
            self.area["value"] += data
        if self.error is not None:
            self.error["words"] += data
        if any(tag == "summary" for tag, _ in self.stack):
            next(a for t, a in reversed(self.stack) if t == "details")["fold"]["words"] += data

    def sent(self, form):
        """What a browser sends for the form with this id."""
        return {c["name"]: c["value"] or ("on" if c["type"] == "checkbox" else "") for c in self.controls
                if c["form"] == form and not c["off"] and c["tag"] != "button" and c["name"] != "csrfmiddlewaretoken"
                and (c["type"] not in ("checkbox", "radio") or "checked" in c["attrs"])}

    def fold(self, words):
        return next(fold for fold in self.folds if words in fold["words"])


class SettingsTestCase(JobsTestCase):
    def setUp(self):
        super().setUp()
        SchedulingSettings.get()
        self.staff = TailnetClient()
        self.staff.force_login(self.helper_user)

    def page(self, name, client=None):
        return Page((client or self.client).get(reverse(name)).content.decode())


class BookingRulesTests(SettingsTestCase):
    def stored(self):
        return (model_to_dict(SchedulingSettings.get()), list(OpenWeekday.objects.order_by("weekday").values()))

    def add_closed_day(self, days=20, **values):
        return DateException.objects.create(date=timezone.localdate() + datetime.timedelta(days=days), **{"kind": "closed", **values})

    def test_every_field_is_on_the_screen_inside_a_fold(self):
        page = self.page("scheduling-settings")
        in_form = {c["name"]: c for c in page.controls if c["form"] == "rules"}
        self.assertEqual({name for _, names in SchedulingSettingsForm.FOLDS.values() for name in names}, set(SchedulingSettingsForm.Meta.fields))
        for name in SchedulingSettingsForm.Meta.fields:
            self.assertEqual(len(in_form[name]["folds"]), 1, name)

    def test_each_day_reads_on_one_line_with_no_am_or_pm(self):
        page = self.page("scheduling-settings")
        self.assertEqual(" ".join(page.fold("Monday")["words"].split()), "Monday: 8:00–6:00 · latest start 9:00")
        self.assertEqual(" ".join(page.fold("Sunday")["words"].split()), "Sunday: Closed")

    def test_each_fold_reads_its_current_value(self):
        self.add_closed_day()
        SchedulingSettings.objects.update(default_staff=self.helper)
        page = self.page("scheduling-settings")
        now = SchedulingSettings.get()
        for name, value in (
            ("Limits", f"{now.lead_time}-day lead · {now.website_window} days"), ("Closed days", "1 coming up"),
            ("Setup and breakdown", f"{now.setup_minutes_one_person} + {now.breakdown_minutes_one_person} min"),
            ("Between jobs", f"{now.minimum_gap_minutes} min"), ("Leaving", f"{now.leave_buffer_minutes} min early"),
            ("New customers", f"Hold up to {now.unconfirmed_new_customers}"), ("Time Off", f"Every {now.time_off_check_minutes} min"),
            ("Default staff", "Helper One"),
        ):
            with self.subTest(fold=name):
                fold = page.fold(name)
                self.assertEqual(fold["words"], name + value)
                self.assertFalse(fold["open"])

    def test_saving_with_every_fold_closed_keeps_every_value(self):
        # Values unlike the launch ones, so a field sent back as a default would show.
        settings = SchedulingSettings.get()
        for name, value in {"lead_time": 30, "lead_time_unit": "hours", "website_window": 2, "website_window_unit": "months", "control_app_window": 13,
                            "control_app_window_unit": "months", "setup_minutes_one_person": 37, "breakdown_minutes_one_person": 23,
                            "minimum_gap_minutes": 41, "time_off_buffer_minutes": 17, "time_off_check_minutes": 7, "stale_copy_warning_minutes": 33,
                            "leave_buffer_minutes": 11, "drive_refresh_time": datetime.time(5, 45), "drive_change_note_minutes": 9,
                            "default_staff": self.helper, "unconfirmed_per_number": 2, "unconfirmed_new_customers": 6, "unconfirmed_banner_hours": 47}.items():
            setattr(settings, name, value)
        settings.save()
        # A stored time off the half hour is offered as it is.
        OpenWeekday.objects.filter(weekday=2).update(opens_at=datetime.time(8, 10), latest_start=datetime.time(9, 40))
        self.add_closed_day()
        before = self.stored()
        page = self.page("scheduling-settings")
        self.assertFalse(any(fold["open"] for fold in page.folds))
        with mock.patch("control.scheduling_views.request_rebuild") as rebuild, self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(page.actions["rules"], page.sent("rules"))
        self.assertRedirects(response, reverse("scheduling-settings"))
        self.assertEqual(self.stored(), before)
        self.assertEqual(DateException.objects.count(), 1)
        rebuild.assert_not_called()

    def test_the_website_is_rebuilt_when_its_window_changes_on_the_screen(self):
        page = self.page("scheduling-settings")
        with mock.patch("control.scheduling_views.request_rebuild") as rebuild, self.captureOnCommitCallbacks(execute=True):
            self.client.post(page.actions["rules"], {**page.sent("rules"), "website_window": "45"})
        self.assertEqual(SchedulingSettings.get().website_window, 45)
        rebuild.assert_called_once_with("website scheduling window changed")

    def test_a_mistake_inside_a_closed_fold_opens_it_and_shows_the_error(self):
        sent = self.page("scheduling-settings").sent("rules")
        before = self.stored()
        for fold, name, value in (
            ("Limits", "lead_time", "2.5"), ("Setup and breakdown", "setup_minutes_one_person", "soon"),
            ("Between jobs", "minimum_gap_minutes", ""), ("Leaving", "drive_refresh_time", "early"),
            ("New customers", "unconfirmed_new_customers", "-1"), ("Time Off", "time_off_check_minutes", ""),
            ("Default staff", "default_staff", "0"),
        ):
            with self.subTest(fold=fold):
                html = self.client.post(reverse("scheduling-settings"), {**sent, name: value}).content.decode()
                page = Page(html)
                self.assertEqual([f["words"] for f in page.folds if f["open"]], [f"{fold}Check this"])
                self.assertEqual([error["folds"] for error in page.errors], [[page.fold(fold)]])
                self.assertIn(f"Not saved. Check {fold}.", html)
                self.assertEqual(self.stored(), before)

    def test_a_mistake_in_a_day_opens_its_line_and_the_rest_typed_is_kept(self):
        sent = self.page("scheduling-settings").sent("rules")
        html = self.client.post(reverse("scheduling-settings"), {**sent, "day1-latest_start": "18:00", "minimum_gap_minutes": "75"}).content.decode()
        page = Page(html)
        self.assertEqual([" ".join(f["words"].split()) for f in page.folds if f["open"]], ["Tuesday: Check the hours"])
        self.assertIn("The latest start is from the Open time to before Close.", page.errors[0]["words"])
        self.assertIn("Not saved. Check Tue.", html)
        # Corrected, both go through.
        self.assertEqual(page.fold("Between jobs")["words"], "Between jobs75 min")
        self.client.post(page.actions["rules"], {**page.sent("rules"), "day1-latest_start": "10:00"})
        self.assertEqual(OpenWeekday.objects.get(weekday=1).latest_start, datetime.time(10))
        self.assertEqual(SchedulingSettings.get().minimum_gap_minutes, 75)

    def test_a_closed_day_is_added_changed_and_removed_from_its_own_forms(self):
        before = self.stored()
        page = self.page("scheduling-settings")
        self.assertFalse({"date", "kind", "reason"} & set(page.sent("rules")))
        day = timezone.localdate() + datetime.timedelta(days=12)
        self.assertEqual(page.sent("closed-day")["kind"], "closed")
        self.client.post(page.actions["closed-day"], {**page.sent("closed-day"), "date": day.isoformat(), "reason": "Invented holiday"})
        exception = DateException.objects.get()
        self.assertEqual((exception.date, exception.kind, exception.reason), (day, "closed", "Invented holiday"))
        page = self.page("scheduling-settings")
        own = f"closed-day-{exception.pk}"
        self.assertEqual({k: v for k, v in page.sent(own).items() if v}, {"date": day.isoformat(), "kind": "closed", "reason": "Invented holiday"})
        self.client.post(page.actions[own], {**page.sent(own), "kind": "hours", "opens_at": "10:00", "closes_at": "15:00", "latest_start": "11:00"})
        exception.refresh_from_db()
        self.assertEqual((exception.kind, exception.latest_start), ("hours", datetime.time(11)))
        page = self.page("scheduling-settings")
        self.assertIn("10:00–3:00 · latest start 11:00 · Invented holiday", page.fold("latest start 11:00 · ")["words"])
        self.client.post(page.actions[own + "-remove"], page.sent(own + "-remove"))
        self.assertFalse(DateException.objects.exists())
        self.assertEqual(self.stored(), before)

    def test_a_mistake_in_a_closed_day_opens_the_fold_and_keeps_what_was_typed(self):
        exception = self.add_closed_day()
        day = timezone.localdate() + datetime.timedelta(days=12)
        for date, form in ((day, "closed-day"), (exception.date, f"closed-day-{exception.pk}")):
            with self.subTest(form=form):
                html = self.client.post(reverse("date-exception-add"), {"date": date.isoformat(), "kind": "hours", "opens_at": "10:00", "closes_at": "09:00",
                                                                         "latest_start": "10:00", "reason": "Invented event"}).content.decode()
                page = Page(html)
                self.assertEqual([len(error["folds"]) for error in page.errors], [2, 2])
                self.assertTrue(all(fold["open"] for error in page.errors for fold in error["folds"]))
                self.assertIn("Closed daysCheck this", page.fold("Closed days")["words"])
                self.assertIn("Not saved. Check Closed days.", html)
                self.assertEqual((page.sent(form)["date"], page.sent(form)["closes_at"], page.sent(form)["reason"]), (date.isoformat(), "09:00", "Invented event"))
                # The settings form still goes to its own address.
                self.assertEqual(page.actions["rules"], reverse("scheduling-settings"))
        self.assertEqual(DateException.objects.get().kind, "closed")

    def test_staff_see_every_value_and_can_change_none(self):
        self.add_closed_day()
        html = self.staff.get(reverse("scheduling-settings")).content.decode()
        page = Page(html)
        self.assertEqual(set(page.actions), {"rules"} | set(page.actions) - {"closed-day"})
        self.assertNotIn("closed-day", page.actions)
        self.assertEqual(page.sent("rules"), {})
        self.assertNotIn(">Save<", html)
        self.assertEqual(html.count("Managers only."), 1)
        self.assertEqual(page.fold("Closed days")["words"], "Closed days1 coming up")
        self.assertEqual(self.staff.post(reverse("date-exception-add"), {}).status_code, 403)

    def test_the_affected_jobs_screen_keeps_its_choices(self):
        change = SettingsChange.objects.create(summary="Saved the scheduling settings", made_by=self.owner_user)
        page = self.client.get(reverse("scheduling-change", args=[change.pk]))
        self.assertContains(page, 'name="all" value="keep">Keep all<')
        self.assertContains(page, "A booked job never moves on its own")


class TextsScreenTests(SettingsTestCase):
    def forms(self, html):
        """The two forms' controls: neither has an id, so they are told apart by their hidden form field."""
        page = Page(html)
        split = next(i for i, c in enumerate(page.controls) if c["name"] == "form" and c["value"] == "keywords")
        whole = page.controls
        found = {}
        for name, controls in (("schedule", whole[:split]), ("keywords", whole[split:])):
            page.controls = controls
            found[name] = page.sent(None)
        page.controls = whole
        return page, found

    def test_the_four_parts_hold_every_old_heading(self):
        html = self.client.get(reverse("texts-settings")).content.decode()
        starts = [html.index(f'data-part="{part}"') for part in ("status", "timing", "wording", "log")]
        self.assertEqual(starts, sorted(starts))
        for heading, part, after in (("sending-heading", "status", "timing"), ("scheduled-heading", "timing", "wording"), ("keyword-replies", "timing", "wording"),
                                     ("notes-heading", "wording", "log"), ("wording-heading", "wording", "log"), ("recent-texts", "log", None)):
            with self.subTest(heading=heading):
                inside = html[html.index(f'data-part="{part}"'):html.index(f'data-part="{after}"') if after else None]
                self.assertIn(f'<h2 id="{heading}">', inside)
        for part in ("status", "wording", "timing", "log"):
            self.assertIn(f'href="#{part}" data-shows-part="{part}"', html)

    def test_each_form_saves_only_its_own_settings_and_keeps_the_rest(self):
        TextSchedule.objects.update_or_create(pk=1, defaults={
            "reminder_on": False, "reminder_time": datetime.time(16, 10), "advance_days_before": 6, "advance_min_lead_days": 20, "review_delay_minutes": 95,
            "review_quiet_hours_time": datetime.time(9, 50), "review_once_in_days": 77, "on_my_way_names_staff": False, "help_reply_on": True})
        fields = [field.name for field in TextSchedule._meta.fields if field.name != "updated_at"]
        before = model_to_dict(TextSchedule.get(), fields)
        _, sent = self.forms(self.client.get(reverse("texts-settings")).content.decode())
        for form, anchor in (("schedule", "#timing"), ("keywords", "#keyword-replies")):
            response = self.client.post(reverse("texts-settings"), sent[form])
            self.assertRedirects(response, reverse("texts-settings") + anchor, fetch_redirect_response=False)
            self.assertEqual(model_to_dict(TextSchedule.get(), fields), before)
        self.client.post(reverse("texts-settings"), {**sent["keywords"], "opt_in_reply_on": "on"})
        self.assertEqual(model_to_dict(TextSchedule.get(), fields), {**before, "opt_in_reply_on": True})

    def test_opened_the_screen_has_its_values_and_no_mistakes(self):
        # Until V2.0 the timing form opened as if an empty one had been sent: blank, off and refused.
        page, sent = self.forms(self.client.get(reverse("texts-settings")).content.decode())
        self.assertEqual(page.errors, [])
        self.assertEqual((sent["schedule"]["reminder_on"], sent["schedule"]["reminder_time"]), ("on", "17:00"))

    def test_a_mistake_in_a_closed_line_opens_it(self):
        _, sent = self.forms(self.client.get(reverse("texts-settings")).content.decode())
        for line, name, value in (("Reminder", "reminder_time", "22:00"), ("Advance reminder", "advance_days_before", "1"), ("Review request", "review_once_in_days", "often")):
            with self.subTest(line=line):
                page = Page(self.client.post(reverse("texts-settings"), {**sent["schedule"], name: value}).content.decode())
                self.assertEqual([fold["words"] for fold in page.folds if fold["open"]], [f"{line}Check this"])
                self.assertTrue(page.errors[0]["folds"][0]["open"])

    def test_staff_see_the_timing_and_can_change_none(self):
        html = self.staff.get(reverse("texts-settings")).content.decode()
        self.assertIn("5:00 PM the day before", html)
        self.assertNotIn(">Save", html)
        page = Page(html)
        self.assertTrue(all(c["off"] for c in page.controls if c["name"] in ("reminder_on", "review_once_in_days", "help_reply_on")))


class TimeOnSiteTests(SettingsTestCase):
    def test_the_difference_is_in_words_in_hours_and_minutes(self):
        from .day_of_views import against_estimate

        for minutes, words in ((85, "1 hour 25 min longer"), (-25, "25 min shorter"), (0, "As estimated"), (None, "No estimate")):
            self.assertEqual(against_estimate(minutes), words)


class LocationsScreenTests(SettingsTestCase):
    def test_a_mistake_opens_its_fold_and_a_save_as_shown_keeps_every_value(self):
        from geo.models import LocationSettings

        settings = LocationSettings.get()
        settings.routes_daily_cap, settings.estimate_speed_mph = 123, 37
        settings.save()
        before = model_to_dict(settings)
        page = self.page("location-settings")
        self.client.post(reverse("location-settings"), page.sent(None))
        self.assertEqual(model_to_dict(LocationSettings.get()), before)
        refused = Page(self.client.post(reverse("location-settings"), {**page.sent(None), "estimate_speed_mph": "fast"}).content.decode())
        self.assertEqual([fold["words"] for fold in refused.folds if fold["open"]], ["Drive-time estimatesCheck this"])


class ReviewFormTests(SettingsTestCase):
    def test_a_review_saved_as_shown_keeps_its_rating_and_switch(self):
        from marketing.models import Review

        review = Review.objects.create(name="Lee Z.", text="An invented review.", reviewed_on=datetime.date(2026, 11, 1), stars=4, shown=False)
        url = reverse("site-review", args=[review.pk])
        page = Page(self.client.get(url).content.decode())
        with mock.patch("control.site_review_views.request_rebuild", create=True):
            self.client.post(url, page.sent(None))
        review.refresh_from_db()
        self.assertEqual((review.stars, review.shown, review.text), (4, False, "An invented review."))
