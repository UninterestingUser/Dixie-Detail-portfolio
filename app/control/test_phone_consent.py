"""Text consent taken on the phone, and the list of customers to call
(consent_views.py, decision 0160). Every name and number is made up."""

import datetime

from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment
from customers.models import Consent, Customer
from messaging.models import OptOut

from .consent_views import needing_consent, phone_question
from .fixtures import JobsTestCase, local, open_day

QUESTION = (
    "Is it okay if we text you at this number about your appointment, like confirmations, reminders and "
    "a review request afterward? You can reply STOP at any time."
)


class PhoneConsentTests(JobsTestCase):
    def url(self, customer=None):
        return reverse("customer-consent-phone", args=[(customer or self.customer).pk])

    def book(self, customer=None, days=10, hour=8):
        customer = customer or self.customer
        inputs = booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1)
        return booking.book(customer, self.vehicle, local(open_day(days), hour), inputs, address=self.address)

    def test_the_question_is_the_phone_question(self):
        # tools/check_docs.py checks it is word for word the one in text-messages.md.
        self.assertEqual(phone_question()["words"], QUESTION)

    def test_the_customer_page_links_to_it(self):
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, f'href="{self.url()}">Record text consent (by phone)</a>', html=False)

    def test_the_page_shows_the_question_and_both_answers(self):
        page = self.client.get(self.url())
        self.assertContains(page, QUESTION)
        self.assertContains(page, 'name="answer" value="yes"')
        self.assertContains(page, 'name="answer" value="no"')

    def test_yes_records_appointment_consent_with_its_source_words_and_number(self):
        response = self.client.post(self.url(), {"answer": "yes"})
        self.assertRedirects(response, reverse("customer", args=[self.customer.pk]), fetch_redirect_response=False)
        consent = Consent.objects.get(customer=self.customer)
        self.assertEqual(consent.kind, Consent.Kind.APPOINTMENT)
        self.assertTrue(consent.granted)
        self.assertEqual(consent.source, Consent.Source.PHONE)
        self.assertEqual(consent.get_source_display(), "Asked on the phone")
        self.assertEqual(consent.phone, "4235550101")
        self.assertEqual(consent.wording, QUESTION)
        self.assertEqual(consent.wording_version, phone_question()["version"])
        self.assertTrue(self.customer.has_consent(Consent.Kind.APPOINTMENT))

    def test_no_adds_a_row_and_never_edits_the_earlier_one(self):
        self.client.post(self.url(), {"answer": "yes"})
        self.client.post(self.url(), {"answer": "no"})
        answers = list(Consent.objects.filter(customer=self.customer).order_by("id").values_list("granted", "source"))
        self.assertEqual(answers, [(True, "phone"), (False, "phone")])
        self.assertFalse(self.customer.has_consent(Consent.Kind.APPOINTMENT))

    def test_no_answer_records_nothing(self):
        for data in ({}, {"answer": "maybe"}):
            page = self.client.post(self.url(), data)
            self.assertEqual(page.status_code, 200)
        self.assertFalse(Consent.objects.exists())

    def test_a_yes_does_not_clear_a_stop_reply(self):
        OptOut.objects.create(phone="4235550101", keyword="STOP", changed_at=timezone.now())
        self.assertContains(self.client.get(self.url()), "until the customer replies START")
        self.client.post(self.url(), {"answer": "yes"})
        self.assertTrue(OptOut.objects.get(phone="4235550101").active)

    def test_a_customer_without_a_mobile_number_cannot_be_recorded(self):
        landline = Customer.objects.create(first_name="Lee", last_name="Sample", mobile="")
        self.assertContains(self.client.get(self.url(landline)), "Add a mobile number")
        self.client.post(self.url(landline), {"answer": "yes"})
        self.assertFalse(Consent.objects.filter(customer=landline).exists())

    def test_next_returns_to_the_list_but_never_to_another_site(self):
        back = reverse("customers-consent")
        response = self.client.post(self.url(), {"answer": "yes", "next": back})
        self.assertRedirects(response, back, fetch_redirect_response=False)
        response = self.client.post(self.url(), {"answer": "yes", "next": "//evil.example/"})
        self.assertRedirects(response, reverse("customer", args=[self.customer.pk]), fetch_redirect_response=False)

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
        self.assertContains(page, "Call (423) 555-0101")
        self.assertContains(page, 'href="tel:+14235550101"')
        for name in ("Ann Agreed", "Ned Nojob", "Pam Past", "Cal Canceled"):
            self.assertNotContains(page, name)
        self.assertContains(self.client.get(reverse("customers")), f'href="{reverse("customers-consent")}"')

    def test_helpers_can_open_the_list(self):
        self.client.force_login(self.helper_user)
        self.assertEqual(self.client.get(reverse("customers-consent")).status_code, 200)
