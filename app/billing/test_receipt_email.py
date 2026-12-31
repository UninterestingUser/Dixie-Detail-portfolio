"""The receipt email (decision 0203): both versions against the receipt
page, to the cent, for each kind of job; the screen that shows and sends
it; the job's log; what is said when Gmail refuses, doesn't answer or has
signed out; and which service holds the secrets. A pretend Gmail answers:
nothing is ever sent. Every name, number and amount is made up."""

import base64
import json
import re
from decimal import Decimal
from email import message_from_bytes, policy
from html import unescape
from unittest import mock
from urllib.parse import parse_qs

from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from appointments import booking
from appointments.models import AppointmentLine
from customers.models import Customer
from messaging.test_status import secrets_in

from . import gift_cards, gmail, payments, receipts
from .methods import PaymentMethod
from .models import ReceiptEmail
from .test_receipts import ReceiptTestCase

D = Decimal
CONNECTED = {"GOOGLE_OAUTH_CLIENT_ID": "made-up.apps.googleusercontent.com", "GOOGLE_OAUTH_CLIENT_SECRET": "made-up-client-secret",
             "GMAIL_SEND_REFRESH_TOKEN": "made-up-refresh-token"}


class FakeGmail:
    """Google's two addresses. token and sent are the next answers, a
    (status, JSON) or an error to raise."""

    def __init__(self):
        self.token, self.sent = (200, {"access_token": "made-up-access-token"}), (200, {"id": "made-up-id"})
        self.asked, self.messages = [], []

    def transport(self, url, data, headers):
        self.asked.append(url)
        if url == gmail.TOKEN_URL:
            self.form, answer = parse_qs(data.decode()), self.token
        else:
            assert url == gmail.SEND_URL and headers["Authorization"] == "Bearer made-up-access-token"
            raw = json.loads(data)["raw"]
            self.messages.append(message_from_bytes(base64.urlsafe_b64decode(raw), policy=policy.default))
            answer = self.sent
        if isinstance(answer, Exception):
            raise answer
        return answer


def said(html):
    """A page's words, tags off."""
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|title)>.*?</\1>", " ", html))).split())


def rows(html):
    """[(label and note, amount)] of a page's table rows."""
    found = [[said(cell) for cell in re.findall(r"(?s)<td[^>]*>(.*?)</td>", row)] for row in re.findall(r"(?s)<tr[^>]*>(?:(?!<table).)*?</tr>", html)]
    return [tuple(row) for row in found if len(row) == 2]


@override_settings(**CONNECTED)
class EmailTestCase(ReceiptTestCase):
    def setUp(self):
        super().setUp()
        self.gmail = FakeGmail()
        patch = mock.patch.object(gmail, "transport", self.gmail.transport)
        patch.start()
        self.addCleanup(patch.stop)
        Customer.objects.filter(pk=self.customer.pk).update(email="pat@example.com")
        self.url = reverse("receipt-email", args=[self.job.pk])

    def screen(self):
        return self.client.get(self.url)

    def send(self, to="pat@example.com", key=None, **options):
        return self.client.post(self.url, {"to": to, "key": key or self.screen().context["form"]["key"].value()}, **options)

    def versions(self):
        """(plain, HTML) of the last message."""
        message = self.gmail.messages[-1]
        self.assertEqual(message.get_content_type(), "multipart/alternative")
        plain, html = message.iter_parts()
        self.assertEqual((plain.get_content_type(), html.get_content_type()), ("text/plain", "text/html"))
        return plain.get_content().replace("\r\n", "\n"), html.get_content()


class MatchTests(EmailTestCase):
    def check(self):
        """Sent, both versions have the page's rows, in its order, and its
        last line, and nothing the page leaves out."""
        self.assertEqual(self.send().status_code, 302)
        page, (plain, html) = self.page().content.decode(), self.versions()
        self.assertEqual(rows(html), rows(page))
        self.assertGreater(len(rows(page)), 3)
        closing = said(re.search(r'<p class="closing">(.*?)</p>', page)[1])
        self.assertIn(f"{closing} View receipt", said(html))
        receipt = receipts.build(self.fresh())
        lines = plain.split("\n")
        amounts = [row.rsplit(": ", 1)[1] for row in lines if re.search(r": -?\$[\d,.]+$", row)]
        self.assertEqual(amounts, [amount for _, amount in rows(page)] + [receipt.balance.words])
        link = receipts.receipt_url(self.link)
        for words in (receipt.number, receipt.date, receipt.customer, receipt.place, receipt.vehicle):
            for version in (plain, said(html), said(page)):
                self.assertIn(words, version)
        self.assertIn(f"Receipt: {link}", lines)
        self.assertEqual(set(re.findall(r'href="([^"]+)"', html)), {link})
        for private in ("Sample Rd", "pat@example.com", "555-0101", "made-up reason", "Check 5512", "Grumpy"):
            self.assertNotIn(private, plain + html)
        self.assertLess(len(html.encode()), 20_000)
        return plain, html

    def test_paid_in_full(self):
        self.pay(method=PaymentMethod.CHECK, reference="Check 5512")
        self.assertIn("Paid in full", self.check()[1])

    def test_part_paid(self):
        self.receive("50.00")
        self.assertIn(f"Balance due: {payments.dollars(self.owed())}", self.check()[1])

    def test_split_with_a_card_and_a_tip(self):
        self.receive("100.00")
        payments.record_charge_on(self.job, self.tap_to_pay(self.owed() + D("20.00")), user=self.owner_user)
        plain, html = self.check()
        self.assertIn("Tip: $20.00", plain)
        self.assertIn("with the tip", html)

    def test_a_gift_card(self):
        card = gift_cards.sell(amount=D("60.00"), method=PaymentMethod.CASH, buyer=self.customer, user=self.owner_user)
        gift_cards.redeem(self.job, card, user=self.owner_user)
        for version in self.check():
            self.assertIn("Gift card", version)
            self.assertNotIn(card.code, version)

    def test_a_refund(self):
        payments.refund_by_hand(self.pay(), D("20.00"), "A made-up reason", self.owner_user)
        self.assertIn("-$20.00", self.check()[1])

    def test_a_discount_and_an_adjustment(self):
        AppointmentLine.objects.create(appointment=self.job, position=8, kind="promotion", description="A sale", amount=D("-10.00"))
        booking.set_final_price(self.job, D("187.35"), "Grumpy about the seats")
        self.pay()
        plain, _ = self.check()
        self.assertIn("A sale: -$10.00", plain)
        self.assertIn("Adjustment: -$", plain)

    def test_a_canceled_job(self):
        self.receive("50.00")
        booking.cancel(self.job, "customer", self.owner_user)
        self.assertIn("Canceled. Nothing is owed.", self.check()[1])

    def test_a_name_with_marks_html_uses(self):
        Customer.objects.filter(pk=self.customer.pk).update(first_name="Pat <b>&", last_name='O"Neil & Sons')
        self.pay()
        plain, html = self.check()
        self.assertIn('Customer: Pat <b>& O"Neil & Sons', plain)
        self.assertIn("Pat &lt;b&gt;&amp; O&quot;Neil &amp; Sons", html)
        # In the frame, the email's own marks are escaped once more.
        self.assertContains(self.screen(), "Pat &amp;lt;b&amp;gt;&amp;amp; O&amp;quot;Neil")

    def test_a_long_job_stays_under_20_kb(self):
        for position in range(30):
            AppointmentLine.objects.create(appointment=self.job, position=position + 5, kind="add_on",
                                           description=f"A made-up & rather long add-on, number {position}", amount=D("1.00"))
        self.pay()
        self.check()

    def test_the_html_fetches_nothing_and_reads_in_dark_mode(self):
        self.pay()
        html = self.check()[1]
        for fetched in ("<img", "<link", "<script", "src=", "url(", "@import", "@font-face", "background="):
            self.assertNotIn(fetched, html)
        self.assertIn("max-width:600px", html)
        self.assertIn('name="color-scheme" content="light dark"', html)
        self.assertIn("prefers-color-scheme: dark", html)


class ScreenTests(EmailTestCase):
    def setUp(self):
        super().setUp()
        self.pay()

    def log(self):
        return self.client.get(reverse("appointment", args=[self.job.pk]))

    def test_it_shows_the_email_and_sends_it_from_the_business_and_the_log_says_so(self):
        price = self.log()
        self.assertContains(price, f'href="{self.url}"')
        self.assertNotContains(price, "mail.google.com")
        page = self.screen()
        self.assertContains(page, 'value="pat@example.com"')
        self.assertContains(page, f"Receipt from Dixie Detail, invoice J-{self.job.pk}")
        self.assertContains(page, 'sandbox="allow-same-origin"')
        look = unescape(re.search(r'(?s)srcdoc="(.*?)"', page.content.decode())[1])
        self.assertEqual(self.gmail.asked, [])
        after = self.send("other@example.com", follow=True)
        self.assertRedirects(after, reverse("appointment", args=[self.job.pk]) + "#price")
        self.assertContains(after, "Sent to other@example.com.")
        self.assertEqual(self.versions()[1].split(), look.split())
        [message] = self.gmail.messages
        self.assertEqual((message["From"], message["To"], message["Subject"]),
                         ("Dixie Detail <support@dixiedetail.com>", "other@example.com", f"Receipt from Dixie Detail, invoice J-{self.job.pk}"))
        self.assertEqual(self.gmail.form, {"client_id": [CONNECTED["GOOGLE_OAUTH_CLIENT_ID"]], "client_secret": ["made-up-client-secret"],
                                           "refresh_token": ["made-up-refresh-token"], "grant_type": ["refresh_token"]})
        [entry] = [entry for entry in after.context["log"] if entry.kind == "email"]
        self.assertEqual((entry.title, entry.lines, entry.who), ("Receipt emailed", ["To other@example.com"], self.owner_user))
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.email, "pat@example.com")

    def test_two_taps_send_one_and_opening_it_again_sends_another(self):
        key = self.screen().context["form"]["key"].value()
        self.send(key=key), self.send(key=key)
        self.assertEqual((len(self.gmail.messages), ReceiptEmail.objects.count()), (1, 1))
        self.send()
        self.assertEqual((len(self.gmail.messages), ReceiptEmail.objects.count()), (2, 2))

    def test_no_address_and_a_mistyped_one(self):
        Customer.objects.filter(pk=self.customer.pk).update(email="")
        self.assertIsNone(re.search(r'name="to"[^>]*value=', self.screen().content.decode()))
        for typed, words in (("", "Enter an email address."), ("pat@example", "Enter a valid email address."), ("pat example.com", "Enter a valid"),
                             ("a@example.com, b@example.com", "Enter a valid"), ("a@example.com\nBcc: b@example.com", "Enter a valid")):
            with self.subTest(typed=typed):
                self.assertContains(self.send(typed), words, status_code=400)
        self.assertEqual((self.gmail.asked, ReceiptEmail.objects.count()), ([], 0))

    def test_an_address_in_other_letters(self):
        self.send("pat@bücher.example")
        self.assertEqual(self.gmail.messages[0]["To"], "pat@xn--bcher-kva.example")

    def fails(self, words):
        with self.assertLogs("billing.gmail", "WARNING") as logged:
            page = self.send()
        self.assertContains(page, words, status_code=502)
        self.assertContains(page, 'value="pat@example.com"', status_code=502)
        for private in ("made-up-client-secret", "made-up-refresh-token", "made-up-access-token", "pat@example.com"):
            self.assertNotIn(private, " ".join(logged.output))
        self.assertFalse(ReceiptEmail.objects.exists())
        self.assertNotContains(self.log(), "Receipt emailed")

    def test_the_token_has_expired(self):
        self.gmail.token = (400, {"error": "invalid_grant", "error_description": "Token has been expired or revoked."})
        self.fails("sign-in has ended")
        self.assertEqual(self.gmail.messages, [])
        self.gmail.token, self.gmail.sent = (200, {"access_token": "made-up-access-token"}), (401, {})
        self.fails("sign-in has ended")

    def test_gmail_refuses(self):
        self.gmail.token = (401, {"error": "invalid_client"})
        self.fails("refused the app&#x27;s sign-in (invalid_client)")
        self.gmail.token, self.gmail.sent = (200, {"access_token": "made-up-access-token"}), (403, {"error": {"message": "Mail service not enabled"}})
        self.fails("Gmail refused it. Mail service not enabled")
        self.gmail.sent = (429, {})
        self.fails("sending limit")

    def test_google_does_not_answer_before_it_is_sent(self):
        for answer in (TimeoutError(), (503, {})):
            self.gmail.token = answer
            if isinstance(answer, Exception):
                self.fails("Not sent: Google didn&#x27;t answer. Try again.")
            else:
                self.assertContains(self.send(), "Not sent: Google didn&#x27;t answer.", status_code=502)
        self.assertEqual(self.gmail.messages, [])

    def test_no_answer_once_it_is_handed_over_says_it_may_have_gone(self):
        """Then Send works again, with the same screen."""
        key = self.screen().context["form"]["key"].value()
        for answer in (TimeoutError(), (500, {}), (200, {})):
            self.gmail.sent = answer
            self.assertContains(self.send(key=key), "Check its Sent folder before sending again.", status_code=502)
        self.assertEqual(len(self.gmail.messages), 3)
        self.gmail.sent = (200, {"id": "made-up-id"})
        self.assertEqual(self.send(key=key).status_code, 302)
        self.assertEqual(ReceiptEmail.objects.count(), 1)

    def test_without_every_value_email_opens_gmail_as_before(self):
        for missing in CONNECTED:
            with self.subTest(missing=missing), self.settings(**{missing: ""}):
                self.assertContains(self.log(), "https://mail.google.com/mail/?view=cm")
                self.assertNotContains(self.log(), self.url)
                self.assertContains(self.client.get(self.url, follow=True), "Gmail isn&#x27;t connected.")
                self.client.post(self.url, {"to": "pat@example.com"})
        self.assertEqual(self.gmail.asked, [])

    def test_no_receipt_no_screen(self):
        payments.remove(self.job.payments.get(), self.owner_user)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.public.get(self.url).status_code, 404)


class SecretsTests(SimpleTestCase):
    NAMES = ["GOOGLE_OAUTH_CLIENT_SECRET", "GMAIL_SEND_REFRESH_TOKEN"]

    def test_only_the_control_app_service_holds_them(self):
        self.assertEqual(secrets_in("app", self.NAMES), [True, True])
        for service in ("public", "calendar-worker"):
            with self.subTest(service=service):
                self.assertEqual(secrets_in(service, self.NAMES), [False, False])
