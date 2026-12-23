"""Text consent recorded in the control app, "Recorded by mistake", and the
list of customers to ask (consent_views.py, decisions 0160 and 0165). Every
name and number is made up."""

import datetime

from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment
from core import formats
from customers.models import Consent, Customer
from messaging.models import OptOut

from .consent_views import input_value, needing_consent, phone_question
from .fixtures import JobsTestCase, local, open_day

QUESTION = (
    "Is it okay if we text you at this number about your appointment, like confirmations, reminders and "
    "a review request afterward? You can reply STOP at any time."
)


class RecordConsentTests(JobsTestCase):
    def url(self, customer=None):
        return reverse("customer-consent", args=[(customer or self.customer).pk])

    def book(self, customer=None, days=10, hour=8):
        customer = customer or self.customer
        inputs = booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1)
        return booking.book(customer, self.vehicle, local(open_day(days), hour), inputs, address=self.address)

    def answer(self, answer="yes", method="phone", agreed_at=None, **more):
        data = {"answer": answer, "method": method, "agreed_at": input_value(timezone.now()) if agreed_at is None else agreed_at, **more}
        return self.client.post(self.url(), data)

    def test_the_question_is_the_phone_question(self):
        # tools/check_docs.py checks it is word for word the one in text-messages.md.
        self.assertEqual(phone_question()["words"], QUESTION)

    def test_the_customer_page_links_to_it(self):
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, f'href="{self.url()}">Record consent</a>', html=False)

    def test_the_page_shows_the_question_how_when_a_note_and_both_answers(self):
        page = self.client.get(self.url())
        self.assertContains(page, QUESTION)
        self.assertContains(page, "How did they agree?")
        self.assertContains(page, 'name="method" value="phone" required')
        self.assertContains(page, "Said yes in person or on the phone")
        self.assertContains(page, 'name="method" value="text_yes" required')
        self.assertContains(page, "Replied yes by text")
        self.assertContains(page, 'type="datetime-local" id="agreed_at" name="agreed_at"')
        self.assertContains(page, 'name="note"')
        self.assertContains(page, 'name="answer" value="yes"')
        self.assertContains(page, 'name="answer" value="no"')

    def test_copy_wording_copies_the_current_version_word_for_word(self):
        page = self.client.get(self.url())
        self.assertContains(page, f'<button type="button" class="link" data-copy="{QUESTION}">Copy wording</button>', html=True)
        self.assertContains(page, phone_question()["version"])
        self.answer(method="text_yes")
        consent = Consent.objects.get(customer=self.customer)
        self.assertEqual((consent.wording, consent.wording_version), (QUESTION, phone_question()["version"]))

    def test_yes_records_how_when_the_note_who_and_the_words(self):
        agreed = timezone.now() - datetime.timedelta(days=2)
        response = self.answer(method="text_yes", agreed_at=input_value(agreed), note="Quo thread")
        self.assertRedirects(response, reverse("customer", args=[self.customer.pk]) + "#texts", fetch_redirect_response=False)
        consent = Consent.objects.get(customer=self.customer)
        self.assertEqual(consent.kind, Consent.Kind.APPOINTMENT)
        self.assertTrue(consent.granted)
        self.assertEqual(consent.source, Consent.Source.TEXT_YES)
        self.assertEqual(consent.method, "Replied yes by text")
        self.assertEqual(input_value(consent.agreed_at), input_value(agreed))
        self.assertGreater(consent.recorded_at, consent.agreed_at + datetime.timedelta(days=1))
        self.assertEqual(consent.note, "Quo thread")
        self.assertEqual(consent.recorded_by, self.owner_user)
        self.assertEqual(consent.phone, "4235550101")
        self.assertEqual(consent.wording, QUESTION)
        self.assertTrue(self.customer.has_consent(Consent.Kind.APPOINTMENT))

    def test_in_person_or_on_the_phone_is_the_old_phone_source(self):
        self.answer(method="phone")
        consent = Consent.objects.get(customer=self.customer)
        self.assertEqual(consent.source, "phone")
        self.assertEqual(consent.get_source_display(), "Said yes in person or on the phone")

    def test_how_they_agreed_is_required(self):
        for method in ("", "web_form", "text_reply", "import", "mistake", "maybe"):
            with self.subTest(method=method):
                page = self.answer(method=method)
                self.assertEqual(page.status_code, 200)
                self.assertContains(page, "Pick how they agreed.")
        self.assertFalse(Consent.objects.exists())

    def test_a_future_agreed_time_is_refused(self):
        page = self.answer(agreed_at=input_value(timezone.now() + datetime.timedelta(minutes=5)))
        self.assertContains(page, "can&#x27;t be in the future")
        page = self.answer(agreed_at="")
        self.assertContains(page, "Enter when they agreed.")
        self.assertFalse(Consent.objects.exists())

    def test_the_time_defaults_to_now_in_eastern_time(self):
        page = self.client.get(self.url())
        self.assertContains(page, f'value="{input_value(timezone.now())}"')

    def test_no_adds_a_row_and_never_edits_the_earlier_one(self):
        self.answer("yes")
        self.answer("no")
        answers = list(Consent.objects.filter(customer=self.customer).order_by("id").values_list("granted", "source"))
        self.assertEqual(answers, [(True, "phone"), (False, "phone")])
        self.assertFalse(self.customer.has_consent(Consent.Kind.APPOINTMENT))
        self.assertEqual(Consent.objects.latest("id").method, "Said no in person or on the phone")

    def test_no_answer_records_nothing(self):
        for answer in ("", "maybe"):
            page = self.answer(answer)
            self.assertContains(page, "Pick Yes or No.")
        self.assertFalse(Consent.objects.exists())

    def test_a_yes_does_not_clear_a_stop_reply(self):
        OptOut.objects.create(phone="4235550101", keyword="STOP", changed_at=timezone.now())
        self.assertContains(self.client.get(self.url()), "until the customer replies START")
        self.answer("yes")
        self.assertTrue(OptOut.objects.get(phone="4235550101").active)

    def test_a_customer_without_a_mobile_number_cannot_be_recorded(self):
        landline = Customer.objects.create(first_name="Lee", last_name="Sample", mobile="")
        self.assertContains(self.client.get(self.url(landline)), "Add a mobile number")
        self.client.post(self.url(landline), {"answer": "yes", "method": "phone", "agreed_at": input_value(timezone.now())})
        self.assertFalse(Consent.objects.filter(customer=landline).exists())

    def test_next_returns_to_the_list_but_never_to_another_site(self):
        back = reverse("customers-consent")
        response = self.answer(next=back)
        self.assertRedirects(response, back, fetch_redirect_response=False)
        response = self.answer(next="//evil.example/")
        self.assertRedirects(response, reverse("customer", args=[self.customer.pk]) + "#texts", fetch_redirect_response=False)

    def test_website_consent_gets_the_website_method(self):
        from publicapi import consent

        when = timezone.now() - datetime.timedelta(minutes=3)
        [row] = consent.record(self.customer, "4235550101", {"version": "2026-11-25", "appointment": True}, when=when)
        self.assertEqual((row.source, row.method), (Consent.Source.WEB_FORM, "Website checkbox"))
        self.assertEqual((row.agreed_at, row.recorded_at), (when, when))

    def test_the_customer_page_shows_how_when_wording_and_note(self):
        agreed = timezone.now() - datetime.timedelta(days=3)
        self.answer(method="text_yes", agreed_at=input_value(agreed), note="Quo thread")
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, "Agreed to appointment texts")
        detail = (f'<span class="sub" id="consent-detail">Replied yes by text · agreed {formats.long_date(agreed)} · '
                  f'wording {phone_question()["version"]} · Quo thread</span>')
        self.assertContains(page, detail, html=True)
        self.assertContains(page, "by owner")


class RecordedByMistakeTests(JobsTestCase):
    def mark(self, reason="Recorded on the wrong customer"):
        return self.client.post(reverse("customer-consent-mistake", args=[self.customer.pk]), {"reason": reason})

    def record(self, source=Consent.Source.PHONE, granted=True):
        return Consent.objects.create(customer=self.customer, kind=Consent.Kind.APPOINTMENT, granted=granted,
                                      phone="4235550101", source=source)

    def test_a_manager_adds_a_row_with_who_and_why_and_nothing_is_deleted(self):
        earlier = self.record()
        self.mark()
        self.assertTrue(Consent.objects.filter(pk=earlier.pk, granted=True).exists())
        row = Consent.objects.latest("recorded_at", "id")
        self.assertEqual((row.granted, row.source, row.note, row.recorded_by),
                         (False, Consent.Source.MISTAKE, "Recorded on the wrong customer", self.owner_user))
        self.assertEqual(row.get_source_display(), "Recorded by mistake")
        self.assertFalse(self.customer.has_consent(Consent.Kind.APPOINTMENT))

    def test_the_customer_page_then_shows_no_answer_recorded(self):
        self.record()
        self.assertContains(self.client.get(reverse("customer", args=[self.customer.pk])), "Recorded by mistake?")
        self.mark()
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, "No answer recorded.")
        self.assertNotContains(page, "Their latest answer is no")
        self.assertNotContains(page, "Recorded by mistake?")
        self.assertContains(page, "Recorded on the wrong customer")

    def test_a_reason_is_required(self):
        self.record()
        self.mark(reason="  ")
        self.assertEqual(Consent.objects.count(), 1)

    def test_only_a_manager(self):
        self.record()
        self.client.force_login(self.helper_user)
        self.assertNotContains(self.client.get(reverse("customer", args=[self.customer.pk])), "Recorded by mistake?")
        self.mark()
        self.assertEqual(Consent.objects.count(), 1)
        self.assertTrue(self.customer.has_consent(Consent.Kind.APPOINTMENT))

    def test_only_an_answer_recorded_in_the_control_app(self):
        for source in (Consent.Source.WEB_FORM, Consent.Source.TEXT_REPLY, Consent.Source.IMPORT):
            with self.subTest(source=source):
                Consent.objects.all().delete()
                self.record(source)
                self.mark()
                self.assertEqual(Consent.objects.count(), 1)

    def test_the_customer_is_on_the_need_consent_list_with_no_answer_recorded(self):
        self.record()
        self.mark()
        inputs = booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1)
        booking.book(self.customer, self.vehicle, local(open_day(10), 8), inputs, address=self.address)
        self.assertEqual([c.pk for c in needing_consent()], [self.customer.pk])
        page = self.client.get(reverse("customers-consent"))
        self.assertContains(page, "No answer recorded")
        self.assertNotContains(page, "Said no")

    def test_the_outbox_counts_it_as_no_consent_recorded(self):
        from messaging.outbox import consent_reason
        from messaging.models import Message

        self.record()
        self.mark()
        message = Message(customer=self.customer)
        self.assertEqual(consent_reason(message, None), "No appointment-text consent recorded.")


class NeedConsentListTests(JobsTestCase):
    def url(self, customer=None):
        return reverse("customer-consent", args=[(customer or self.customer).pk])

    def book(self, customer=None, days=10, hour=8):
        customer = customer or self.customer
        inputs = booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1)
        return booking.book(customer, self.vehicle, local(open_day(days), hour), inputs, address=self.address)

    def test_the_list_shows_customers_with_booked_jobs_and_no_consent_with_a_call_button(self):
        agreed = Customer.objects.create(first_name="Ann", last_name="Agreed", mobile="4235550102")
        Consent.objects.create(customer=agreed, kind=Consent.Kind.APPOINTMENT, granted=True, phone="4235550102", source=Consent.Source.WEB_FORM)
        declined = Customer.objects.create(first_name="Dee", last_name="Declined", mobile="4235550103")
        Consent.objects.create(customer=declined, kind=Consent.Kind.APPOINTMENT, granted=False, phone="4235550103", source=Consent.Source.IMPORT)
        no_job = Customer.objects.create(first_name="Ned", last_name="Nojob", mobile="4235550104")
        past = Customer.objects.create(first_name="Pam", last_name="Past", mobile="4235550105")
        canceled = Customer.objects.create(first_name="Cal", last_name="Canceled", mobile="4235550106")
        self.book(days=20)
        self.book(agreed, days=12)
        self.book(declined, days=5)
        job = self.book(past, days=3)
        Appointment.objects.filter(pk=job.pk).update(scheduled_start=job.scheduled_start - datetime.timedelta(days=30))
        self.book(canceled, days=8)
        Appointment.objects.filter(customer=canceled).update(status=Appointment.Status.CANCELED)

        self.assertEqual([c.pk for c in needing_consent()], [declined.pk, self.customer.pk])
        page = self.client.get(reverse("customers-consent"))
        self.assertContains(page, "Dee Declined")
        self.assertContains(page, "Said no")
        self.assertContains(page, "No answer recorded")
        self.assertContains(page, "(423) 555-0101")
        self.assertContains(page, 'href="tel:+14235550101"')
        for name in ("Ann Agreed", "Ned Nojob", "Pam Past", "Cal Canceled"):
            self.assertNotContains(page, name)
        self.assertContains(self.client.get(reverse("customers")), f'href="{reverse("customers-consent")}"')

    def test_helpers_can_open_the_list(self):
        self.client.force_login(self.helper_user)
        self.assertEqual(self.client.get(reverse("customers-consent")).status_code, 200)
