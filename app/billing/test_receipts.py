"""Receipts (decision 0190): the page for every kind of job, its figures
against the job's Price part, what it leaves out, its headers and rate
limit, the pay link that becomes it, the text sent by hand, and the two
migrations. Every name, number and amount is made up."""

import datetime
import importlib
import re
from decimal import Decimal

from django.apps import apps
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment, AppointmentLine
from control.templatetags.control import money
from customers.models import Consent, Customer
from messaging import outbox, templates
from messaging.models import Message, MessageTemplate, OptOut
from messaging.testing import FakeQuo

from . import gift_cards, payments, receipts
from .methods import PaymentMethod
from .models import Payment, PayLink
from .test_payment_split import SplitTestCase
from .testing import event, post_event

D = Decimal


class ReceiptTestCase(SplitTestCase):
    def setUp(self):
        super().setUp()
        self.link = payments.pay_link(self.job)

    def page(self, status=200):
        response = self.public.get(f"/receipt/{self.link.code}")
        self.assertEqual(response.status_code, status, response.content)
        return response

    def pay(self, **options):
        """The balance in full, in cash."""
        return self.receive(self.owed(), **options)

    def paid_by_link(self, session_id="cs_fake_paid"):
        """Stripe's webhook for the balance paid through the pay link."""
        made = self.stripe.paid_intent(int(self.owed() * 100))
        post_event(self.public, event("checkout.session.completed", {
            "id": session_id, "payment_status": "paid", "payment_intent": made["payment_intent"], "metadata": {"pay_code": self.link.code}}))


class PageTests(ReceiptTestCase):
    def test_paid_in_full(self):
        self.pay(paid_at=timezone.make_aware(datetime.datetime(2026, 12, 3, 13, 0)))
        page = self.page()
        bill = self.bill()
        for text in (f"<title>Dixie-Detail-Invoice-J-{self.job.pk}</title>", f"Invoice J-{self.job.pk}", "PO Box 21, Calhoun, TN 37309",
                     "(423) 380-9120", "dixiedetail.com", "Pat Example", "Calhoun, TN", "2019 Toyota RAV4", "Full Detail",
                     "Sales tax (Bradley County, 9.75%)", "Dec 3, 2026, Cash", "Paid in full", "Save as PDF"):
            self.assertContains(page, text)
        for amount in (bill.before_tax, bill.tax, bill.total):
            self.assertContains(page, f"<td>{money(amount)}</td>")
        self.assertNotContains(page, "/pay/")
        self.assertNotContains(page, "Balance due")

    def test_part_paid_it_links_to_the_pay_page(self):
        self.receive("50.00")
        page = self.page()
        self.assertContains(page, f"Balance due: {money(self.owed())}")
        self.assertContains(page, f'href="https://api.example.com/pay/{self.link.code}"')
        self.assertNotContains(page, "Paid in full")

    def test_a_split_with_a_card_and_a_tip(self):
        self.receive("100.00")
        charge = self.tap_to_pay(self.owed() + D("20.00"))
        payments.record_charge_on(self.job, charge, user=self.owner_user)
        page = self.page()
        self.assertContains(page, ", Cash</td><td>$100.00</td>")
        self.assertContains(page, ", Card, Visa ending 4242")
        self.assertContains(page, f"{money(charge.amount)} with the tip")
        self.assertContains(page, "<td>Tip</td><td>$20.00</td>")
        self.assertNotContains(page, charge.charge_id)

    def test_cash_app_reads_in_the_customers_words(self):
        self.pay(method=PaymentMethod.CASH_APP_DIRECT)
        self.assertContains(self.page(), ", Cash App</td>")
        self.assertNotContains(self.page(), "$cashtag")

    def test_a_gift_card_never_shows_its_code(self):
        card = gift_cards.sell(amount=D("60.00"), method=PaymentMethod.CASH, buyer=self.customer, user=self.owner_user)
        gift_cards.redeem(self.job, card, user=self.owner_user)
        page = self.page()
        self.assertContains(page, ", Gift card</td><td>$60.00</td>")
        self.assertNotContains(page, card.code)

    def test_a_refund_shows_without_its_reason_and_leaves_it_paid(self):
        payment = self.pay()
        payments.refund_by_hand(payment, D("20.00"), "A made-up complaint", self.owner_user)
        page = self.page()
        self.assertRegex(page.content.decode(), r"<td>Refunded \w{3} \d+, \d{4}</td><td>-\$20\.00</td>")
        self.assertContains(page, "Paid in full")
        self.assertNotContains(page, "complaint")

    def test_an_adjustment_never_gives_its_reason_and_a_discount_gives_its_name(self):
        AppointmentLine.objects.create(appointment=self.job, position=8, kind="promotion", description="A made-up sale", amount=D("-10.00"))
        AppointmentLine.objects.create(appointment=self.job, position=9, kind="customer_price", description="Neighbor price", amount=D("-5.00"))
        booking.set_final_price(self.job, D("200.00"), "Grumpy about the seats")
        self.pay()
        page = self.page()
        self.assertContains(page, "<td>Adjustment</td><td>-$")
        self.assertContains(page, "<td>A made-up sale</td><td>-$10.00</td>")
        self.assertContains(page, "<td>Neighbor price</td><td>-$5.00</td>")
        self.assertContains(page, "<td>Subtotal</td><td>$200.00</td>")
        self.assertNotContains(page, "Grumpy")
        self.assertNotContains(page, "On-site")

    def test_a_total_typed_after_tax_is_exact(self):
        price, typed = payments.price_for_total(self.job, D("152"))
        self.assertEqual(typed, D("152.00"))
        booking.set_final_price(self.job, price, "A made-up deal")
        booking.keep_typed_total(self.job, typed)
        self.pay()
        self.assertContains(self.page(), "<td>Total</td><td>$152.00</td>")
        self.assertContains(self.page(), "Paid in full")

    def test_its_figures_are_the_jobs_price_part_to_the_cent(self):
        booking.set_final_price(self.job, D("187.35"), "A made-up deal")
        self.receive("61.27")
        self.receive("20.00", method=PaymentMethod.VENMO)
        price = self.client.get(reverse("appointment", args=[self.job.pk])).content.decode()
        price = price[price.index('<table class="lines">'):]
        amounts = re.findall(r'class="amount">([^<]+)<', price[:price.index("</table>")])
        receipt = receipts.build(self.job)
        mine = [row.words for row in receipt.lines] + [receipt.subtotal.words, receipt.tax.words, receipt.total.words]
        mine += [f"−{row.words}" for row in receipt.payments] + [receipt.balance.words]
        self.assertEqual(mine, amounts)
        page = self.page()
        for amount in (row.removeprefix("−") for row in amounts):
            self.assertContains(page, amount)

    def test_what_it_leaves_out(self):
        Customer.objects.filter(pk=self.customer.pk).update(email="pat@example.com", notes="Has a made-up dog")
        self.receive(self.owed(), method=PaymentMethod.CHECK, reference="Check 5512", notes="A made-up note")
        page = self.page()
        for text in ("Sample Rd", "37309</dd>", "pat@example.com", "423555", "555-0101", "5512", "made-up"):
            self.assertNotContains(page, text)

    def test_it_exists_once_a_payment_is_recorded_here(self):
        self.page(404)
        payment = self.receive("50.00")
        self.page()
        payments.remove(payment, self.owner_user)
        self.page(404)

    def test_an_imported_jobs_payment_and_an_unknown_code_get_the_same_plain_page(self):
        payment = self.pay()
        Payment.objects.filter(pk=payment.pk).update(import_key="bookkeeping:9003")
        imported = self.page(404)
        self.assertNotContains(imported, "Pat", status_code=404)
        self.assertEqual(self.public.get("/receipt/ZZZZZZZZ").content, imported.content)

    def test_a_canceled_job_owes_nothing(self):
        self.receive("50.00")
        booking.cancel(self.job, "customer", self.owner_user)
        page = self.page()
        self.assertContains(page, "Canceled. Nothing is owed.")
        self.assertNotContains(page, "/pay/")
        self.assertContains(self.public.get(f"/pay/{self.link.code}"), "This link is closed", status_code=410)
        self.assertContains(self.public.get(f"/pay/{self.link.code}?done=1"), "This link is closed", status_code=410)

    def test_a_job_with_no_address_or_vehicle_still_has_one(self):
        Appointment.objects.filter(pk=self.job.pk).update(service_address=None, vehicle=None)
        self.job.refresh_from_db()
        self.pay()
        page = self.page()
        self.assertNotContains(page, "Sales tax")
        self.assertNotContains(page, "None")

    def test_its_headers_and_rate_limit_are_the_pay_pages(self):
        self.pay()
        for response in (self.page(), self.public.get(f"/pay/{self.link.code}"), self.public.get("/receipt/ZZZZZZZZ")):
            self.assertEqual((response["Cache-Control"], response["X-Robots-Tag"], response["Referrer-Policy"]), ("no-store", "noindex", "no-referrer"))
        for _ in range(17):
            self.page()
        self.assertContains(self.page(429), "Too many tries", status_code=429)
        self.assertEqual(self.public.post(f"/receipt/{self.link.code}").status_code, 405)


class PayLinkBecomesItTests(ReceiptTestCase):
    def back(self, query="?done=1"):
        return self.public.get(f"/pay/{self.link.code}{query}")

    def returned_at(self):
        return PayLink.objects.get(pk=self.link.pk).returned_at

    def test_before_payment_it_asks_for_the_balance_and_after_it_is_the_receipt(self):
        self.assertTrue(self.back("")["Location"].startswith("https://checkout.stripe.com/"))
        self.paid_by_link()
        self.assertRedirects(self.back(""), f"/receipt/{self.link.code}", fetch_redirect_response=False)
        self.assertRedirects(self.back(), f"/receipt/{self.link.code}", fetch_redirect_response=False)

    def test_back_before_the_webhook_it_waits_five_refreshes_and_counts_one_return(self):
        self.back("")
        page = self.back()
        self.assertContains(page, "Thank you.")
        self.assertContains(page, "Your receipt will be here in a moment.")
        returned = self.returned_at()
        self.assertIsNotNone(returned)
        seen = 0
        while found := re.search(r'http-equiv="refresh" content="5;url=([^"]+)"', page.content.decode()):
            seen += 1
            page = self.public.get(found[1].replace("&amp;", "&"))
        self.assertEqual(seen, 5)
        self.assertContains(page, "Your receipt will be here in a moment.")
        self.assertContains(page, "Reload this page")
        self.assertEqual(self.returned_at(), returned)
        self.assertContains(self.back("?done=1&refresh=x"), "Reload this page")
        self.paid_by_link()
        self.assertRedirects(self.back("?done=1&refresh=5"), f"/receipt/{self.link.code}", fetch_redirect_response=False)

    def test_back_with_the_webhook_in_and_a_balance_left_it_is_the_receipt(self):
        """The price went up while the customer was on Stripe's page."""
        self.back("")
        self.paid_by_link(PayLink.objects.get(pk=self.link.pk).session_id)
        AppointmentLine.objects.create(appointment=self.job, position=9, kind="custom", description="More", amount=D("30.00"))
        self.assertGreater(self.owed(), 0)
        self.assertRedirects(self.back(), f"/receipt/{self.link.code}", fetch_redirect_response=False)
        self.assertIsNone(self.returned_at())

    def test_nothing_owed_and_no_receipt_says_so(self):
        payment = self.pay()
        Payment.objects.filter(pk=payment.pk).update(import_key="bookkeeping:9004")
        self.assertContains(self.back(""), "Nothing is owed on this job.")


@override_settings(TEXTS_MODE="live", TEXTS_QUIET_START="00:00", TEXTS_QUIET_END="23:59")
class TextTests(ReceiptTestCase):
    def setUp(self):
        super().setUp()
        self.quo = FakeQuo()
        patch = self.quo.patch()
        patch.start()
        self.addCleanup(patch.stop)
        self.consent = Consent.objects.create(customer=self.customer, kind=Consent.Kind.APPOINTMENT, granted=True,
                                              phone=self.customer.mobile, source=Consent.Source.PHONE)
        Message.objects.all().delete()

    def sent(self):
        return Message.objects.filter(kind=Message.Kind.RECEIPT).order_by("pk")

    def test_it_gives_what_was_received_and_the_link_and_goes_at_once_every_time(self):
        total = self.owed()
        self.receive(total + D("20.00"), paid_at=timezone.make_aware(datetime.datetime(2026, 12, 3, 13, 0)))
        self.assertFalse(self.sent().exists())
        for _ in range(2):
            receipts.send_text(self.job)
            outbox.send_due()
        first, second = self.sent()
        self.assertEqual(first.body, f"Dixie Detail: Thank you! We received {payments.dollars(total + D('20.00'))} on Thursday, Dec 3 for your "
                                     f"Full Detail. Your receipt: https://api.example.com/receipt/{self.link.code}")
        self.assertEqual((first.status, second.status, second.reason), ("sent", "sent", ""))
        self.assertEqual((second.body, first.trigger), (first.body, Message.Trigger.STAFF))

    def test_two_tapped_together_both_go(self):
        self.pay()
        receipts.send_text(self.job)
        receipts.send_text(self.job)
        outbox.send_due()
        self.assertEqual([text.status for text in self.sent()], ["sent", "sent"])

    def test_who_cant_be_texted_and_why(self):
        with self.assertRaisesMessage(payments.PaymentError, "No payment"):
            receipts.send_text(self.job)
        self.pay()
        OptOut.objects.create(phone=self.customer.mobile, active=True, keyword="STOP", changed_at=timezone.now())
        self.assertEqual(receipts.text_refused(self.job), "Replied STOP")
        OptOut.objects.all().delete()
        self.consent.delete()
        self.assertEqual(receipts.text_refused(self.job), "No text consent")
        self.job.customer.mobile = ""
        self.assertEqual(receipts.text_refused(self.job), "No mobile number")
        with self.assertRaises(payments.PaymentError):
            receipts.send_text(self.job)
        self.assertFalse(self.sent().exists())

    def test_one_queued_by_the_old_version_never_goes(self):
        self.pay()
        old = Message.objects.create(direction=Message.Direction.OUTBOUND, kind=Message.Kind.RECEIPT, customer=self.customer, appointment=self.job,
                                     phone=self.customer.mobile, body="Dixie Detail: Thank you! We received $250.00 by cash.",
                                     status=Message.Status.QUEUED, trigger=Message.Trigger.CUSTOMER, due_at=timezone.now())
        outbox.send_due()
        old.refresh_from_db()
        self.assertEqual((old.status, old.reason), ("blocked", "Receipts are sent by hand now. Use Send receipt."))

    def test_one_whose_payment_came_off_first_never_goes(self):
        payment = self.pay()
        text = receipts.send_text(self.job)
        payments.remove(payment, self.owner_user)
        outbox.send_due()
        text.refresh_from_db()
        self.assertEqual((text.status, text.reason), ("blocked", "No payment is recorded on this job."))


class WordingMigrationTests(ReceiptTestCase):
    migration = importlib.import_module("messaging.migrations.0019_receipt_link")
    NEW = "Dixie Detail: Thank you! We received {price} on {date} for your {service}. Your receipt: {receipt}"

    def forwards(self, text):
        MessageTemplate.objects.update_or_create(key="receipt", defaults={"text": text})
        self.migration.forwards(apps, None)
        return MessageTemplate.objects.get(key="receipt")

    def test_the_starting_wording_is_replaced(self):
        saved = self.forwards(self.migration.OLD_RECEIPT)
        self.assertEqual((saved.text, templates.rules_for("receipt").default_text), (self.NEW, self.NEW))
        self.assertEqual(saved.history.order_by("-history_id").first().text, self.NEW)
        self.migration.backwards(apps, None)
        self.assertEqual(templates.get("receipt").text, self.migration.OLD_RECEIPT)

    def test_edited_wording_is_kept_with_the_link_at_its_end(self):
        edited = "Dixie Detail: Thanks a bunch! {price} by {method}."
        self.assertEqual(self.forwards(edited).text, f"{edited} {{receipt}}")
        self.assertEqual(templates.check_wording("receipt", f"{edited} {{receipt}}"), [])
        self.migration.backwards(apps, None)
        self.assertEqual(templates.get("receipt").text, edited)

    def test_wording_with_the_link_is_left_alone(self):
        text = "Dixie Detail: {receipt} Thanks!"
        self.assertEqual(self.forwards(text).text, text)


class InvoiceMigrationTests(TransactionTestCase):
    before, after = [("billing", "0008_split_changes")], [("billing", "0009_delete_invoice")]

    def tearDown(self):
        MigrationExecutor(connection).migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_it_stops_when_the_table_has_a_row(self):
        executor = MigrationExecutor(connection)
        executor.migrate(self.before)
        old = executor.loader.project_state(self.before).apps
        customer = Customer.objects.create(first_name="Pat", mobile="4235550142")
        job = Appointment.objects.create(customer=customer, scheduled_start=timezone.now(), status="booked")
        invoice = old.get_model("billing", "Invoice").objects.create(
            appointment_id=job.pk, number="1", state_rate=7, local_rate=2, taxable_amount=1, state_tax=0, local_tax=0, total=1)
        with self.assertRaisesMessage(RuntimeError, "1 row(s)"):
            MigrationExecutor(connection).migrate(self.after)
        invoice.delete()
        MigrationExecutor(connection).migrate(self.after)
        self.assertNotIn("billing_invoice", connection.introspection.table_names())
