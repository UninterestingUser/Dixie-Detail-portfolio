"""Every path that saves a customer, second contact, address or vehicle
marks the customer for the Quo contacts sync (decision 0174), through the
PostgreSQL triggers: the control app's screens, a website booking, quiet
matching, each Customer matches choice, the importer, a bulk update and a
delete. A change to nothing a contact shows marks nothing. Every name,
number and address is made up."""

from django.urls import reverse

from appointments.models import MatchFlag
from control.fixtures import NEW_ADDRESS, NEW_VEHICLE
from control.test_locations import LocationScreensTestCase
from customers import matching
from customers.models import Address, Customer, SecondContact
from geo.fixtures import FakeServices
from importer.tests import ImportTestCase
from publicapi.testing import ApiTestCase, eastern, open_day
from vehicles.models import Vehicle

from .models import ContactChange

HX = {"HX-Request": "true"}


class Marks:
    def clear(self):
        ContactChange.objects.all().delete()

    def assertMarked(self, *customers):
        marked = set(ContactChange.objects.values_list("customer_id", flat=True))
        for customer in customers:
            self.assertIn(customer.pk if hasattr(customer, "pk") else customer, marked)

    def assertNothingMarked(self):
        self.assertFalse(ContactChange.objects.exists())


class ScreenPaths(Marks, LocationScreensTestCase):
    def test_adding_and_editing_a_customer(self):
        self.clear()
        self.client.post(reverse("customer-new"), {"first_name": "Robin", "last_name": "Sample", "mobile": "423-555-0150", **NEW_ADDRESS, **NEW_VEHICLE})
        self.assertMarked(Customer.objects.get(first_name="Robin"))
        self.clear()
        self.client.post(reverse("customer-edit", args=[self.customer.pk]),
                         {"first_name": "Pat", "last_name": "Example", "company": "Example Farms", "mobile": "4235550101"})
        self.assertMarked(self.customer)

    def test_a_change_no_contact_shows_marks_nothing(self):
        self.clear()
        self.client.post(reverse("customer-edit", args=[self.customer.pk]),
                         {"first_name": "Pat", "last_name": "Example", "mobile": "4235550101", "notes": "Made-up note."})
        self.assertNothingMarked()
        Address.objects.filter(pk=self.address.pk).update(notes="Made-up note.")
        Vehicle.objects.filter(pk=self.vehicle.pk).update(notes="Made-up note.")
        self.assertNothingMarked()

    def test_adding_and_editing_an_address(self):
        fake = FakeServices(census={"100 Example St NW": "census_cleveland.json"})
        self.clear()
        with fake.patch():
            self.client.post(reverse("address-new", args=[self.customer.pk]), self.address_data())
        self.assertTrue(self.customer.addresses.filter(line1="100 Example St NW").exists())
        self.assertMarked(self.customer)
        self.clear()
        address = self.customer.addresses.get(line1="100 Example St NW")
        with fake.patch():
            self.client.post(reverse("address-edit", args=[address.pk]), self.address_data(line2="Apt 2"))
        self.assertMarked(self.customer)

    def test_the_current_switches(self):
        self.clear()
        self.client.post(reverse("address-active", args=[self.address.pk]), {}, headers=HX)
        self.assertMarked(self.customer)
        self.clear()
        self.client.post(reverse("vehicle-active", args=[self.vehicle.pk]), {}, headers=HX)
        self.assertMarked(self.customer)

    def test_adding_and_editing_a_vehicle(self):
        self.clear()
        self.client.post(reverse("vehicle-new", args=[self.customer.pk]),
                         {"year": "2019", "make": "Toyota", "model": "Highlander", "color": "white", "active": "on"})
        self.assertTrue(self.customer.vehicles.filter(model="Highlander").exists())
        self.assertMarked(self.customer)
        self.clear()
        vehicle = self.customer.vehicles.get(model="Highlander")
        vehicle.color = "gray"
        vehicle.save()
        self.assertMarked(self.customer)

    def test_the_keep_out_switch(self):
        self.clear()
        self.client.post(reverse("customer-keep-out-of-quo", args=[self.customer.pk]), {"keep_out_of_quo": "on"})
        self.assertMarked(self.customer)

    def test_second_contacts_bulk_updates_moves_and_deletes(self):
        other = Customer.objects.create(first_name="Jo", mobile="4235550120")
        self.clear()
        contact = SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="4235550111")
        self.assertMarked(self.customer)
        self.clear()
        SecondContact.objects.filter(pk=contact.pk).update(relationship="Spouse")
        self.assertMarked(self.customer)
        self.clear()
        SecondContact.objects.filter(pk=contact.pk).update(customer=other)
        self.assertMarked(self.customer, other)
        self.clear()
        contact.refresh_from_db()
        contact.delete()
        self.assertMarked(other)
        self.clear()
        Vehicle.objects.filter(pk=self.vehicle.pk).update(customer=other)
        self.assertMarked(self.customer, other)
        self.clear()
        Customer.objects.filter(pk=other.pk).update(email="jo@example.com")
        self.assertMarked(other)

    def test_deleting_a_customer(self):
        customer = Customer.objects.create(first_name="Gone", mobile="4235550140")
        Address.objects.create(customer=customer, line1="1 Made Up Rd", city="Calhoun", state="TN", zip_code="37309")
        self.clear()
        customer_id = customer.pk
        customer.delete()
        self.assertMarked(customer_id)


class MatchingPaths(Marks, ApiTestCase):
    def setUp(self):
        super().setUp()
        self.place_token = self.place()["place"]

    def book(self, **changes):
        quote = self.quote(place=self.place_token, **changes.pop("quote", {}))
        response = self.client.post_json("bookings", self.booking_body(quote, eastern(open_day(3), 8), **changes))
        self.assertEqual(response.status_code, 201, response.content)
        from appointments.models import Appointment

        return Appointment.objects.get(reference=response.json()["reference"])

    def returning(self):
        customer = Customer.objects.create(first_name="Jordan", last_name="Sample", mobile="4235550142")
        Address.objects.create(customer=customer, line1="9 Other Rd", city="Calhoun", state="TN", zip_code="37309")
        Vehicle.objects.create(customer=customer, year=2015, make="Honda", model="Accord", vehicle_class=self.medium)
        return customer

    def test_a_website_booking_from_a_new_customer(self):
        self.clear()
        job = self.book()
        self.assertMarked(job.customer)

    def test_quiet_matching_and_each_customer_matches_choice(self):
        customer = self.returning()
        self.clear()
        job = self.book(first_name="Jordy")
        self.assertEqual(job.customer, customer)
        self.assertMarked(customer)
        flags = {flag.field: flag for flag in job.match_flags.all()}
        self.clear()
        matching.resolve(flags[MatchFlag.Field.ADDRESS], MatchFlag.Resolution.UPDATE_RECORD, None)
        self.assertMarked(customer)
        self.clear()
        matching.resolve(flags[MatchFlag.Field.VEHICLE], MatchFlag.Resolution.KEEP_RECORD, None)
        self.assertMarked(customer)
        self.clear()
        matching.resolve(flags[MatchFlag.Field.NAME], MatchFlag.Resolution.ADD_ALONGSIDE, None)
        self.assertTrue(customer.second_contacts.exists())
        self.assertMarked(customer)

    def test_moving_a_booking_to_a_new_customer(self):
        customer = self.returning()
        job = self.book(first_name="Jordy")
        self.clear()
        new = matching.move_to_new_customer(job, None)
        self.assertMarked(customer, new)

    def test_a_request_released_on_booking(self):
        customer = self.returning()
        given = matching.Given("Jordan", "Sample", "4235550142", None,
                               {"year": 2020, "make": "Mazda", "model": "CX-5", "vehicle_class": self.medium}, False)
        intake = matching.take_in(given, hold=True)
        self.assertFalse(intake.vehicle.active)
        job = self.book()
        self.clear()
        matching.release(job, {**intake.as_json(), "flags": []})
        self.assertMarked(customer)


class ImporterPaths(Marks, ImportTestCase):
    def test_the_importer(self):
        self.run_import("--apply")
        marked = set(ContactChange.objects.values_list("customer_id", flat=True))
        self.assertTrue(Customer.objects.exists())
        self.assertEqual(marked, set(Customer.objects.values_list("pk", flat=True)))
        # A re-run that changes a customer marks them again.
        self.clear()
        Customer.objects.filter(baserow_id=1).update(last_name="Changed")
        self.clear()
        self.run_import("--apply")
        self.assertMarked(Customer.objects.get(baserow_id=1))
