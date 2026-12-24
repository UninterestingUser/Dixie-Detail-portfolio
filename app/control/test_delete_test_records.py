"""delete_test_records with quote requests priced more than once
(decision 0187): the older quotes go too, whatever is still in use is kept
and named, photo files go only once everything is deleted, and the dry run
counts what the real run deletes. Every name and number is made up."""

import dataclasses
import io
import json
import os
from unittest import mock

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

from appointments import booking
from appointments.models import Appointment
from customers.models import Address, Customer
from pricebook.models import Quote
from publicapi import test_records
from publicapi.models import QuotePhoto, QuoteRequest
from publicapi.testing import eastern, open_day
from vehicles.models import Vehicle

from . import test_website_bookings as bookings

TEST_MOBILE, OTHER_TEST_MOBILE = "4235550198", "4235550199"


class DeleteTestRecordsTests(bookings.ControlTestCase):
    send, price, book_request = (getattr(bookings.QuoteRequestScreenTests, name) for name in ("send", "price", "book"))

    def priced_twice(self, mobile=TEST_MOBILE, photos=2):
        """A test quote request priced, then priced again, and both quotes."""
        with override_settings(TEST_PHONE_NUMBERS=[TEST_MOBILE, OTHER_TEST_MOBILE]):
            item = self.send(mobile=mobile, photos=photos)
        self.assertTrue(item.customer.is_test)
        quotes = []
        for amount in ("425.00", "450.00"):
            self.assertEqual(self.price(item, amount=amount).status_code, 302)
            item.refresh_from_db()
            quotes.append(item.quote)
        self.assertNotEqual(*quotes)
        self.assertEqual({quote.service_address.customer for quote in quotes}, {item.customer})
        return item, *quotes

    def run_command(self, *args):
        output = io.StringIO()
        with self.captureOnCommitCallbacks(execute=True):
            call_command("delete_test_records", *args, stdout=output)
        return output.getvalue()

    def counts(self, *args):
        return json.loads(self.run_command("--json", *args))

    def everything(self):
        """How many of each record there is, and the photo files."""
        models = (Customer, Address, Vehicle, Appointment, QuoteRequest, QuotePhoto, Quote)
        return ({model.__name__: model.objects.count() for model in models},
                {model.__name__: model.history.count() for model in (Customer, Address, Vehicle, Appointment)},
                sorted(os.listdir(self.photo_dir)))

    def delete_all(self, appointments=0):
        """The dry run changes nothing and counts what the real run deletes."""
        before = self.everything()
        dry = self.counts("--dry-run")
        self.assertEqual(self.everything(), before)
        done = self.counts()
        self.assertEqual(done, dry)
        self.assertEqual((done["customers"], done["appointments"], done["quote_requests"], done["photos"], done["quotes"], done["kept"]),
                         (1, appointments, 1, 2, 2, []))
        for model in (Quote, QuoteRequest, QuotePhoto, Appointment, Address, Customer):
            self.assertFalse(model.objects.exists(), model)
        for model in (Customer, Address, Vehicle, Appointment):
            self.assertFalse(model.history.exists(), f"{model} history")
        self.assertEqual(os.listdir(self.photo_dir), [])

    def test_priced_twice_and_left_open(self):
        self.priced_twice()
        self.delete_all()

    def test_priced_twice_then_declined(self):
        item, *_ = self.priced_twice()
        self.tailnet.post(reverse("quote-request-decline", args=[item.pk]), {"decline-reason": "Too far away."})
        item.refresh_from_db()
        self.assertEqual(item.status, QuoteRequest.Status.DECLINED)
        self.delete_all()

    def test_priced_twice_then_booked(self):
        item, *_ = self.priced_twice()
        self.book_request(item, eastern(open_day(4), 8))
        item.refresh_from_db()
        self.assertTrue(item.appointment.is_test)
        self.delete_all(appointments=1)

    def test_a_test_address_on_a_real_jobs_quote_is_kept_and_the_rest_goes(self):
        item, older, newer = self.priced_twice()
        kept, address = item.customer, item.service_address
        vehicle = Vehicle.objects.create(customer=kept, vehicle_class=self.vans)
        other, *_ = self.priced_twice(mobile=OTHER_TEST_MOBILE)
        job, _ = self.book()
        self.assertFalse(job.customer.is_test)
        Appointment.objects.filter(pk=job.pk).update(quote=older)
        row = Appointment.objects.filter(pk=job.pk).values()
        before, history, lines = row.get(), job.history.count(), list(job.lines.values())
        dry = self.counts("--dry-run")
        done = self.counts()
        self.assertEqual(done, dry)
        self.assertEqual((done["customers"], done["quote_requests"], done["quotes"]), (1, 2, 3))
        self.assertEqual(done["kept"], [f"customer {kept.pk}: still used by quote {older.pk}"])
        self.assertIn(f"Kept: customer {kept.pk}: still used by quote {older.pk}", self.run_command())
        # Kept whole: the vehicle goes back when the address can't go.
        self.assertEqual(set(kept.addresses.all()), {address})
        self.assertTrue(Vehicle.objects.filter(pk=vehicle.pk, customer=kept).exists())
        for record in (kept, address, vehicle):
            self.assertTrue(record.history.exists())
            self.assertFalse(record.history.filter(history_type="-").exists())
        self.assertFalse(Quote.objects.filter(pk=newer.pk).exists())
        self.assertFalse(Customer.objects.filter(pk=other.customer_id).exists())
        # The real job is as it was.
        self.assertEqual((row.get(), job.history.count(), list(job.lines.values())), (before, history, lines))
        self.assertEqual(Appointment.objects.get(pk=job.pk).quote, older)

    def test_a_crash_partway_leaves_every_record_and_photo_file(self):
        item, *_ = self.priced_twice()
        self.book_request(item, eastern(open_day(4), 8))
        before = self.everything()
        self.assertEqual(len(before[2]), 2)
        for place in ("delete_unused_quotes", "remove"):
            with self.subTest(place), mock.patch.object(booking, place, side_effect=RuntimeError("crash")):
                with self.assertRaisesMessage(RuntimeError, "crash"):
                    self.run_command()
            self.assertEqual(self.everything(), before)
        # Even at the very end, with everything deleted.
        with mock.patch.object(test_records, "delete_customer", side_effect=RuntimeError("crash")), self.assertRaises(RuntimeError):
            self.run_command()
        self.assertEqual(self.everything(), before)

    def test_photo_files_wait_for_the_commit(self):
        self.priced_twice()
        with self.captureOnCommitCallbacks() as callbacks:
            found = test_records.delete()
        self.assertEqual(dataclasses.asdict(found)["photos"], 2)
        self.assertFalse(QuotePhoto.objects.exists())
        self.assertEqual(len(os.listdir(self.photo_dir)), 2)
        for callback in callbacks:
            callback()
        self.assertEqual(os.listdir(self.photo_dir), [])
