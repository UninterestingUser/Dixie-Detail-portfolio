"""The text templates (decision 0133): the wording, copied into the
database to start and edited in the control app, and the rules in
data/message-templates.yaml it can't break: the "Dixie Detail:" start, the
STOP line where it belongs, only the placeholders allowed, and the length.
Every number and text is made up."""

import datetime
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from control.fixtures import JobsTestCase, local, open_day
from customers.models import Consent

from . import outbox, placeholders, templates
from .models import Message, MessageTemplate
from .testing import FakeQuo

WITH_STOP_LINE = {"confirmation_request", "booking_confirmation", "reminder", "advance_reminder"}
# The replies to the customer's own HELP and START, tied to no job (decision 0162).
KEYWORD_REPLIES = {"help_reply", "opt_in_reply"}


class RulesTests(TestCase):
    def test_the_starting_wording_is_copied_in_and_passes_its_own_checks(self):
        for key, template in templates.all_templates().items():
            with self.subTest(key=key):
                self.assertEqual(MessageTemplate.objects.get(key=key).text, templates.rules_for(key).default_text)
                self.assertEqual(templates.check_wording(key, template.text), [])

    def test_the_stop_line_where_it_belongs(self):
        self.assertEqual({key for key, rules in templates.all_rules().items() if rules.stop_line}, WITH_STOP_LINE)

    def test_the_booking_texts_need_consent_and_wait_out_quiet_hours(self):
        for key in ("change_notice", "cancellation_notice", "cancellation_notice_series", "reminder", "advance_reminder",
                    "review_request"):
            with self.subTest(key=key):
                rules = templates.rules_for(key)
                self.assertEqual(rules.quiet_hours, "wait")
                self.assertTrue(rules.needs_consent)
                for trigger in Message.Trigger.values:
                    self.assertTrue(rules.waits(trigger))

    def test_the_confirmation_texts_go_at_once_only_when_the_customer_caused_them(self):
        for key in ("confirmation_request", "booking_confirmation"):
            with self.subTest(key=key):
                rules = templates.rules_for(key)
                self.assertEqual(rules.quiet_hours, "customer")
                self.assertTrue(rules.needs_consent)
                self.assertFalse(rules.waits(Message.Trigger.CUSTOMER))
                self.assertTrue(rules.waits(Message.Trigger.STAFF))
                self.assertTrue(rules.waits(Message.Trigger.SCHEDULER))
                self.assertTrue(rules.waits(""))

    def test_the_replies_to_keywords_need_no_consent_and_go_at_once(self):
        for key in KEYWORD_REPLIES:
            with self.subTest(key=key):
                rules = templates.rules_for(key)
                self.assertFalse(rules.needs_consent)
                self.assertFalse(rules.waits(Message.Trigger.CUSTOMER))

    def test_texts_someone_triggers_go_at_once(self):
        for key in ("on_my_way", "on_my_way_no_name", "payment_link", "receipt"):
            self.assertEqual(templates.rules_for(key).quiet_hours, "send")
            self.assertFalse(templates.rules_for(key).waits(Message.Trigger.STAFF))

    def test_an_unknown_quiet_hours_rule_is_refused(self):
        with self.assertRaisesMessage(templates.TemplateError, "quiet_hours is wait, send or customer"):
            templates.quiet_rule({"key": "made_up", "quiet_hours": "sometimes"})

    def test_a_missing_detail_is_an_error_not_a_gap(self):
        with self.assertRaisesMessage(templates.TemplateError, "booking_confirmation needs"):
            templates.get("booking_confirmation").render(service="Full Detail")

    def test_an_unwritten_template_cant_be_sent(self):
        with self.assertRaises(templates.TemplateError):
            templates.get("updated_estimate")

    def test_saved_wording_wins_and_the_file_is_the_fallback(self):
        MessageTemplate.objects.filter(key="change_notice").update(text="Dixie Detail: New time {time} on {date}.")
        self.assertEqual(templates.get("change_notice").text, "Dixie Detail: New time {time} on {date}.")
        MessageTemplate.objects.filter(key="change_notice").delete()
        self.assertEqual(templates.get("change_notice").text, templates.rules_for("change_notice").default_text)

    def test_the_carriers_keywords(self):
        """As Quo support gave them on 2026-12-08 (decision 0162)."""
        self.assertEqual(templates.carrier_keywords(), {
            "HELP": "help",
            "STOP": "opt_out", "STOPALL": "opt_out", "UNSUBSCRIBE": "opt_out", "CANCEL": "opt_out", "END": "opt_out", "QUIT": "opt_out",
            "START": "opt_in", "UNSTOP": "opt_in",
        })


class CheckWordingTests(TestCase):
    def check(self, text, key="booking_confirmation"):
        return templates.check_wording(key, text)

    def test_good_wording(self):
        self.assertEqual(self.check("Dixie Detail: See you {date} at {time}. Reply STOP to stop texts."), [])

    def test_it_must_start_with_the_business_name(self):
        self.assertIn('Start with "Dixie Detail:", then a space.', self.check("Hi! See you {date}. Reply STOP to stop texts."))

    def test_the_stop_line_stays_where_it_must(self):
        self.assertIn('This text must end with "Reply STOP to stop texts."', self.check("Dixie Detail: See you {date}."))
        self.assertEqual(self.check("Dixie Detail: See you {date}.", key="change_notice"), [])

    def test_only_its_own_placeholders(self):
        problems = self.check("Dixie Detail: {staff_name}, see you {arival}. Reply STOP to stop texts.")
        self.assertEqual(len(problems), 1)
        self.assertIn("{arival}, {staff_name} can't be used here", problems[0])
        self.assertIn("{time}", problems[0])

    def test_the_receipt_keeps_its_link(self):
        self.assertEqual(self.check("Dixie Detail: Thanks! We received {price}.", key="receipt"), ["This text must keep {receipt}."])
        self.assertEqual(self.check("Dixie Detail: Thanks! {receipt}", key="receipt"), [])
        long = "Dixie Detail: Thanks! {price} by {method}, {tip}. " + "See you again soon. " * 12 + "{receipt}"
        self.assertIn("keep it to 2 parts", self.check(long, key="receipt")[0])

    def test_a_stray_brace(self):
        self.assertIn("A brace is unmatched", self.check("Dixie Detail: See you {day_and_date. Reply STOP to stop texts.")[0])

    def test_a_placeholder_with_formatting_inside(self):
        self.assertTrue(self.check("Dixie Detail: Total {total!r}. Reply STOP to stop texts."))
        self.assertTrue(self.check("Dixie Detail: Total {total.real}. Reply STOP to stop texts."))

    def test_too_long(self):
        problems = self.check("Dixie Detail: " + "Thank you so much for booking. " * 12 + "Reply STOP to stop texts.")
        self.assertIn("3 parts, GSM-7", problems[0])
        self.assertIn("keep it to 2 parts", problems[0])

    def test_parts_are_counted_for_the_encoding_the_text_uses(self):
        """Under 320 characters, but an emoji makes it UCS-2: 67 a part, so
        three parts or more, and refused. Without the emoji it fits in two."""
        text = "Dixie Detail: Your {service} is booked for {date} at {time}, {street}. Estimate {price}. Reply here with questions. Reply STOP to stop texts."
        self.assertEqual(self.check(text), [])
        problems = self.check(text.replace("booked", "booked \U0001F697"))
        self.assertEqual(len(problems), 1)
        self.assertIn("UCS-2", problems[0])

    def test_curly_quotes_are_made_plain_before_counting(self):
        text = "Dixie Detail: We\u2019re set for {date} \u2013 {time}. Questions? Call or text {phone}."
        checked = templates.review("change_notice", text)
        self.assertEqual(checked.problems, [])
        self.assertEqual(checked.text, "Dixie Detail: We're set for {date} - {time}. Questions? Call or text {phone}.")
        self.assertEqual(checked.parts.encoding, "GSM-7")
        self.assertEqual(checked.warnings, [])
        self.assertEqual([name for _, name, _, _ in checked.changes], ["curly apostrophe", "en dash"])

    def test_an_emoji_that_still_fits_is_a_warning(self):
        checked = templates.review("on_my_way", "Dixie Detail: {staff_name} is on the way \U0001F697 around {eta}.")
        self.assertEqual(checked.problems, [])
        self.assertEqual(checked.parts.encoding, "UCS-2")
        self.assertIn("outside the standard text alphabet", checked.warnings[0])
        self.assertIn("\U0001F697", checked.text)

    def test_a_template_no_one_knows(self):
        with self.assertRaises(templates.TemplateError):
            templates.check_wording("promotion", "Dixie Detail: Sale!")


class EditScreenTests(JobsTestCase):
    def url(self, key="booking_confirmation"):
        return reverse("text-template", args=[key])

    def test_the_list_shows_every_text(self):
        page = self.client.get(reverse("texts-settings"))
        for label in ("Confirmation request", "Booking confirmation", "Change notice", "Cancellation notice", "Reply to HELP", "Receipt"):
            self.assertContains(page, label)
        self.assertContains(page, "Not sent yet")
        self.assertContains(page, "carrier registration")

    def test_a_manager_saves_new_wording_with_its_history(self):
        text = "Dixie Detail: You're booked: {service}, {date} at {time}, {street}. About {price}. Reply STOP to stop texts."
        response = self.client.post(self.url(), {"text": text, "action": "save"})
        self.assertRedirects(response, self.url())
        saved = MessageTemplate.objects.get(key="booking_confirmation")
        self.assertEqual(saved.text, text)
        record = saved.history.first()
        self.assertEqual((record.history_user, record.history_change_reason), (self.owner_user, "Wording changed in the control app"))
        page = self.client.get(self.url())
        self.assertContains(page, "Changes")
        self.assertContains(page, "10450 Old Long Example Mountain Road NE")  # the preview

    def test_wording_that_breaks_a_rule_is_refused(self):
        before = MessageTemplate.objects.get(key="booking_confirmation").text
        page = self.client.post(self.url(), {"text": "Your {service} is booked for {when}.", "action": "save"})
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Start with")
        self.assertContains(page, "{when} can&#x27;t be used here")
        self.assertContains(page, "must end with")
        self.assertEqual(MessageTemplate.objects.get(key="booking_confirmation").text, before)

    def test_preview_shows_without_saving(self):
        before = MessageTemplate.objects.get(key="change_notice").text
        page = self.client.post(self.url("change_notice"), {"text": "Dixie Detail: Moved to {date}, {time}.", "action": "preview"})
        self.assertContains(page, "Dixie Detail: Moved to Wednesday, Sep 30, 10:30 AM.")
        self.assertEqual(MessageTemplate.objects.get(key="change_notice").text, before)

    def test_only_a_manager_saves(self):
        self.client.force_login(self.helper_user)
        page = self.client.get(self.url())
        self.assertContains(page, "Managers only.")
        self.assertNotContains(page, 'value="save"')
        before = MessageTemplate.objects.get(key="booking_confirmation").text
        self.client.post(self.url(), {"text": "Dixie Detail: Booked. Reply STOP to stop texts.", "action": "save"})
        self.assertEqual(MessageTemplate.objects.get(key="booking_confirmation").text, before)

    def test_saving_makes_curly_quotes_plain_and_says_so(self):
        text = "Dixie Detail: Your {service} is booked \u2014 {date}, {time}, {street}. It\u2019s {price}. Reply STOP to stop texts."
        page = self.client.post(self.url(), {"text": text, "action": "preview"})
        self.assertContains(page, "Made plain when saved: 1 em dash (\u2014 to -), 1 curly apostrophe (\u2019 to &#x27;)")
        self.assertContains(page, "Dixie Detail: Your 1-Step Paint Correction is booked - Wednesday")
        self.assertContains(page, "GSM-7")
        response = self.client.post(self.url(), {"text": text, "action": "save"}, follow=True)
        self.assertContains(response, "1 em dash made plain; 1 curly apostrophe made plain.")
        self.assertEqual(MessageTemplate.objects.get(key="booking_confirmation").text,
                         "Dixie Detail: Your {service} is booked - {date}, {time}, {street}. It's {price}. Reply STOP to stop texts.")

    def test_saving_with_an_emoji_warns(self):
        response = self.client.post(self.url("on_my_way"), {"text": "Dixie Detail: {staff_name} is on the way \U0001F697", "action": "save"}, follow=True)
        self.assertContains(response, "outside the standard text alphabet")
        self.assertIn("\U0001F697", MessageTemplate.objects.get(key="on_my_way").text)

    def test_the_list_shows_each_texts_parts(self):
        self.assertContains(self.client.get(reverse("texts-settings")), "2 parts, GSM-7, ")

    def test_an_unknown_text_is_not_found(self):
        self.assertEqual(self.client.get(self.url("promotion")).status_code, 404)

    def test_a_template_not_written_yet_can_be_written(self):
        text = "Dixie Detail: Thanks! We received {price}. See {receipt} or call {phone}."
        self.client.post(self.url("receipt"), {"text": text, "action": "save"})
        self.assertEqual(templates.get("receipt").text, text)


@override_settings(TEXTS_MODE="live")
class EditedWordingIsSentTests(JobsTestCase):
    def setUp(self):
        super().setUp()
        self.fake = FakeQuo()
        patch = self.fake.patch()
        patch.start()
        self.addCleanup(patch.stop)
        from appointments import booking

        self.day = open_day(10)
        self.job = booking.book(self.customer, self.vehicle, local(self.day), booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1),
                                address=self.address)
        Consent.objects.create(customer=self.customer, kind=Consent.Kind.APPOINTMENT, granted=True, phone="4235550101", source=Consent.Source.PHONE)
        self.noon = local(self.day - datetime.timedelta(days=3), 12)

    def queue(self):
        with mock.patch("django.utils.timezone.now", return_value=self.noon):
            return outbox.queue(Message.Kind.CHANGE_NOTICE, customer=self.customer, appointment=self.job, trigger=Message.Trigger.STAFF)

    def test_new_texts_use_the_new_wording_and_queued_ones_keep_theirs(self):
        queued = self.queue()
        self.client.post(reverse("text-template", args=["change_notice"]),
                         {"text": "Dixie Detail: New time for your {service}: {date}, {time}.", "action": "save"})
        # A new time, so it isn't the same change twice (the duplicate check).
        self.job.scheduled_start = local(self.day, 9)
        self.job.save()
        after = self.queue()
        self.assertNotEqual(queued.body, after.body)
        self.assertTrue(after.body.startswith("Dixie Detail: New time for your Full Detail:"))
        with mock.patch("django.utils.timezone.now", return_value=self.noon):
            outbox.send_due(self.noon)
        self.assertEqual(sorted(call[3]["content"] for call in self.fake.sends), sorted([queued.body, after.body]))


class VehiclePlaceholderTests(JobsTestCase):
    """{make}, {model} and {vehicle}: the job's vehicle, with fallbacks so a
    text never shows a blank or "None". The fixture's vehicle is a made-up
    2019 Toyota RAV4."""

    def made_up(self, **fields):
        from vehicles.models import Vehicle

        return Vehicle(customer=self.customer, **fields)

    def test_every_text_tied_to_a_job_may_use_them_and_the_keyword_replies_may_not(self):
        for key, rules in templates.all_rules().items():
            with self.subTest(key=key):
                if key in KEYWORD_REPLIES:
                    self.assertFalse({"make", "model", "vehicle"} & rules.placeholders)
                else:
                    self.assertLessEqual({"make", "model", "vehicle"}, rules.placeholders)

    def test_a_known_vehicle(self):
        self.assertEqual(
            placeholders.vehicle_details([self.vehicle]),
            {"make": "Toyota", "model": "RAV4", "vehicle": "2019 Toyota RAV4"},
        )

    def test_what_is_missing_falls_back(self):
        cases = [
            (dict(make="Toyota", model="RAV4"), {"make": "Toyota", "model": "RAV4", "vehicle": "Toyota RAV4"}),
            (dict(year=2019, make="Toyota"), {"make": "Toyota", "model": "vehicle", "vehicle": "2019 Toyota"}),
            (dict(year=2019, model="RAV4"), {"make": "vehicle", "model": "RAV4", "vehicle": "2019 RAV4"}),
            (dict(year=2019), {"make": "vehicle", "model": "vehicle", "vehicle": "2019"}),
            (dict(make="  ", model=""), {"make": "vehicle", "model": "vehicle", "vehicle": "vehicle"}),
        ]
        for fields, expected in cases:
            with self.subTest(fields=fields):
                self.assertEqual(placeholders.vehicle_details([self.made_up(**fields)]), expected)

    def test_no_vehicle_reads_vehicle_and_several_read_vehicles(self):
        self.assertEqual(placeholders.vehicle_details([]), dict.fromkeys(("make", "model", "vehicle"), "vehicle"))
        self.assertEqual(placeholders.vehicle_details([None]), dict.fromkeys(("make", "model", "vehicle"), "vehicle"))
        two = [self.vehicle, self.made_up(year=2021, make="Honda", model="Civic")]
        self.assertEqual(placeholders.vehicle_details(two), dict.fromkeys(("make", "model", "vehicle"), "vehicles"))

    def test_a_queued_text_fills_them_in(self):
        from appointments import booking

        job = booking.book(self.customer, self.vehicle, local(open_day(10)),
                           booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1), address=self.address)
        MessageTemplate.objects.update_or_create(key="booking_confirmation", defaults={
            "text": "Dixie Detail: Your {make} {model} ({vehicle}) is booked for {date}. Reply STOP to stop texts.",
        })
        message = outbox.queue(Message.Kind.BOOKING_CONFIRMATION, customer=self.customer, appointment=job, trigger=Message.Trigger.STAFF)
        self.assertIn("Your Toyota RAV4 (2019 Toyota RAV4) is booked", message.body)
        job.vehicle = None
        message = outbox.queue(Message.Kind.BOOKING_CONFIRMATION, customer=self.customer, appointment=job, trigger=Message.Trigger.STAFF)
        self.assertIn("Your vehicle vehicle (vehicle) is booked", message.body)
        self.assertNotIn("None", message.body)

    def test_the_two_part_check_counts_the_long_sample_vehicle(self):
        wording = "Dixie Detail: Your {service} is booked for {date}, arriving at {time}, at {street}. Reply STOP to stop texts."
        with_vehicle = wording.replace("Your {service}", "Your {vehicle} {service}")
        plain_parts = templates.review("booking_confirmation", wording)
        vehicle_parts = templates.review("booking_confirmation", with_vehicle)
        self.assertIn("2024 Mercedes-Benz Sprinter 2500 High Roof", vehicle_parts.preview)
        self.assertEqual(vehicle_parts.parts.length - plain_parts.parts.length, len(templates.sample()["vehicle"]) + 1)
        too_long = with_vehicle.replace("Reply STOP", "{make} {model} {vehicle} {vehicle} {vehicle} Reply STOP")
        self.assertTrue(templates.check_wording("booking_confirmation", too_long))

    def test_make_next_to_model_warns_and_suggests_vehicle(self):
        for wording in ("Dixie Detail: Your {make} {model} is booked for {date}. Reply STOP to stop texts.",
                        "Dixie Detail: Your {model}{make} is booked for {date}. Reply STOP to stop texts."):
            with self.subTest(wording=wording):
                checked = templates.review("booking_confirmation", wording)
                self.assertTrue(checked.ok)
                self.assertTrue(any("use {vehicle} instead" in warning for warning in checked.warnings))
        apart = templates.review("booking_confirmation", "Dixie Detail: Your {make} is booked for {date}, the {model}. Reply STOP to stop texts.")
        self.assertFalse(any("{vehicle}" in warning for warning in apart.warnings))

    def test_the_warning_shows_on_the_edit_screen(self):
        response = self.client.post(reverse("text-template", args=["booking_confirmation"]), {
            "text": "Dixie Detail: Your {make} {model} is booked for {date}. Reply STOP to stop texts.", "action": "save",
        }, follow=True)
        self.assertContains(response, "use {vehicle} instead")


class RenamedPlaceholderTests(JobsTestCase):
    """The owner's names for the placeholders (decision 0138)."""

    def test_the_old_names_are_refused_naming_the_new_one(self):
        for old, new in templates.RENAMED.items():
            with self.subTest(old=old):
                problems = templates.check_wording("reminder", f"Dixie Detail: {{{old}}}. Reply STOP to stop texts.")
                self.assertIn(f"{{{old}}} is now {{{new}}}.", problems)
                self.assertFalse(any("can't be used here" in problem for problem in problems))

    def test_the_edit_screen_names_the_new_one(self):
        response = self.client.post(reverse("text-template", args=["booking_confirmation"]), {
            "text": "Dixie Detail: See you at {arrival}. Reply STOP to stop texts.", "action": "save",
        })
        self.assertContains(response, "{arrival} is now {time}.")

    def test_no_template_in_the_data_file_uses_an_old_name(self):
        for key, rules in templates.all_rules().items():
            with self.subTest(key=key):
                self.assertFalse(rules.placeholders & templates.RENAMED.keys())
                self.assertFalse(templates.placeholders_in(rules.default_text) & templates.RENAMED.keys())

    def test_the_date_is_the_weekday_and_the_short_month(self):
        months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        for number, month in enumerate(months, start=1):
            with self.subTest(month=month):
                moment = local(datetime.date(2026, number, 3), 8)
                self.assertEqual(placeholders.date(moment), f"{moment:%A}, {month} 3")
        self.assertEqual(placeholders.date(local(datetime.date(2026, 12, 3), 8)), "Thursday, Dec 3")
        self.assertEqual(templates.sample()["date"], "Wednesday, Sep 30")

    def test_customer_name_is_for_every_text_tied_to_a_job(self):
        for key, rules in templates.all_rules().items():
            with self.subTest(key=key):
                self.assertEqual("customer_name" in rules.placeholders, key not in KEYWORD_REPLIES)
        self.assertEqual(placeholders.customer_name(self.customer.first_name), "Pat")
        self.customer.first_name = "  "
        self.assertEqual(placeholders.customer_name(self.customer.first_name), "")

    def test_with_no_first_name_the_placeholder_is_left_out(self):
        cases = {
            "Dixie Detail: Hi {customer_name}, your {service} is set. Reply STOP to stop texts.": "Dixie Detail: Hi, your Full Detail is set. Reply STOP to stop texts.",
            "Dixie Detail: Hi {customer_name}. Your {service} is set. Reply STOP to stop texts.": "Dixie Detail: Hi. Your Full Detail is set. Reply STOP to stop texts.",
            "Dixie Detail: Thanks, {customer_name}! Reply STOP to stop texts.": "Dixie Detail: Thanks! Reply STOP to stop texts.",
            "Dixie Detail: Hi {customer_name} - see you soon. Reply STOP to stop texts.": "Dixie Detail: Hi - see you soon. Reply STOP to stop texts.",
            "Dixie Detail: Thanks, {customer_name}": "Dixie Detail: Thanks",
        }
        template = templates.get("booking_confirmation")
        for wording, expected in cases.items():
            with self.subTest(wording=wording):
                shown = templates.Template(template.rules, wording).render(**{**templates.sample(), "service": "Full Detail", "customer_name": ""})
                self.assertEqual(shown, expected)
                self.assertNotIn("\x00", shown)
        named = templates.Template(template.rules, "Dixie Detail: Hi {customer_name}, thanks.").render(**{**templates.sample(), "customer_name": "Pat"})
        self.assertEqual(named, "Dixie Detail: Hi Pat, thanks.")

    def test_the_migration_renames_saved_wording_with_history_and_back(self):
        import importlib

        from django.apps import apps

        migration = importlib.import_module("messaging.migrations.0010_rename_placeholders")
        MessageTemplate.objects.update_or_create(key="change_notice", defaults={
            "text": "Dixie Detail: {first_name}, your {service} moved to {day_and_date} at {arrival}. {total}. Call {business_phone}.",
        })
        MessageTemplate.objects.update_or_create(key="on_my_way", defaults={"text": "Dixie Detail: {staff_first_name} is on the way."})
        queued = Message.objects.create(direction=Message.Direction.OUTBOUND, kind=Message.Kind.CHANGE_NOTICE, customer=self.customer,
                                        phone=self.customer.mobile, body="Dixie Detail: words already queued.", status=Message.Status.QUEUED)
        migration.forwards(apps, None)
        saved = MessageTemplate.objects.get(key="change_notice")
        self.assertEqual(saved.text, "Dixie Detail: {customer_name}, your {service} moved to {date} at {time}. {price}. Call {phone}.")
        self.assertEqual(saved.history.order_by("-history_id").first().history_change_reason, "Placeholders renamed")
        self.assertEqual(MessageTemplate.objects.get(key="on_my_way").text, "Dixie Detail: {staff_name} is on the way.")
        queued.refresh_from_db()
        self.assertEqual(queued.body, "Dixie Detail: words already queued.")
        migration.backwards(apps, None)
        self.assertIn("{day_and_date} at {arrival}", MessageTemplate.objects.get(key="change_notice").text)



class StopLineTests(JobsTestCase):
    """The opt-out line is "Reply STOP to stop texts." (decision 0139)."""

    def test_the_old_line_is_refused_naming_both(self):
        problems = templates.check_wording("booking_confirmation", "Dixie Detail: Booked. Reply STOP to opt out.")
        self.assertEqual(problems, ['This text must end with "Reply STOP to stop texts." "Reply STOP to opt out." is the old line.'])
        self.assertEqual(templates.check_wording("booking_confirmation", "Dixie Detail: Booked. Reply STOP to stop texts."), [])

    def test_the_starting_wording_ends_with_it(self):
        for key, rules in templates.all_rules().items():
            if rules.stop_line:
                with self.subTest(key=key):
                    self.assertTrue(rules.default_text.endswith("Reply STOP to stop texts."))
                    self.assertNotIn("Reply STOP to opt out.", rules.default_text)

    def test_the_edit_screen_says_it(self):
        self.assertContains(self.client.get(reverse("text-template", args=["reminder"])), 'ends with "Reply STOP to stop texts."')

    def test_the_migration_rewrites_saved_wording_with_history_and_back(self):
        import importlib

        from django.apps import apps

        migration = importlib.import_module("messaging.migrations.0011_stop_texts_line")
        MessageTemplate.objects.update_or_create(key="booking_confirmation", defaults={"text": "Dixie Detail: Booked. Reply STOP to opt out."})
        help_text = MessageTemplate.objects.get(key="help_reply").text
        queued = Message.objects.create(direction=Message.Direction.OUTBOUND, kind=Message.Kind.BOOKING_CONFIRMATION, customer=self.customer,
                                        phone=self.customer.mobile, body="Dixie Detail: Booked. Reply STOP to opt out.", status=Message.Status.QUEUED)
        migration.forwards(apps, None)
        saved = MessageTemplate.objects.get(key="booking_confirmation")
        self.assertEqual(saved.text, "Dixie Detail: Booked. Reply STOP to stop texts.")
        self.assertEqual(saved.history.order_by("-history_id").first().history_change_reason, 'Opt-out line changed to "Reply STOP to stop texts."')
        # The HELP reply quotes the Text Message Terms and has no STOP-line rule.
        self.assertEqual(MessageTemplate.objects.get(key="help_reply").text, help_text)
        queued.refresh_from_db()
        self.assertEqual(queued.body, "Dixie Detail: Booked. Reply STOP to opt out.")
        migration.backwards(apps, None)
        self.assertEqual(MessageTemplate.objects.get(key="booking_confirmation").text, "Dixie Detail: Booked. Reply STOP to opt out.")
