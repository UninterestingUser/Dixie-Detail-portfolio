"""Which bookings, changes and cancellations queue which text (decision
0133): the control app's booking, change and cancel screens, and a known
customer's website booking. The outbox decides later whether each goes."""

from django.urls import reverse

from appointments import booking
from appointments.models import Appointment
from control.fixtures import JobsTestCase, local, open_day
from publicapi.test_confirmation import ConfirmationTestCase

from .models import Message


def texts(kind=None):
    found = Message.objects.filter(direction=Message.Direction.OUTBOUND)
    return list(found.filter(kind=kind) if kind else found)


class ControlAppTests(JobsTestCase):
    def setUp(self):
        super().setUp()
        self.day = open_day(10)

    def book_in_app(self, **changes):
        response = self.client.post(reverse("appointment-new", args=[self.customer.pk]), self.booking_data(self.day, **changes))
        self.assertEqual(response.status_code, 302, getattr(response, "content", b"")[:2000])
        return Appointment.objects.latest("created_at")

    def test_a_control_app_booking_queues_the_booking_confirmation(self):
        job = self.book_in_app()
        [text] = texts()
        self.assertEqual((text.kind, text.appointment, text.phone), (Message.Kind.BOOKING_CONFIRMATION, job, "4235550101"))
        # Caused by staff, so it waits out quiet hours (decision 0142).
        self.assertEqual(text.trigger, Message.Trigger.STAFF)
        self.assertIn("at 100 Sample Rd.", text.body)
        self.assertNotIn("Calhoun", text.body)

    def book_series_in_app(self):
        # A later visit can fall on a Sunday, depending on today's date: the
        # override reason lets it book, since these tests are about the texts.
        self.book_in_app(service=self.monthly.pk, repeat="monthly", visits="3", condition_level="",
                         override_reason="A made-up series for the test")

    def test_a_series_gets_one_booking_confirmation(self):
        self.book_series_in_app()
        self.assertEqual(len(texts()), 1)

    def test_a_customer_with_no_mobile_gets_nothing_queued(self):
        self.customer.mobile = ""
        self.customer.save()
        self.book_in_app()
        self.assertEqual(texts(), [])

    def change(self, job, **changes):
        return self.client.post(reverse("appointment-edit", args=[job.pk]), self.booking_data(self.day, crew_size="1", **changes))

    def booked_job(self):
        return booking.book(self.customer, self.vehicle, local(self.day), booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1),
                            address=self.address)

    def test_moving_a_job_queues_a_change_notice(self):
        job = self.booked_job()
        response = self.change(job, time="09:00")
        self.assertEqual(response.status_code, 302)
        [text] = texts(Message.Kind.CHANGE_NOTICE)
        self.assertIn("arriving at 9:00 AM", text.body)

    def test_changing_the_services_queues_a_change_notice(self):
        job = self.booked_job()
        self.change(job, condition_level="2", reason="Heavier soiling than described")
        self.assertEqual(len(texts(Message.Kind.CHANGE_NOTICE)), 1)

    def test_the_box_sends_no_change_notice(self):
        job = self.booked_job()
        page = self.client.get(reverse("appointment-edit", args=[job.pk]))
        self.assertContains(page, "Don&#x27;t text the customer about this change")
        self.change(job, time="09:00", no_text="on")
        self.assertEqual(texts(), [])

    def test_changing_only_the_notes_sends_nothing(self):
        job = self.booked_job()
        self.change(job, notes="Gate code is with the owner")
        self.assertEqual(texts(), [])

    def test_the_new_booking_form_has_no_box(self):
        self.assertNotContains(self.client.get(reverse("appointment-new", args=[self.customer.pk])), "Don&#x27;t text the customer")

    def test_customer_canceled_and_dixie_detail_canceled_queue_a_notice(self):
        for choice in ("customer", "business"):
            with self.subTest(choice=choice):
                Message.objects.all().delete()
                job = self.booked_job()
                self.client.post(reverse("appointment-cancel", args=[job.pk]), {"cancel": choice})
                [text] = texts()
                self.assertEqual(text.kind, Message.Kind.CANCELLATION_NOTICE)
                self.assertIn("is canceled", text.body)

    def test_a_series_canceled_with_its_later_visits_gets_one_notice(self):
        self.book_series_in_app()
        first = Appointment.objects.order_by("scheduled_start").first()
        Message.objects.all().delete()
        self.client.post(reverse("appointment-cancel", args=[first.pk]), {"cancel": "customer", "visits": "later"})
        [text] = texts()
        self.assertIn("and the visits after it are canceled", text.body)

    def test_created_by_mistake_sends_nothing(self):
        job = self.book_in_app()
        self.client.post(reverse("appointment-cancel", args=[job.pk]), {"remove": "yes"})
        [text] = texts()
        self.assertEqual((text.kind, text.status), (Message.Kind.BOOKING_CONFIRMATION, Message.Status.BLOCKED))


class WebsiteTests(ConfirmationTestCase):
    def test_a_known_customer_gets_the_booking_confirmation_at_booking(self):
        self.known_customer()
        appointment, _ = self.booked(self.post())
        [text] = texts()
        self.assertEqual((text.kind, text.appointment), (Message.Kind.BOOKING_CONFIRMATION, appointment))
        self.assertIn("Estimate $", text.body)

    def test_a_new_customer_gets_the_confirmation_request_instead(self):
        self.booked(self.post())
        self.assertEqual([text.kind for text in texts()], [Message.Kind.CONFIRMATION_REQUEST])
