"""The text templates in data/message-templates.yaml (decision 0133):
every one starts "Dixie Detail:", stays short, uses only the placeholders
it may, and the three that need it carry the STOP line."""

from django.test import SimpleTestCase

from . import templates

# The placeholders each template may use (text-messages.md).
ALLOWED = {
    "confirmation_request": {"service", "day_and_date", "arrival", "business_phone"},
    "booking_confirmation": {"service", "day_and_date", "arrival", "street", "total", "business_phone"},
    "change_notice": {"service", "day_and_date", "arrival", "street", "total", "business_phone"},
    "cancellation_notice": {"service", "day_and_date", "business_phone"},
    "cancellation_notice_series": {"service", "day_and_date", "business_phone"},
    "help_reply": {"business_phone"},
    "reminder": {"service", "arrival", "business_phone"},
    "on_my_way": {"staff_first_name", "eta"},
    "payment_link": {"total", "payment_link"},
    "review_request": {"first_name", "review_link"},
}
WITH_STOP_LINE = {"confirmation_request", "booking_confirmation", "reminder"}
SAMPLE = {
    "service": "Interior Only", "day_and_date": "Wednesday, December 30", "arrival": "8:30 AM",
    "street": "1234 Long Example Mountain Road", "total": "$1,234.56", "business_phone": "(423) 380-9120",
    "staff_first_name": "Pat", "eta": "8:25 AM", "payment_link": "https://pay.example/abcdefgh",
    "first_name": "Jordan", "review_link": "https://g.page/r/example/review",
}


class TemplateTests(SimpleTestCase):
    def test_every_template_starts_with_the_business_name_and_is_short(self):
        for key, template in templates.all_templates().items():
            with self.subTest(key=key):
                text = template.render(**SAMPLE)
                self.assertTrue(text.startswith("Dixie Detail: "), text)
                self.assertLessEqual(len(text), templates.LONGEST, text)

    def test_placeholders_are_only_the_allowed_ones(self):
        for key, template in templates.all_templates().items():
            with self.subTest(key=key):
                self.assertLessEqual(template.placeholders(), ALLOWED[key])

    def test_the_stop_line_where_it_belongs(self):
        for key in WITH_STOP_LINE:
            with self.subTest(key=key):
                self.assertTrue(templates.get(key).render(**SAMPLE).endswith(templates.STOP_LINE))

    def test_the_booking_texts_are_written_and_wait_out_quiet_hours(self):
        for key in ("confirmation_request", "booking_confirmation", "change_notice", "cancellation_notice", "cancellation_notice_series"):
            with self.subTest(key=key):
                template = templates.get(key)
                self.assertTrue(template.waits_for_quiet_hours)
                self.assertTrue(template.needs_consent)

    def test_the_help_reply_needs_no_consent_and_goes_at_once(self):
        template = templates.get("help_reply")
        self.assertFalse(template.needs_consent)
        self.assertFalse(template.waits_for_quiet_hours)

    def test_texts_someone_triggers_go_at_once(self):
        for key in ("on_my_way", "payment_link"):
            self.assertFalse(templates.get(key).waits_for_quiet_hours)

    def test_a_missing_detail_is_an_error_not_a_gap(self):
        with self.assertRaisesMessage(templates.TemplateError, "booking_confirmation needs"):
            templates.get("booking_confirmation").render(service="Full Detail")

    def test_an_unwritten_template_cant_be_sent(self):
        with self.assertRaises(templates.TemplateError):
            templates.get("receipt")

    def test_quo_handles_these_words(self):
        opt_out, opt_in = templates.quo_words()
        self.assertEqual(opt_out, {"STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT"})
        self.assertEqual(opt_in, {"START", "UNSTOP"})
