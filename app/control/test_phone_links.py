"""Call and text links (decision 0149): Android intent URLs that open Quo,
with the /phone/ page as the https fallback Chrome accepts, and plain tel:
and sms: links everywhere else. Every number is made up."""

import pathlib
import re
from urllib.parse import unquote

from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import reverse

from appointments import booking
from appointments.models import Appointment
from customers.models import Consent

from . import phone_links
from .fixtures import JobsTestCase, local, open_day

ANDROID = "Mozilla/5.0 (Linux; Android 16; Pixel 9a) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0 Mobile Safari/537.36"
FEDORA = "Mozilla/5.0 (X11; Fedora; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0 Safari/537.36"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/19.0 Mobile/15E148 Safari/604.1"
HOST = "control.example.ts.net"
FALLBACK = f"https://{HOST}/phone/"


def browser(user_agent):
    return RequestFactory().get("/", HTTP_USER_AGENT=user_agent, HTTP_HOST=HOST, secure=True)


def fragments(url):
    """An intent URL's data and its {key: value} parts after #Intent;."""
    data, _, rest = url.removeprefix("intent:").partition("#Intent;")
    assert rest.endswith(";end"), url
    return data, dict(part.split("=", 1) for part in rest.removesuffix(";end").split(";"))


@override_settings(ALLOWED_HOSTS=[HOST], QUO_ANDROID_PACKAGE="com.openphone", QUO_FROM_NUMBER="4235550100")
class UrlTests(SimpleTestCase):
    def test_a_call_on_android_is_a_dial_intent_for_quo(self):
        self.assertEqual(
            phone_links.call_url("4235550142", browser(ANDROID)),
            "intent:+14235550142#Intent;scheme=tel;action=android.intent.action.DIAL;package=com.openphone;"
            "S.browser_fallback_url=https%3A%2F%2Fcontrol.example.ts.net%2Fphone%2F%23tel%253A%252B14235550142;end",
        )

    def test_a_text_on_android_opens_quos_conversation_with_the_business_number(self):
        self.assertEqual(
            phone_links.text_url("4235550142", "Your price: $120 & tax; ok? #1", browser(ANDROID)),
            "intent://message?number=%2B14235550142&from=4235550100&text=Your%20price%3A%20%24120%20%26%20tax%3B%20ok%3F%20%231"
            "#Intent;scheme=openphone;package=com.openphone;"
            "S.browser_fallback_url=https%3A%2F%2Fcontrol.example.ts.net%2Fphone%2F%23sms%253A%252B14235550142"
            "%253F%2526body%253DYour%252520price%25253A%252520%252524120%252520%252526%252520tax%25253B%252520ok%25253F%252520%2525231;end",
        )

    def test_the_message_cannot_break_out_of_the_intent(self):
        data, parts = fragments(phone_links.text_url("4235550142", "a;package=evil.app;end#Intent;b", browser(ANDROID)))
        self.assertEqual(parts["package"], "com.openphone")
        self.assertNotIn(";", data)
        self.assertNotIn("#", data)
        self.assertEqual(set(parts), {"scheme", "package", "S.browser_fallback_url"})

    def test_without_a_business_number_quo_uses_its_selected_one(self):
        with self.settings(QUO_FROM_NUMBER=""):
            data, _ = fragments(phone_links.text_url("4235550142", request=browser(ANDROID)))
        self.assertEqual(data, "//message?number=%2B14235550142")

    def test_the_fallback_is_https_and_carries_the_plain_link_after_the_hash(self):
        """Chrome drops a fallback that isn't http or https, so tel: and sms:
        go after the "#" of the /phone/ page, which the server never sees."""
        for url, plain in (
            (phone_links.call_url("4235550142", browser(ANDROID)), "tel:+14235550142"),
            (phone_links.text_url("4235550142", "Hi there", browser(ANDROID)), "sms:+14235550142?&body=Hi%20there"),
        ):
            with self.subTest(plain=plain):
                _, parts = fragments(url)
                # Chrome decodes the extra once; the page decodes the fragment once more.
                fallback = unquote(parts["S.browser_fallback_url"])
                page, _, fragment = fallback.partition("#")
                self.assertEqual(page, FALLBACK)
                self.assertNotIn("4235550142", page)
                self.assertEqual(unquote(fragment), plain)
                self.assertRegex(unquote(fragment), f"^{phone_links.PLAIN.pattern}$")

    def test_off_android_the_links_are_plain(self):
        for agent in (FEDORA, IPHONE, ""):
            with self.subTest(agent=agent):
                self.assertEqual(phone_links.call_url("4235550142", browser(agent)), "tel:+14235550142")
                self.assertEqual(phone_links.text_url("4235550142", "Hi & bye", browser(agent)), "sms:+14235550142?&body=Hi%20%26%20bye")
        self.assertEqual(phone_links.call_url("4235550142"), "tel:+14235550142")
        self.assertEqual(phone_links.text_url("4235550142"), "sms:+14235550142")

    def test_another_package_is_named_as_set(self):
        with self.settings(QUO_ANDROID_PACKAGE="com.example.dialer"):
            _, parts = fragments(phone_links.call_url("4235550142", browser(ANDROID)))
        self.assertEqual(parts["package"], "com.example.dialer")

    def test_the_fallback_page_opens_only_a_plain_link(self):
        script = pathlib.Path(phone_links.__file__).parent / "static" / "control" / "app.js"
        self.assertIn(f"/^{phone_links.PLAIN.pattern}$/", script.read_text(), "app.js checks the same pattern")
        for bad in ("javascript:alert(1)", "tel:+1423555014", "https://example.com", "sms:+14235550142#x", "tel:+14235550142;x"):
            self.assertIsNone(re.fullmatch(phone_links.PLAIN, bad), bad)


class PageTests(JobsTestCase):
    """The buttons on the screens, as Android and a computer get them."""

    def setUp(self):
        super().setUp()
        Consent.objects.create(customer=self.customer, kind=Consent.Kind.APPOINTMENT, granted=True, phone=self.customer.mobile,
                               source=Consent.Source.PHONE)
        self.job = booking.book(self.customer, self.vehicle, local(open_day(5)), booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1))
        Appointment.objects.filter(pk=self.job.pk).update(confirmation=Appointment.Confirmation.UNCONFIRMED,
                                                          unconfirmed_reason=Appointment.UnconfirmedReason.CALL)

    def test_on_android_every_call_and_text_button_opens_quo(self):
        for name, args in (("customer", [self.customer.pk]), ("appointment", [self.job.pk]), ("schedule", [])):
            with self.subTest(screen=name):
                page = self.client.get(reverse(name, args=args), HTTP_USER_AGENT=ANDROID).content.decode()
                self.assertIn('href="intent:+14235550101#Intent;scheme=tel;action=android.intent.action.DIAL;package=com.openphone;', page)
                self.assertNotIn('href="tel:', page)
                self.assertNotIn('href="sms:', page)
        page = self.client.get(reverse("customer", args=[self.customer.pk]), HTTP_USER_AGENT=ANDROID).content.decode()
        self.assertIn('href="intent://message?number=%2B14235550101', page)
        self.assertIn(";scheme=openphone;package=com.openphone;", page)

    def test_on_a_computer_they_are_plain(self):
        for name, args in (("customer", [self.customer.pk]), ("appointment", [self.job.pk]), ("schedule", [])):
            with self.subTest(screen=name):
                page = self.client.get(reverse(name, args=args), HTTP_USER_AGENT=FEDORA).content.decode()
                self.assertIn('href="tel:+14235550101"', page)
                self.assertNotIn("intent:", page)

    def test_the_fallback_page_holds_no_number(self):
        page = self.client.get(reverse("phone-fallback"), HTTP_USER_AGENT=ANDROID)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "data-phone-fallback")
        self.assertNotContains(page, "4235550101")
