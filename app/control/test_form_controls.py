"""The form controls and wording shared across the control app's screens:
the condition and crew lists, phone fields, the customer step after picking
a time, the year, make and model dropdowns, and the Scheduling settings
wording. The phone field's as-you-type formatting is tested in node
(tools/test-app-js.mjs)."""

import re

from django.urls import reverse

from appointments import booking
from appointments.models import Appointment
from customers.models import Customer
from scheduling.models import SchedulingSettings
from vehicles.models import Vehicle

from .fixtures import local, open_day
from .forms import CustomerForm, PhoneInput
from .test_availability import AvailabilityTestCase


def select(page, name):
    """The <select> named name, as text."""
    html = page.content.decode() if hasattr(page, "content") else page
    return re.search(rf'<select name="{name}"[^>]*>.*?</select>', html, re.S).group(0)


def options(page, name):
    """The (value, text, selected) of each option of the <select> named name."""
    return [
        (value, text.strip(), bool(selected))
        for value, selected, text in re.findall(r'<option(?: value="([^"]*)")?([^>]*selected)?[^>]*>([^<]*)</option>', select(page, name))
    ]


LEVELS = [("1", "1: regular price"), ("2", "2: 10% surcharge"), ("3", "3: price manually")]


class FormTestCase(AvailabilityTestCase):
    def book(self, condition_level=1, crew_size=None):
        inputs = booking.JobInputs(self.full_detail, self.crossover, self.two_rows, condition_level, crew_size=crew_size)
        return booking.book(self.customer, self.vehicle, local(open_day(7)), inputs, address=self.address)


class ConditionTests(FormTestCase):
    def assert_levels(self, page):
        found = options(page, "condition_level")
        self.assertEqual([(value, text) for value, text, _ in found], LEVELS)
        self.assertEqual([value for value, _, selected in found if selected], ["1"])
        self.assertNotContains(page, "Pick the condition")

    def test_check_availability_preselects_level_1_with_no_blank_choice(self):
        self.assert_levels(self.search(condition_level=None))

    def test_the_quick_price_check_preselects_level_1_and_prices_it(self):
        page = self.client.get(reverse("price"), {"year": 2019, "make": "Toyota", "model": "RAV4", "service": self.full_detail.pk})
        self.assert_levels(page)
        self.assertContains(page, "Price before tax")

    def test_the_booking_screen_preselects_level_1(self):
        self.assert_levels(self.client.get(reverse("appointment-new", args=[self.customer.pk])))

    def test_the_job_screen_shows_the_jobs_own_level(self):
        appointment = self.book(condition_level=2)
        found = options(self.client.get(reverse("appointment-edit", args=[appointment.pk])), "condition_level")
        self.assertEqual([(value, text) for value, text, _ in found], LEVELS)
        self.assertEqual([value for value, _, selected in found if selected], ["2"])

    def test_only_a_service_that_takes_a_condition_shows_it(self):
        exterior = self.full_detail.__class__.objects.get(name="Exterior Only")
        self.assertNotContains(self.search(service=exterior.pk, condition_level=None), 'name="condition_level"')


class CrewTests(FormTestCase):
    def test_check_availability_lists_people_with_the_services_default_picked(self):
        for service, default in ((self.full_detail, "1"), (self.monthly, "2")):
            with self.subTest(service=service.name):
                self.assertEqual(service.default_crew_size, int(default))
                found = options(self.search(service=service.pk), "crew_size")
                self.assertEqual([(value, text) for value, text, _ in found], [("1", "1 person"), ("2", "2 people")])
                self.assertEqual([value for value, _, selected in found if selected], [default])
                self.assertNotContains(self.search(service=service.pk), "The service's default")

    def test_picking_another_service_leaves_the_crew_out_so_its_default_is_picked(self):
        # app.js leaves a crew list marked to follow the service out of the
        # request when the service changes (tools/test-app-js.mjs).
        self.assertIn('data-follows-service', select(self.search(), "crew_size"))
        found = options(self.search(service=self.monthly.pk), "crew_size")
        self.assertEqual([value for value, _, selected in found if selected], ["2"])

    def test_a_picked_crew_stays_picked(self):
        found = options(self.search(crew_size=2), "crew_size")
        self.assertEqual([value for value, _, selected in found if selected], ["2"])

    def test_the_booking_screen_has_no_default_choice_and_each_service_names_its_crew(self):
        page = self.client.get(reverse("appointment-new", args=[self.customer.pk]))
        self.assertEqual([(value, text) for value, text, _ in options(page, "crew_size")], [("1", "1 person"), ("2", "2 people")])
        self.assertNotContains(page, "The service's default")
        services = select(page, "service")
        self.assertRegex(services, rf'<option value="{self.monthly.pk}" data-default-crew="2"')
        self.assertRegex(services, rf'<option value="{self.full_detail.pk}" data-default-crew="1"')

    def test_a_booking_from_check_availability_preselects_the_services_crew(self):
        page = self.client.get(reverse("appointment-new", args=[self.customer.pk]), {"service": self.monthly.pk})
        self.assertEqual([value for value, _, selected in options(page, "crew_size") if selected], ["2"])
        page = self.client.get(reverse("appointment-new", args=[self.customer.pk]), {"service": self.monthly.pk, "crew_size": 1})
        self.assertEqual([value for value, _, selected in options(page, "crew_size") if selected], ["1"])

    def test_the_job_screen_shows_the_jobs_own_crew(self):
        appointment = self.book(crew_size=2)
        found = options(self.client.get(reverse("appointment-edit", args=[appointment.pk])), "crew_size")
        self.assertEqual([value for value, _, selected in found if selected], ["2"])

    def test_booking_without_a_crew_uses_the_services_default(self):
        day = open_day(9)
        data = self.booking_data(day, service=self.monthly.pk, condition_level="", crew_size="")
        response = self.client.post(reverse("appointment-new", args=[self.customer.pk]), data)
        self.assertEqual(response.status_code, 302, response.content.decode()[-3000:])
        self.assertEqual(Appointment.objects.filter(customer=self.customer).latest("pk").crew_size, 2)


class PhoneTests(AvailabilityTestCase):
    def test_a_phone_field_formats_as_you_type(self):
        page = self.client.get(reverse("customer-new"))
        self.assertRegex(page.content.decode(), r'<input type="tel" name="mobile"[^>]*data-phone[^>]*>')
        self.assertNotContains(page, "Any format")
        sell = self.client.get(reverse("gift-card-sell"))
        self.assertRegex(sell.content.decode(), r'<input type="tel" name="mobile"[^>]*data-phone[^>]*>')

    def test_a_stored_number_shows_formatted(self):
        page = self.client.get(reverse("customer-edit", args=[self.customer.pk]))
        self.assertContains(page, 'value="(423) 555-0101"')
        self.assertEqual(PhoneInput().format_value("4235550142"), "(423) 555-0142")
        self.assertEqual(PhoneInput().format_value("(423) 555-01"), "(423) 555-01")

    def test_the_formatted_number_is_stored_as_10_digits(self):
        for typed in ("(423) 555-0142", "423-555-0142", "+1 423 555 0142"):
            with self.subTest(typed=typed):
                form = CustomerForm({"first_name": "Lee", "last_name": "Sample", "mobile": typed, "source": "other"})
                form.is_valid()
                self.assertEqual(form.cleaned_data["mobile"], "4235550142")
        self.client.post(reverse("customer-new"), {"first_name": "Lee", "last_name": "Sample", "mobile": "(423) 555-0142", "source": "other"})
        self.assertEqual(Customer.objects.get(first_name="Lee").mobile, "4235550142")


class CustomerStepTests(AvailabilityTestCase):
    def test_after_picking_a_time_select_customer_like_the_customers_tab(self):
        url = f"{reverse('availability-book')}?service={self.full_detail.pk}&vehicle_class={self.crossover.pk}&date={open_day(7).isoformat()}&time=08:00"
        page = self.client.get(url)
        self.assertContains(page, "<h1>Select customer</h1>", html=True)
        self.assertContains(page, "Select an existing customer or add a new one.")
        self.assertContains(page, '<div class="search-page">')
        self.assertRegex(page.content.decode(), r'<form class="search-bar"[^>]*>\s*<label for="customer-search">Name or phone number</label>\s*<input type="search" id="customer-search"')
        self.assertContains(page, 'class="actions single bottom-action"')
        self.assertNotContains(page, "Who is it for?")


class VehiclePickerTests(AvailabilityTestCase):
    def shared(self, page, prefix="id_"):
        html = page.content.decode()
        for name in ("year", "make", "model"):
            self.assertRegex(html, rf'<select name="{name}" id="{prefix}{name}"')

    def test_every_vehicle_search_uses_the_same_dropdowns(self):
        rav4 = {"year": 2019, "make": "Toyota", "model": "RAV4"}
        self.shared(self.client.get(reverse("check-availability"), rav4))
        self.shared(self.client.get(reverse("price"), rav4))
        self.shared(self.client.get(reverse("price")), prefix="catalog-")
        self.shared(self.client.get(reverse("catalog"), rav4))
        self.shared(self.client.get(reverse("vehicle-new", args=[self.customer.pk])))
        self.shared(self.client.get(reverse("vehicle-edit", args=[self.vehicle.pk])))

    def test_each_list_is_filtered_by_the_one_before(self):
        page = self.client.get(reverse("vehicle-picker"))
        self.assertRegex(select(page, "make"), r"disabled")
        page = self.client.get(reverse("vehicle-picker"), {"year": 2019})
        self.assertIn("<option>Toyota</option>", select(page, "make"))
        self.assertRegex(select(page, "model"), r"disabled")
        page = self.client.get(reverse("vehicle-picker"), {"year": 2019, "make": "Toyota"})
        self.assertIn("<option>RAV4</option>", select(page, "model"))
        self.assertIn("<option>Highlander</option>", select(page, "model"))
        # A new year clears a make it doesn't have, and the model with it.
        page = self.client.get(reverse("vehicle-picker"), {"year": 2010, "make": "Toyota", "model": "RAV4"})
        self.assertNotIn("selected", select(page, "make") + select(page, "model"))

    def test_a_customers_vehicle_saves_from_the_lists(self):
        self.client.post(reverse("vehicle-new", args=[self.customer.pk]),
                         {"year": "2019", "make": "Toyota", "model": "Highlander", "color": "white", "active": "on"})
        self.assertTrue(Vehicle.objects.filter(customer=self.customer, model="Highlander", year=2019).exists())

    def test_a_vehicle_the_catalog_doesnt_have_is_typed(self):
        old = Vehicle.objects.create(customer=self.customer, year=1979, make="Ford", model="Bronco")
        page = self.client.get(reverse("vehicle-edit", args=[old.pk]))
        self.assertContains(page, '<input id="id_year" name="year" value="1979"')
        self.assertContains(page, "Pick from the lists instead")
        typed = self.client.get(reverse("vehicle-picker"), {"can_type": 1, "typed": 1, "year": 2019, "make": "Toyota"})
        self.assertContains(typed, '<input id="id_make" name="make" value="Toyota"')
        listed = self.client.get(reverse("vehicle-new", args=[self.customer.pk]))
        self.assertContains(listed, "Not in the list? Type the year, make and model")


class SchedulingWordingTests(AvailabilityTestCase):
    def test_the_settings_screen_says_it_plainly(self):
        page = self.client.get(reverse("scheduling-settings"))
        for text in (
            "Changes apply to future bookings. Existing jobs remain unchanged. If any changes affect existing jobs, "
            "you will be prompted to keep or reschedule each.",
            "Total setup time", "Total breakdown time", "Total time on site is rounded to the increment selected.",
            "<legend>Job buffer window</legend>", "Minimum buffer between jobs",
            "The minimum time, in minutes, between one job&#x27;s scheduled end and the next job&#x27;s scheduled start. "
            "Drive time determines the buffer between jobs, but is never less than the value set here.",
        ):
            with self.subTest(text=text[:30]):
                self.assertContains(page, text)
        self.assertContains(page, "Minutes, divided by the number of people on the job.", count=2)
        self.assertContains(page, "Round time on site to")
        for old in ("Gap between jobs", "Least gap", "minutes for one person"):
            self.assertNotContains(page, old)
        self.assertTrue(SchedulingSettings.get())
