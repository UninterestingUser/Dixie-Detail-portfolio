"""Send receipt on the job's Price part, and the email links (decision
0190): when the button shows and for whom, Text and its reasons, the QR
code, and the link to a filled-in email on a phone and on a computer. Every
name, number and amount is made up."""

import re
from decimal import Decimal
from html import unescape
from urllib.parse import parse_qs, unquote, urlsplit

from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from appointments import booking
from appointments.models import AppointmentLine
from billing import payments, receipts
from billing.methods import PaymentMethod
from billing.models import Payment
from billing.test_payment_split import SplitTestCase
from customers.models import Consent, Customer
from messaging.models import Message

from . import email_links
from .test_phone_links import ANDROID, FEDORA, HOST, IPHONE, browser

D = Decimal


class SendReceiptTests(SplitTestCase):
    def price(self, agent=FEDORA):
        page = self.client.get(reverse("appointment", args=[self.job.pk]), headers={"User-Agent": agent}).content.decode()
        return page[page.index('<section id="price"'):page.index('<section id="texts"')]

    def buttons(self):
        row = self.price().split('<div class="actions price-actions">')[1].split("</div>")[0]
        return re.findall(r">([^<>\n]+)</a>", row)

    def text(self):
        return self.client.post(reverse("receipt-text", args=[self.job.pk]), follow=True)

    def agree(self):
        Consent.objects.create(customer=self.customer, kind=Consent.Kind.APPOINTMENT, granted=True, phone=self.customer.mobile,
                               source=Consent.Source.PHONE)

    def email(self, agent=FEDORA):
        links = re.findall(r'href="([^"]+)"', self.price(agent))
        [link] = [unescape(link) for link in links if link.startswith(("mailto:", email_links.GMAIL.split("?")[0]))]
        return link

    def test_it_shows_once_a_payment_is_recorded_last_in_the_row(self):
        self.assertEqual(self.buttons(), ["Reprice", "Take payment"])
        self.assertNotIn("Send receipt", self.price())
        self.receive("50.00")
        self.assertEqual(self.buttons(), ["Reprice", "Take payment", "Send receipt"])
        self.receive(self.owed())
        self.assertEqual(self.buttons(), ["Reprice", "Send receipt"])
        self.client.force_login(self.helper_user)
        self.assertEqual(self.buttons(), ["Reprice", "Send receipt"])
        booking.cancel(self.fresh(), "customer", self.owner_user)
        self.assertEqual(self.buttons(), ["Send receipt"])

    def test_an_imported_job_has_none(self):
        payment = self.receive("50.00")
        Payment.objects.filter(pk=payment.pk).update(import_key="bookkeeping:9005")
        self.assertNotIn("Send receipt", self.price())
        self.assertEqual(self.client.get(reverse("receipt-qr", args=[self.job.pk])).status_code, 404)

    def test_text_is_off_with_the_reason_until_it_can_go_and_then_goes_twice(self):
        self.receive(self.owed())
        self.assertRegex(self.price(), r'disabled aria-describedby="receipt-refused"')
        self.assertIn("No text consent", self.price())
        self.assertContains(self.text(), "No text consent, so no receipt was texted.")
        self.assertFalse(Message.objects.filter(kind="receipt").exists())
        self.agree()
        self.assertNotIn(" disabled", self.price())
        self.assertContains(self.text(), "Receipt queued.")
        self.text()
        self.assertEqual(Message.objects.filter(kind="receipt", status="queued").count(), 2)
        Customer.objects.filter(pk=self.customer.pk).update(mobile="")
        self.assertIn("No mobile number", self.price())

    def test_the_qr_code_and_view_open_the_receipt(self):
        self.receive(self.owed())
        url = receipts.receipt_url(payments.pay_link(self.job))
        self.assertIn(f'href="{url}" target="_blank"', self.price())
        page = self.client.get(reverse("receipt-qr", args=[self.job.pk]))
        self.assertContains(page, url)
        self.assertContains(page, "<svg")
        self.assertNotContains(page, "Scan to pay")
        self.assertContains(page, f'href="{reverse("appointment", args=[self.job.pk])}#price">Done')

    def test_the_email_has_the_pages_figures_in_one_order_and_ends_with_the_business(self):
        Customer.objects.filter(pk=self.customer.pk).update(email="pat@example.com")
        booking.set_final_price(self.job, D("200.00"), "Grumpy about the seats")
        self.receive(self.owed() + D("20.00"), reference="Venmo note 77", method=PaymentMethod.VENMO)
        sent = parse_qs(urlsplit(self.email()).query)
        self.assertEqual((sent["to"], sent["su"]), (["pat@example.com"], [f"Receipt from Dixie Detail, invoice J-{self.job.pk}"]))
        receipt, url = receipts.build(self.job), receipts.receipt_url(payments.pay_link(self.job))
        lines = sent["body"][0].split("\n")
        self.assertEqual(lines[:2], ["Thank you for choosing Dixie Detail.", ""])
        self.assertEqual(lines[2:-6], [
            f"Invoice: J-{self.job.pk}", f"Date: {receipt.date}", "Customer: Pat Example", "Vehicle: 2019 Toyota RAV4", "Location: Calhoun, TN",
            *(f"{row.label}: {row.words}" for row in receipt.lines), "Subtotal: $200.00", "Sales tax (Bradley County, 9.75%): $19.50", "Total: $219.50",
            f"Paid {receipt.payments[0].label}: $219.50", "Tip: $20.00", "Balance due: $0.00",
        ])
        self.assertEqual(lines[-6:], ["", f"Receipt: {url}", "", "Dixie Detail", "PO Box 21, Calhoun, TN 37309", "(423) 380-9120"])
        for private in ("Grumpy", "note 77", "Sample Rd"):
            self.assertNotIn(private, sent["body"][0])

    def test_no_address_leaves_to_blank(self):
        self.receive(self.owed())
        self.assertNotIn("&to=", self.email())
        self.assertTrue(self.email(ANDROID).startswith("mailto:?subject=Receipt%20from"))

    def test_too_many_lines_leave_the_service_lines_out_never_the_totals(self):
        for position in range(40):
            AppointmentLine.objects.create(appointment=self.job, position=position + 5, kind="add_on",
                                           description=f"A made-up & rather long add-on, number {position}", amount=D("1.00"))
        self.receive(self.owed())
        for agent in (FEDORA, ANDROID):
            link = self.email(agent)
            self.assertLess(len(link), 2000)
            body = unquote(link)
            self.assertNotIn("add-on", body)
            for kept in ("Subtotal: ", "Total: ", "Paid ", "Balance due: $0.00", "/receipt/", "(423) 380-9120"):
                self.assertIn(kept, body)

    def test_even_the_longest_names_and_many_payments_fit(self):
        Customer.objects.filter(pk=self.customer.pk).update(first_name="é" * 100, last_name="ü" * 100, email="p" * 60 + "@" + "e" * 60 + ".com")
        for _ in range(20):
            self.receive("5.00")
        for agent in (FEDORA, ANDROID):
            self.assertLess(len(self.email(agent)), 2000)
            self.assertIn("Balance due: $", unquote(self.email(agent)))


@override_settings(ALLOWED_HOSTS=[HOST])
class EmailLinkTests(SimpleTestCase):
    SUBJECT, BODY = "Wash & wax #2", "Thanks!\nTotal: $5.00 & up #1\n100% done + more"

    def test_on_a_phone_it_is_a_mailto_link(self):
        for agent in (ANDROID, IPHONE):
            link = email_links.compose_url(browser(agent), "pat+car@example.com", self.SUBJECT, [self.BODY])
            address, _, query = link.removeprefix("mailto:").partition("?")
            self.assertEqual(address, "pat%2Bcar@example.com")
            self.assertEqual(query.count("&"), 1)
            self.assertNotIn("#", link)
            self.assertNotIn("+", link)
            said = {name: unquote(value) for name, value in (part.split("=") for part in query.split("&"))}
            self.assertEqual(said, {"subject": self.SUBJECT, "body": self.BODY.replace("\n", "\r\n")})

    def test_on_a_computer_it_is_gmails_compose_screen(self):
        link = email_links.compose_url(browser(FEDORA), "pat+car@example.com", self.SUBJECT, [self.BODY])
        self.assertTrue(link.startswith("https://mail.google.com/mail/?view=cm&fs=1&to="))
        self.assertNotIn("#", link)
        self.assertEqual(parse_qs(urlsplit(link).query), {"view": ["cm"], "fs": ["1"], "to": ["pat+car@example.com"], "su": [self.SUBJECT], "body": [self.BODY]})

    def test_the_account_is_named_when_it_is_set(self):
        self.assertNotIn("authuser", email_links.compose_url(browser(FEDORA), "pat@example.com"))
        with self.settings(GMAIL_ACCOUNT="shop@example.com"):
            self.assertIn("&authuser=shop%40example.com&", email_links.compose_url(browser(FEDORA), "pat@example.com"))
            self.assertEqual(email_links.compose_url(browser(ANDROID), "pat@example.com"), "mailto:pat@example.com")

    def test_the_first_body_that_fits_is_used(self):
        start = len(email_links.compose_url(browser(FEDORA), "", "", ["x"])) - 1
        fits, over = "x" * (1999 - start), "x" * (2000 - start)
        self.assertEqual(len(email_links.compose_url(browser(FEDORA), bodies=[fits, "short"])), 1999)
        self.assertTrue(email_links.compose_url(browser(FEDORA), bodies=[over, "short"]).endswith("&body=short"))
