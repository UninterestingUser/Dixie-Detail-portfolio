"""The placeholder formatters (decision 0143): one per placeholder, shared by
the send path, the Text wording preview and the two-part check; and a real
send of the sample job reads exactly as the preview. Every name, number
and address is made up."""

import datetime
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from appointments import day_of
from appointments.models import Appointment, AppointmentLine
from control.fixtures import JobsTestCase, local
from customers.models import Address, Consent, Customer
from staff.models import StaffMember
from vehicles.models import Vehicle

from . import outbox, placeholders, templates
from .models import Message
from .testing import FakeQuo


class TimeTests(SimpleTestCase):
    def test_eta_is_hour_and_minutes_rounded_up_to_5_with_no_am_pm(self):
        cases = {(8, 0, 0): "8:00", (8, 0, 1): "8:05", (8, 1, 0): "8:05", (8, 5, 0): "8:05", (8, 56, 0): "9:00",
                 (12, 2, 0): "12:05", (13, 3, 0): "1:05", (23, 58, 0): "12:00"}
        for (hour, minute, second), expected in cases.items():
            with self.subTest(time=(hour, minute, second)):
                moment = timezone.make_aware(datetime.datetime(2026, 12, 3, hour, minute, second))
                self.assertEqual(placeholders.eta(moment), expected)

    def test_time_keeps_am_and_pm(self):
        for hour, expected in ((8, "8:00 AM"), (12, "12:00 PM"), (13, "1:00 PM"), (0, "12:00 AM")):
            with self.subTest(hour=hour):
                self.assertEqual(placeholders.time(timezone.make_aware(datetime.datetime(2026, 12, 3, hour))), expected)

    def test_time_and_date_are_eastern_from_utc(self):
        moment = datetime.datetime(2026, 12, 3, 13, 0, tzinfo=datetime.timezone.utc)
        self.assertEqual((placeholders.time(moment), placeholders.date(moment)), ("8:00 AM", "Thursday, Dec 3"))

    def test_date_is_the_weekday_and_short_month(self):
        self.assertEqual(placeholders.date(timezone.make_aware(datetime.datetime(2026, 9, 30, 10))), "Wednesday, Sep 30")


class ValueTests(SimpleTestCase):
    def test_price_always_shows_cents(self):
        cases = {Decimal("250"): "$250.00", Decimal("1234.5"): "$1,234.50", Decimal("0.005"): "$0.01", 85: "$85.00"}
        for amount, expected in cases.items():
            with self.subTest(amount=amount):
                self.assertEqual(placeholders.price(amount), expected)

    def test_phone_however_it_is_written(self):
        for number in ("4233809120", "(423) 380-9120", "423-380-9120", "+1 423 380 9120"):
            with self.subTest(number=number):
                self.assertEqual(placeholders.phone(number), "(423) 380-9120")
        with self.assertRaises(ValueError):
            placeholders.phone("380-9120")

    def test_service_is_the_main_services_joined(self):
        self.assertEqual(placeholders.service(["Full Detail"]), "Full Detail")
        self.assertEqual(placeholders.service(["Full Detail", "1-Step Paint Correction"]), "Full Detail + 1-Step Paint Correction")
        self.assertEqual(placeholders.service(["Full Detail", "Full Detail"]), "Full Detail")
        self.assertEqual(placeholders.service([]), "detail")


class RecasingTests(SimpleTestCase):
    def test_a_name_all_lowercase_or_all_capitals_is_title_cased(self):
        cases = {"pat": "Pat", "PAT": "Pat", "mary-jane": "Mary-Jane", "o'brien": "O'Brien", "MCDONALD": "McDonald",
                 "  alexandra  ": "Alexandra", "": ""}
        for typed, expected in cases.items():
            with self.subTest(typed=typed):
                self.assertEqual(placeholders.customer_name(typed), expected)

    def test_a_name_in_mixed_case_is_left_exactly_as_entered(self):
        for typed in ("DeShawn", "McKenzie", "Pat", "deAndre", "JoAnn"):
            with self.subTest(typed=typed):
                self.assertEqual(placeholders.customer_name(typed), typed)

    def test_staff_name_is_the_first_word_recased_the_same_way(self):
        self.assertEqual(placeholders.staff_name("kris example"), "Kris")
        self.assertEqual(placeholders.staff_name("JORDAN"), "Jordan")
        self.assertEqual(placeholders.staff_name("DeShawn Example"), "DeShawn")
        self.assertEqual(placeholders.staff_name(""), "")

    def test_a_typed_street_keeps_short_words_in_their_usual_form(self):
        cases = {
            "100 sample rd": "100 Sample Rd",
            "100 SAMPLE RD": "100 Sample Rd",
            "250 n ocoee st": "250 N Ocoee St",
            "4500 OLD EXAMPLE HWY NE": "4500 Old Example Hwy NE",
            "12 1st ave": "12 1st Ave",
            "77 LAKE OF THE WOODS DR": "77 Lake of the Woods Dr",
            "po box 12": "PO Box 12",
            "3 o'neal ln": "3 O'Neal Ln",
            "5 us hwy 11": "5 US Hwy 11",
        }
        for typed, expected in cases.items():
            with self.subTest(typed=typed):
                self.assertEqual(placeholders.street(typed), expected)

    def test_a_typed_street_in_mixed_case_is_left_as_entered(self):
        self.assertEqual(placeholders.street("100 Sample rd"), "100 Sample rd")

    def test_a_street_from_google_is_never_recased(self):
        self.assertEqual(placeholders.street("100 SAMPLE RD", typed=False), "100 SAMPLE RD")

    def test_an_address_record_is_from_google_by_its_place(self):
        typed = Address(line1="100 sample rd")
        from_place = Address(line1="100 sample rd", google_place_id="an-invented-place-id")
        self.assertEqual(placeholders.address_street(typed), "100 Sample Rd")
        self.assertEqual(placeholders.address_street(from_place), "100 sample rd")
        self.assertEqual(placeholders.address_street(None), "the address on your booking")

    def test_catalog_make_and_model_are_never_recased(self):
        vehicle = Vehicle(year=2024, make="BMW", model="X5 xDrive40i")
        self.assertEqual(placeholders.vehicle_details([vehicle])["vehicle"], "2024 BMW X5 xDrive40i")


class ServiceOfAJobTests(JobsTestCase):
    def test_add_ons_never_count_and_two_main_services_are_joined(self):
        job = Appointment.objects.create(customer=self.customer, scheduled_start=local(datetime.date(2026, 12, 3), 8),
                                         status=Appointment.Status.BOOKED, source=Appointment.Source.OWNER)
        AppointmentLine.objects.create(appointment=job, position=0, kind="service", description="Full Detail", amount=Decimal("250"))
        AppointmentLine.objects.create(appointment=job, position=1, kind="add_on", description="Carpet Extraction", amount=Decimal("40"))
        self.assertEqual(templates.service_name(job), "Full Detail")
        AppointmentLine.objects.create(appointment=job, position=2, kind="service", description="1-Step Paint Correction", amount=Decimal("300"))
        self.assertEqual(templates.service_name(job), "Full Detail + 1-Step Paint Correction")


class SampleTests(SimpleTestCase):
    def test_the_sample_is_made_by_the_formatters_with_realistic_worst_cases(self):
        shown = templates.sample()
        self.assertEqual(shown["service"], templates.longest_main_service())
        self.assertEqual(len(shown["service"]), len("2-Step Paint Correction"))
        self.assertEqual((shown["date"], shown["time"], shown["eta"]), ("Wednesday, Sep 30", "10:30 AM", "10:35"))
        self.assertEqual((shown["price"], shown["phone"]), ("$1,234.56", "(423) 380-9120"))
        self.assertEqual(shown["vehicle"], "2024 Mercedes-Benz Sprinter 2500 High Roof")
        self.assertGreaterEqual(len(shown["street"]), 35)
        # The short pay link on the business's own domain (decision 0144).
        self.assertRegex(shown["payment_link"], r"^https://api\.dixiedetail\.com/pay/[23456789ABCDEFGHJKMNPQRSTVWXYZ]{8}$")
        self.assertRegex(shown["receipt"], r"^https://api\.dixiedetail\.com/receipt/[23456789ABCDEFGHJKMNPQRSTVWXYZ]{8}$")
        self.assertEqual((shown["method"], shown["tip"]), ("Cash App, PayPal and card", "including a $123.45 tip"))


@override_settings(TEXTS_MODE="live", TEXTS_QUIET_START="00:00", TEXTS_QUIET_END="00:00")
class PreviewMatchesSendTests(JobsTestCase):
    """The sample job, booked for real and sent through a fake Quo, reads
    exactly as the Text wording preview."""

    def setUp(self):
        super().setUp()
        self.fake = FakeQuo()
        patch = self.fake.patch()
        patch.start()
        self.addCleanup(patch.stop)
        # The estimate is the sample's total: no sales tax on the made-up address.
        patch = mock.patch("billing.tax.tax_line_for_appointment", return_value=None)
        patch.start()
        self.addCleanup(patch.stop)
        start = templates.local_moment(templates.SAMPLE_START)
        self.before = start - datetime.timedelta(days=3)
        customer = Customer.objects.create(first_name=templates.SAMPLE_CUSTOMER, last_name="Example", mobile="4235550177")
        Consent.objects.create(customer=customer, kind=Consent.Kind.APPOINTMENT, granted=True, phone=customer.mobile,
                               source=Consent.Source.PHONE)
        address = Address.objects.create(customer=customer, line1=templates.SAMPLE_STREET, city="Calhoun", state="TN", zip_code="37309")
        year, make, model = templates.SAMPLE_VEHICLE
        vehicle = Vehicle.objects.create(customer=customer, year=year, make=make, model=model, vehicle_class=self.crossover)
        self.job = Appointment.objects.create(
            customer=customer, vehicle=vehicle, service_address=address, scheduled_start=start, drive_minutes=0,
            status=Appointment.Status.BOOKED, source=Appointment.Source.OWNER,
        )
        AppointmentLine.objects.create(appointment=self.job, kind="service", description=templates.longest_main_service(),
                                       amount=templates.SAMPLE_TOTAL)

    def sent_text(self, message, at):
        with mock.patch("django.utils.timezone.now", return_value=at):
            outbox.send_due(at)
        message.refresh_from_db()
        self.assertEqual(message.status, Message.Status.SENT, message.reason)
        return self.fake.sent[-1]["text"]

    def test_the_booking_texts(self):
        for key in ("booking_confirmation", "change_notice"):
            with self.subTest(key=key):
                with mock.patch("django.utils.timezone.now", return_value=self.before):
                    message = outbox.queue(key, customer=self.job.customer, appointment=self.job, trigger=Message.Trigger.STAFF)
                self.assertEqual(self.sent_text(message, self.before), templates.preview(key, templates.get(key).text))

    def test_the_confirmation_request(self):
        Appointment.objects.filter(pk=self.job.pk).update(
            confirmation=Appointment.Confirmation.UNCONFIRMED, unconfirmed_reason=Appointment.UnconfirmedReason.TEXT_REPLY)
        self.job.refresh_from_db()
        key = "confirmation_request"
        with mock.patch("django.utils.timezone.now", return_value=self.before):
            message = outbox.queue(key, customer=self.job.customer, appointment=self.job, trigger=Message.Trigger.CUSTOMER)
        self.assertEqual(self.sent_text(message, self.before), templates.preview(key, templates.get(key).text))

    def test_on_my_way(self):
        user = get_user_model().objects.create_user("jordan", password="an-invented-password-1")
        StaffMember.objects.create(name=f"{templates.SAMPLE_STAFF} Example", role=StaffMember.Role.OWNER, user=user)
        tapped = templates.local_moment(templates.SAMPLE_ETA)
        message, _ = day_of.on_my_way(self.job, user, now=tapped)
        self.assertEqual(self.sent_text(message, tapped), templates.preview("on_my_way", templates.get("on_my_way").text))
