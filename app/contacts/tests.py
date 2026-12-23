"""Customer contacts in Quo (decision 0174): what each contact holds, the
push and its retries, a lost create answer, a contact deleted in Quo, both
delete paths, the owner's choices on a match, records sharing a number,
test records, the setting off, nothing unmanaged touched, the control app's
screens, the dry run and the probe, and no personal details in the logs.
Every name, number, email and address is made up."""

import datetime
import io
import logging
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from control import action_items
from control.fixtures import JobsTestCase
from customers.models import Address, Customer, SecondContact
from vehicles.models import Vehicle

from . import content, quo_target, status, sync
from .models import ContactChange, QuoContact, QuoMatch, SyncState
from .testing import FakeContacts

ON = override_settings(QUO_CONTACTS_SYNC="on")
TAILNET_HOST = "dixie-detail.example-tailnet.ts.net"


class ContactsTestCase(JobsTestCase):
    def setUp(self):
        super().setUp()
        self.fake = FakeContacts()
        patch = self.fake.patch()
        patch.start()
        self.addCleanup(patch.stop)
        self.customer.refresh_from_db()

    def run_sync(self, at=None, passes=6):
        """Worker passes until nothing is left to do."""
        at = at or timezone.now()
        reports = []
        for _ in range(passes):
            report = sync.run_pass(at)
            reports.append(report)
            if report is None or not (report.anything or ContactChange.objects.exists()):
                break
        return reports

    def row(self, key=None):
        return QuoContact.objects.get(key=key or content.customer_key(self.customer.pk))

    def quo_contact(self, key=None):
        return self.fake.of(key or content.customer_key(self.customer.pk))


class ContentTests(ContactsTestCase):
    def setUp(self):
        super().setUp()
        self.customer.company, self.customer.email = "Example Farms", "pat@example.com"
        self.customer.save()
        Vehicle.objects.create(customer=self.customer, year=2015, make="Honda", model="Accord")
        Vehicle.objects.create(customer=self.customer, year=2001, make="Ford", model="Ranger", active=False)
        Address.objects.create(customer=self.customer, line1="9 Old Mill Ln", city="Calhoun", state="TN", zip_code="37309", active=False)
        Address.objects.create(customer=self.customer, line1="22 Pine St", line2="Apt 4", city="Athens", state="TN", zip_code="37303")

    def test_a_customers_contact(self):
        contact = content.contacts_of(self.customer)[0]
        self.assertEqual((contact.key, contact.first_name, contact.last_name, contact.company, contact.phone, contact.email),
                         (f"customer:{self.customer.pk}", "Pat", "Example", "Example Farms", "4235550101", "pat@example.com"))
        self.assertEqual(contact.addresses, ["100 Sample Rd, Calhoun, TN 37309", "22 Pine St, Apt 4, Athens, TN 37303"])
        self.assertEqual(contact.vehicles_text, "2019 Toyota RAV4, blue; 2015 Honda Accord")
        self.assertEqual(contact.role, "")
        values = quo_target.values(contact)
        self.assertEqual(values["phone"], [("phone-number", "Mobile", "+14235550101")])
        self.assertEqual(values["email"], [("email", "Email", "pat@example.com")])
        self.assertEqual(values["address"][0], ("address", "Address", "100 Sample Rd, Calhoun, TN 37309"))
        self.assertEqual(values["vehicles"], [("string", "Vehicles", "2019 Toyota RAV4, blue; 2015 Honda Accord")])
        body = quo_target.fields(contact)
        self.assertEqual(body["source"], "dixie-detail")
        self.assertEqual(body["externalId"], f"customer:{self.customer.pk}")
        self.assertNotIn("role", body)

    def test_a_second_contacts_contact(self):
        spouse = SecondContact.objects.create(customer=self.customer, name="Mary Ann Example", phone="4235550111", relationship="Spouse")
        other = SecondContact.objects.create(customer=self.customer, name="Lee", phone="4235550112")
        found = {contact.key: contact for contact in content.contacts_of(self.customer)}
        mary = found[f"second-contact:{spouse.pk}"]
        self.assertEqual((mary.first_name, mary.last_name, mary.role, mary.company, mary.phone, mary.email),
                         ("Mary Ann", "Example", "Spouse of Pat Example", "Example Farms", "4235550111", ""))
        self.assertEqual(mary.addresses, found[f"customer:{self.customer.pk}"].addresses)
        self.assertEqual(mary.vehicles, found[f"customer:{self.customer.pk}"].vehicles)
        lee = found[f"second-contact:{other.pk}"]
        self.assertEqual((lee.first_name, lee.last_name, lee.role), ("Lee", "", "Second contact for Pat Example"))
        self.assertEqual(quo_target.fields(lee)["role"], "Second contact for Pat Example")
        self.assertEqual(quo_target.values(lee)["email"], [])

    def test_no_number_means_no_contact(self):
        self.customer.mobile = ""
        self.customer.save()
        SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="")
        self.assertEqual(content.contacts_of(self.customer), [])
        self.assertEqual(len(content.sort(self.customer).no_number), 2)

    def test_the_source_url_is_the_customer_page_on_the_tailnet(self):
        with override_settings(ALLOWED_HOSTS=["api.example.com", TAILNET_HOST, "localhost"]):
            url = content.contacts_of(self.customer)[0].source_url
        self.assertEqual(url, f"https://{TAILNET_HOST}/customers/{self.customer.pk}/")
        with override_settings(ALLOWED_HOSTS=["localhost"]):
            self.assertEqual(content.contacts_of(self.customer)[0].source_url, "")

    def test_a_source_url_of_200_characters_is_sent_and_a_longer_one_left_out_with_the_reason(self):
        path = f"/customers/{self.customer.pk}/"
        room = 200 - len("https://") - len(".ts.net") - len(path)
        with override_settings(ALLOWED_HOSTS=["a" * room + ".ts.net"]):
            contact = content.contacts_of(self.customer)[0]
        self.assertEqual(len(contact.source_url), 200)
        self.assertEqual(contact.left_out, [])
        self.assertEqual(quo_target.fields(contact)["sourceUrl"], contact.source_url)
        with override_settings(ALLOWED_HOSTS=["a" * (room + 1) + ".ts.net"]):
            contact = content.contacts_of(self.customer)[0]
        self.assertEqual(contact.source_url, "")
        self.assertIsNone(quo_target.fields(contact)["sourceUrl"])
        self.assertEqual(contact.left_out, ["The link to the control app page is 201 characters; Quo takes at most 200, so it is left out."])

    def test_a_test_record_has_no_contact(self):
        self.customer.is_test = True
        self.customer.save()
        self.assertEqual(content.contacts_of(self.customer), [])


@ON
class PushTests(ContactsTestCase):
    def test_a_customer_is_created_with_every_field(self):
        self.customer.email = "pat@example.com"
        self.customer.save()
        self.run_sync()
        made = self.quo_contact()
        self.assertEqual((made["firstName"], made["lastName"], made["source"]), ("Pat", "Example", "dixie-detail"))
        self.assertEqual(self.fake.value(made, "Mobile"), ["+14235550101"])
        self.assertEqual(self.fake.value(made, "Email"), ["pat@example.com"])
        self.assertEqual(self.fake.value(made, "Vehicles"), ["2019 Toyota RAV4, blue"])
        self.assertEqual(self.fake.value(made, "Address"), ["100 Sample Rd, Calhoun, TN 37309"])
        row = self.row()
        self.assertEqual((row.status, row.quo_id), (QuoContact.Status.IN_QUO, made["id"]))
        self.assertEqual(row.sent_hash, content.contacts_of(self.customer)[0].fingerprint())

    def test_an_address_always_goes_as_type_address_on_one_line(self):
        Address.objects.create(customer=self.customer, line1="22 Pine St", line2="Apt 4", city="Athens", state="TN", zip_code="37303")
        self.run_sync()
        self.assertEqual([(prop["type"], prop["value"]) for prop in self.fake.props(self.quo_contact(), "Address")],
                         [("address", "100 Sample Rd, Calhoun, TN 37309"), ("address", "22 Pine St, Apt 4, Athens, TN 37303")])
        sent = [call[3] for call in self.fake.made("POST", "/contacts/") if call[3]["name"] == "Address"]
        self.assertTrue(sent and all(body["type"] == "address" and isinstance(body["value"], str) for body in sent))

    def test_a_change_updates_only_what_changed(self):
        self.run_sync()
        before = len(self.fake.calls)
        self.vehicle.color = "silver"
        self.vehicle.save()
        self.run_sync()
        calls = [call[:2] for call in self.fake.calls[before:]]
        self.assertIn(("PATCH", f"/contacts/{self.row().quo_id}"), calls)
        patched = [call for call in self.fake.calls[before:] if "/properties/" in call[1]]
        self.assertEqual(len(patched), 1)
        self.assertEqual(self.fake.value(self.quo_contact(), "Vehicles"), ["2019 Toyota RAV4, silver"])
        # Nothing about the number changed, so Quo wasn't searched again.
        self.assertFalse(self.fake.made("GET", "/contacts/search")[1:])

    def test_a_retired_vehicle_and_a_previous_address_leave_the_contact(self):
        self.run_sync()
        self.vehicle.active = False
        self.vehicle.save()
        self.address.active = False
        self.address.save()
        self.run_sync()
        self.assertEqual(self.fake.value(self.quo_contact(), "Vehicles"), [])
        self.assertEqual(self.fake.value(self.quo_contact(), "Address"), [])

    def test_an_unrelated_change_sends_nothing(self):
        self.run_sync()
        before = len(self.fake.calls)
        self.customer.notes = "Gate code is made up."
        self.customer.save()
        self.run_sync()
        self.assertEqual(len(self.fake.calls), before)

    def test_second_contacts_are_their_own_contacts(self):
        spouse = SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="4235550111", relationship="Spouse")
        self.run_sync()
        made = self.quo_contact(f"second-contact:{spouse.pk}")
        self.assertEqual((made["firstName"], made["lastName"], made["role"]), ("Sam", "Example", "Spouse of Pat Example"))
        self.assertEqual(self.fake.value(made, "Mobile"), ["+14235550111"])
        self.assertEqual(self.fake.value(made, "Email"), [])
        self.assertEqual(len(self.fake.contacts), 2)

    def test_a_failure_is_tried_again_with_backoff(self):
        self.fake.fail("POST", "/contacts", "lost")
        now = timezone.now()
        sync.run_pass(now)
        row = self.row()
        self.assertEqual((row.status, row.attempts), (QuoContact.Status.FAILED, 1))
        self.assertEqual(row.last_error, "No answer from Quo: TimeoutError")
        self.assertEqual(row.next_try_at, now + datetime.timedelta(seconds=60))
        sync.run_pass(now + datetime.timedelta(seconds=30))
        self.assertEqual(self.row().status, QuoContact.Status.FAILED)
        self.fake.fail("POST", "/contacts", "lost")
        sync.run_pass(now + datetime.timedelta(seconds=61))
        self.assertEqual(self.row().next_try_at, now + datetime.timedelta(seconds=61 + 120))
        sync.run_pass(now + datetime.timedelta(seconds=200))
        self.assertEqual(self.row().status, QuoContact.Status.IN_QUO)
        self.assertEqual(len(self.fake.contacts), 1)

    def test_a_lost_create_answer_is_repeated_and_linked_not_duplicated(self):
        self.fake.fail("POST", "/contacts", "lost", after=True)
        now = timezone.now()
        sync.run_pass(now)
        self.assertEqual(self.row().status, QuoContact.Status.FAILED)
        self.assertEqual(len(self.fake.contacts), 1)
        sync.run_pass(now + datetime.timedelta(minutes=2))
        self.assertEqual(len(self.fake.contacts), 1)
        creates = [call for call in self.fake.made("POST", "/contacts") if call[1] == "/contacts"]
        self.assertEqual(len(creates), 2)
        row = self.row()
        self.assertEqual((row.status, row.quo_id), (QuoContact.Status.IN_QUO, next(iter(self.fake.contacts))))
        self.assertEqual(self.fake.value(self.quo_contact(), "Mobile"), ["+14235550101"])

    def test_a_lost_property_answer_is_not_added_twice(self):
        self.fake.fail("POST", "/contacts/CT", "lost", after=True)
        now = timezone.now()
        sync.run_pass(now)
        sync.run_pass(now + datetime.timedelta(minutes=2))
        self.assertEqual(self.row().status, QuoContact.Status.IN_QUO)
        made = self.quo_contact()
        self.assertEqual(len(self.fake.props(made, "Mobile")), 1)
        self.assertEqual(len(self.fake.props(made)), 3)

    def test_a_contact_deleted_in_quo_is_made_again(self):
        self.run_sync()
        first = self.row().quo_id
        del self.fake.contacts[first]
        self.customer.last_name = "Sample"
        self.customer.save()
        self.run_sync()
        row = self.row()
        self.assertNotEqual(row.quo_id, first)
        self.assertEqual((row.status, self.quo_contact()["lastName"]), (QuoContact.Status.IN_QUO, "Sample"))
        self.assertEqual(self.fake.value(self.quo_contact(), "Mobile"), ["+14235550101"])

    def test_a_deleted_customer_is_deleted_in_quo(self):
        spouse = SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="4235550111")
        self.run_sync()
        self.assertEqual(len(self.fake.contacts), 2)
        spouse.delete()
        self.run_sync()
        self.assertEqual(len(self.fake.contacts), 1)
        self.assertFalse(QuoContact.objects.filter(key=f"second-contact:{spouse.pk}").exists())
        self.vehicle.delete()
        self.customer.delete()
        self.run_sync()
        self.assertEqual(self.fake.contacts, {})
        self.assertFalse(QuoContact.objects.exists())

    def test_nothing_is_sent_for_a_test_record(self):
        self.customer.is_test = True
        self.customer.save()
        test_customer = Customer.objects.create(first_name="Test", mobile="4235550199", is_test=True)
        Address.objects.create(customer=test_customer, line1="1 Test Rd", city="Calhoun", state="TN", zip_code="37309")
        self.run_sync()
        self.assertEqual(self.fake.calls, [])
        self.assertFalse(QuoContact.objects.exists())

    def test_a_customer_becoming_a_test_record_leaves_quo(self):
        self.run_sync()
        self.customer.is_test = True
        self.customer.save()
        self.run_sync()
        self.assertEqual(self.fake.contacts, {})

    def test_a_customer_kept_out_is_never_sent(self):
        self.customer.keep_out_of_quo = True
        self.customer.save()
        SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="4235550111")
        self.run_sync()
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.row().status, QuoContact.Status.KEPT_OUT)
        self.customer.keep_out_of_quo = False
        self.customer.save()
        self.run_sync()
        self.assertEqual(len(self.fake.contacts), 2)

    def test_the_nightly_check_repairs_drift(self):
        self.run_sync()
        # A change that reached the database without the trigger seeing it.
        QuoContact.objects.update(sent_hash="drifted", content_hash="drifted")
        now = timezone.make_aware(datetime.datetime.combine(timezone.localdate() + datetime.timedelta(days=1), datetime.time(3, 5)))
        SyncState.record(nightly_at=now - datetime.timedelta(days=1))
        before = len(self.fake.made("PATCH"))
        self.run_sync(at=now)
        self.assertGreater(len(self.fake.made("PATCH")), before)
        self.assertEqual(SyncState.get().nightly_at, now)
        self.assertEqual(self.row().sent_hash, content.contacts_of(self.customer)[0].fingerprint())


class SettingOffTests(ContactsTestCase):
    def test_nothing_is_sent_with_the_setting_off(self):
        SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="4235550111")
        self.assertIsNone(sync.run_pass())
        self.assertEqual(self.fake.calls, [])
        self.assertFalse(QuoContact.objects.exists())
        self.assertFalse(SyncState.get().sync_on)

    def test_the_first_push_needs_the_setting_on(self):
        with self.assertRaisesMessage(CommandError, "QUO_CONTACTS_SYNC is off"):
            call_command("sync_quo_contacts", stdout=io.StringIO())
        self.assertEqual(self.fake.calls, [])

    @ON
    @override_settings(QUO_API_KEY="")
    def test_nothing_is_sent_without_the_key(self):
        self.assertIsNone(sync.run_pass())
        self.assertEqual(self.fake.calls, [])


@ON
class UnmanagedTests(ContactsTestCase):
    def test_nothing_the_system_doesnt_manage_is_changed(self):
        self.run_sync()
        made = self.quo_contact()
        # The owner adds a number, a note and a role in Quo.
        self.fake.new_property(made, "phone-number", "Work", "+14235550177")
        self.fake.new_property(made, "string", "Gate code", "made-up 1234")
        made["role"] = "Owner's own role"
        before = len(self.fake.calls)
        self.customer.email = "pat@example.com"
        self.customer.save()
        self.vehicle.active = False
        self.vehicle.save()
        self.customer.mobile = "4235550102"
        self.customer.save()
        self.run_sync()
        touched = {call[1].rsplit("/", 1)[-1] for call in self.fake.calls[before:] if call[0] in ("PATCH", "DELETE")}
        owners = {prop["id"] for prop in self.fake.props(made) if prop["name"] in ("Work", "Gate code")}
        self.assertFalse(touched & owners)
        self.assertEqual(self.fake.value(made, "Work"), ["+14235550177"])
        self.assertEqual(self.fake.value(made, "Gate code"), ["made-up 1234"])
        self.assertEqual(made["role"], "Owner's own role")
        self.assertEqual(self.fake.value(made, "Mobile"), ["+14235550102"])
        for call in self.fake.calls[before:]:
            if call[0] == "PATCH" and call[1] == f"/contacts/{made['id']}":
                self.assertNotIn("role", call[3])

    def test_a_change_made_in_quo_to_a_managed_field_is_overwritten_at_the_next_change(self):
        self.run_sync()
        made = self.quo_contact()
        made["firstName"] = "Patricia"
        self.run_sync()
        self.assertEqual(made["firstName"], "Patricia")
        self.customer.company = "Example Farms"
        self.customer.save()
        self.run_sync()
        self.assertEqual((made["firstName"], made["company"]), ("Pat", "Example Farms"))


@ON
class MatchTests(ContactsTestCase):
    def setUp(self):
        super().setUp()
        self.customer.email = "pat@example.com"
        self.customer.save()
        self.theirs = self.fake.existing("Patty", "Example", company="Old Farm", numbers=["4235550101"],
                                         extra=[("string", "Notes", "made-up note")])

    def match(self):
        return QuoMatch.objects.get(customer_id=self.customer.pk, kind=QuoMatch.Kind.QUO)

    def decide(self, choice, user=None):
        return self.client.post(reverse("quo-match", args=[self.match().pk]), {"choice": choice}, follow=True)

    def test_a_match_holds_the_contact_and_goes_on_alerts(self):
        self.run_sync()
        self.assertEqual(self.row().status, QuoContact.Status.NEEDS_CHOICE)
        self.assertEqual(len(self.fake.contacts), 1)
        match = self.match()
        self.assertEqual((match.quo_id, match.matched_on, match.read_only), (self.theirs, "number", False))
        items = [item for item in action_items.items() if item.kind == "quo_match"]
        self.assertEqual([(item.title, item.group, item.url) for item in items],
                         [("Quo match", "matches", reverse("quo-match", args=[match.pk]))])
        page = self.client.get(reverse("quo-match", args=[match.pk]))
        for text in ("Pat Example", "Patty Example", "Old Farm", "(423) 555-0101", "pat@example.com", "Link and update",
                     "Keep separate", "Keep out of Quo"):
            self.assertContains(page, text)
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, f'<a href="{reverse("quo-match", args=[match.pk])}">Needs your choice</a>')

    def test_link_and_update_takes_over_the_contact_and_keeps_the_rest(self):
        self.run_sync()
        self.decide("link")
        self.run_sync()
        contact = self.fake.contacts[self.theirs]
        self.assertEqual(len(self.fake.contacts), 1)
        self.assertEqual((contact["firstName"], contact["company"], contact["source"], contact["externalId"]),
                         ("Pat", None, "dixie-detail", f"customer:{self.customer.pk}"))
        # The number was already there, so no second one; the rest is added.
        self.assertEqual(self.fake.value(contact, "Phone"), ["+14235550101"])
        self.assertEqual(self.fake.value(contact, "Mobile"), [])
        self.assertEqual(self.fake.value(contact, "Email"), ["pat@example.com"])
        self.assertEqual(self.fake.value(contact, "Vehicles"), ["2019 Toyota RAV4, blue"])
        self.assertEqual(self.fake.value(contact, "Notes"), ["made-up note"])
        row = self.row()
        self.assertEqual((row.status, row.linked, row.quo_id), (QuoContact.Status.IN_QUO, True, self.theirs))
        match = self.match()
        self.assertEqual((match.choice, match.decided_by, match.theirs), ("link", self.owner_user, {"source": "openphone"}))

    def test_a_linked_contact_is_unlinked_not_deleted_when_the_customer_goes(self):
        self.run_sync()
        self.decide("link")
        self.run_sync()
        self.vehicle.delete()
        self.customer.delete()
        self.run_sync()
        contact = self.fake.contacts[self.theirs]
        self.assertEqual((contact["source"], contact["externalId"]), ("openphone", None))
        self.assertEqual(self.fake.made("DELETE", f"/contacts/{self.theirs}"), [])
        self.assertEqual(self.fake.value(contact, "Notes"), ["made-up note"])

    def test_create_a_separate_contact(self):
        self.run_sync()
        self.decide("separate")
        self.run_sync()
        self.assertEqual(len(self.fake.contacts), 2)
        self.assertEqual(self.row().status, QuoContact.Status.IN_QUO)
        self.assertEqual(self.fake.contacts[self.theirs]["firstName"], "Patty")
        page = self.client.get(reverse("quo-match", args=[self.match().pk]))
        self.assertContains(page, "Quo holds two contacts with this number")

    def test_keep_out_of_quo(self):
        self.run_sync()
        self.decide("keep_out")
        self.run_sync()
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.keep_out_of_quo)
        self.assertEqual(len(self.fake.contacts), 1)
        self.assertEqual(self.row().status, QuoContact.Status.KEPT_OUT)

    def test_a_decided_match_never_comes_back(self):
        self.run_sync()
        self.decide("separate")
        self.run_sync()
        self.customer.mobile = "4235550102"
        self.customer.save()
        self.run_sync()
        self.customer.mobile = "4235550101"
        self.customer.save()
        self.run_sync()
        self.assertEqual(QuoMatch.objects.count(), 1)
        self.assertFalse(QuoMatch.objects.filter(choice="").exists())

    def test_a_match_for_a_number_the_record_no_longer_has_goes_away(self):
        self.run_sync()
        self.assertTrue(self.match().is_open)
        self.customer.mobile = "4235550102"
        self.customer.save()
        self.run_sync()
        self.assertFalse(QuoMatch.objects.exists())
        self.assertEqual(self.row().status, QuoContact.Status.IN_QUO)
        self.assertEqual(self.fake.value(self.quo_contact(), "Mobile"), ["+14235550102"])

    def test_a_read_only_match_offers_only_separate_or_keep_out(self):
        self.fake.contacts[self.theirs]["source"] = "google-people"
        self.run_sync()
        match = self.match()
        self.assertTrue(match.read_only)
        page = self.client.get(reverse("quo-match", args=[match.pk]))
        self.assertNotContains(page, ">Link and update<")
        self.assertContains(page, "read-only")
        response = self.decide("link")
        self.assertContains(response, "Choose one of the choices offered.")
        self.assertTrue(self.match().is_open)
        self.decide("separate")
        self.assertEqual(self.match().choice, "separate")

    def test_a_number_added_later_is_checked_before_it_goes(self):
        self.customer.mobile = ""
        self.customer.email = ""
        self.customer.save()
        self.run_sync()
        self.assertFalse(QuoContact.objects.exists())
        self.customer.mobile = "4235550101"
        self.customer.save()
        self.run_sync()
        self.assertEqual(self.row().status, QuoContact.Status.NEEDS_CHOICE)
        # Held back before it was ever made.
        self.assertEqual(list(self.fake.contacts), [self.theirs])

    def test_only_a_manager_decides(self):
        self.run_sync()
        self.client.force_login(self.helper_user)
        response = self.decide("separate")
        self.assertContains(response, "Only a manager can decide")
        self.assertTrue(self.match().is_open)


@ON
class SharedNumberTests(ContactsTestCase):
    def setUp(self):
        super().setUp()
        self.other = Customer.objects.create(first_name="Jo", last_name="Sample", mobile="4235550120")
        self.contact = SecondContact.objects.create(customer=self.other, name="Pat Example", phone="4235550101")

    def test_two_records_with_one_number_wait_for_the_owner(self):
        self.run_sync()
        match = QuoMatch.objects.get(kind=QuoMatch.Kind.SHARED)
        self.assertEqual(sorted(match.keys), sorted([f"customer:{self.customer.pk}", f"second-contact:{self.contact.pk}"]))
        self.assertEqual(self.row().status, QuoContact.Status.NEEDS_CHOICE)
        self.assertEqual(self.row(f"second-contact:{self.contact.pk}").status, QuoContact.Status.NEEDS_CHOICE)
        self.assertIsNone(self.quo_contact())
        self.assertEqual(self.row(f"customer:{self.other.pk}").status, QuoContact.Status.IN_QUO)
        self.assertEqual([item.title for item in action_items.items() if item.kind == "quo_match"], ["Shared number"])
        page = self.client.get(reverse("quo-match", args=[match.pk]))
        self.assertContains(page, "Show this one", count=2)

    def test_the_owner_picks_which_one_quo_shows(self):
        self.run_sync()
        match = QuoMatch.objects.get(kind=QuoMatch.Kind.SHARED)
        self.client.post(reverse("quo-match", args=[match.pk]), {"choice": "shows_number", "key": f"second-contact:{self.contact.pk}"})
        self.run_sync()
        self.assertEqual(self.fake.value(self.quo_contact(f"second-contact:{self.contact.pk}"), "Mobile"), ["+14235550101"])
        self.assertEqual(self.fake.value(self.quo_contact(), "Mobile"), [])
        self.assertEqual(self.row().status, QuoContact.Status.IN_QUO)

    def test_a_record_joining_the_group_asks_again(self):
        self.run_sync()
        first = QuoMatch.objects.get(kind=QuoMatch.Kind.SHARED)
        sync.decide(first, "shows_number", self.owner_user, chosen_key=f"customer:{self.customer.pk}")
        self.run_sync()
        third = Customer.objects.create(first_name="Kim", mobile="4235550101")
        self.run_sync()
        latest = QuoMatch.objects.filter(kind=QuoMatch.Kind.SHARED, choice="").get()
        self.assertIn(f"customer:{third.pk}", latest.keys)
        self.assertEqual(self.row().status, QuoContact.Status.NEEDS_CHOICE)


@ON
class ScreenTests(ContactsTestCase):
    def test_the_customer_page_shows_the_quo_line(self):
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, "Waiting to be sent.")
        self.run_sync()
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, "In Quo, updated")
        self.fake.fail("PATCH", "/contacts/", 500)
        self.customer.last_name = "Sample"
        self.customer.save()
        self.run_sync()
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, "Failed: Quo answered 500: Made-up failure.")

    def test_keep_out_of_quo_is_a_managers_switch(self):
        url = reverse("customer-keep-out-of-quo", args=[self.customer.pk])
        self.client.force_login(self.helper_user)
        self.client.post(url, {"keep_out_of_quo": "on"})
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.keep_out_of_quo)
        self.client.force_login(self.owner_user)
        self.client.post(url, {"keep_out_of_quo": "on"})
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.keep_out_of_quo)
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, "Kept out of Quo.")
        self.assertEqual(self.customer.history.first().history_change_reason, "Keep out of Quo: on")

    def test_admin_shows_the_state(self):
        self.fake.fail("POST", "/contacts", 500)
        SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="4235550111")
        self.run_sync()
        page = self.client.get(reverse("settings"))
        self.assertContains(page, "<strong>Quo contacts</strong>")
        self.assertContains(page, "1 failed")
        page = self.client.get(reverse("quo-contacts"))
        self.assertContains(page, f"Customer {self.customer.pk}")
        self.assertContains(page, "Quo answered 500")

    @override_settings(QUO_CONTACTS_SYNC="off")
    def test_off_says_so(self):
        self.assertContains(self.client.get(reverse("settings")), '<strong>Quo contacts</strong><span class="val">Off</span>')
        self.assertContains(self.client.get(reverse("customer", args=[self.customer.pk])), "the Quo contacts sync is off")
        self.assertEqual(status.for_customer(self.customer).state, "off")


@ON
class CommandTests(ContactsTestCase):
    def setUp(self):
        super().setUp()
        Customer.objects.create(first_name="No", last_name="Number")
        Customer.objects.create(first_name="Test", mobile="4235550199", is_test=True)
        self.kept = Customer.objects.create(first_name="Kept", mobile="4235550130", keep_out_of_quo=True)
        self.theirs = self.fake.existing("Someone", numbers=["4235550101"])

    def test_dry_run_reports_counts_and_ids_and_changes_nothing(self):
        output = io.StringIO()
        call_command("sync_quo_contacts", "--dry-run", stdout=output)
        text = output.getvalue()
        no_number = Customer.objects.get(first_name="No").pk
        test = Customer.objects.get(first_name="Test").pk
        self.assertIn("Customers to create: 0\n", text)
        self.assertIn("Matches that will go to Alerts: 1\n", text)
        self.assertIn(f"  customer {self.customer.pk}: Quo contact {self.theirs} (Someone), on number\n", text)
        self.assertIn(f"Customers left out, no number (not sent until one is entered): 1 ({no_number})", text)
        self.assertIn(f"Test records skipped: 1 ({test})", text)
        self.assertIn(f"Customers kept out of Quo: 1 ({self.kept.pk})", text)
        self.assertEqual(self.fake.made("POST") + self.fake.made("PATCH") + self.fake.made("DELETE"), [])
        self.assertFalse(QuoContact.objects.exists())
        self.assertNotIn("Example", text)
        self.assertNotIn("555", text)

    def test_the_first_push(self):
        output = io.StringIO()
        call_command("sync_quo_contacts", stdout=output)
        # The customer with no number isn't sent; the one with a match waits.
        self.assertIn("First push: 0 sent, 0 removed, 1 need a choice, 0 failed", output.getvalue())
        self.assertIn(f"On Alerts for your choice, customer IDs: {self.customer.pk}", output.getvalue())
        self.assertEqual(list(self.fake.contacts), [self.theirs])

    def test_the_probe_makes_reads_and_deletes_one_contact(self):
        output = io.StringIO()
        call_command("sync_quo_contacts", "--probe", stdout=output)
        text = output.getvalue()
        for line in ("Create a contact: OK", "Add a phone number labeled Mobile: OK", "Add an email: OK",
                     "Add an address labeled Address: OK",
                     "Add vehicles as text labeled Vehicles: OK", "Create it again with the same source and externalId (409 expected): Quo answered 409",
                     "Find it by externalId: found", "Find it by number: found", "Find it by email: found", "Delete the contact: OK"):
            self.assertIn(line, text)
        self.assertNotIn("Quo answered 500", text)
        self.assertEqual(list(self.fake.contacts), [self.theirs])
        posted = [call[3] for call in self.fake.made("POST", "/contacts/") if call[1].endswith("/properties")]
        self.assertIn({"type": "phone-number", "name": "Mobile", "value": "+14235550199"}, posted)


@ON
class PrivacyTests(ContactsTestCase):
    def test_no_personal_details_in_the_logs(self):
        self.customer.email = "pat@example.com"
        self.customer.company = "Example Farms"
        self.customer.save()
        self.fake.failures.append(("POST", "/contacts", 400, False))
        original = self.fake.transport

        def wordy(method, path, **options):
            status_code, answer = original(method, path, **options)
            if status_code == 400:
                answer = {"title": "Contact +1 (423) 555-0101 pat@example.com is invalid"}
            return status_code, answer

        output = io.StringIO()
        handler = logging.StreamHandler(output)
        logging.getLogger().addHandler(handler)
        self.addCleanup(logging.getLogger().removeHandler, handler)
        with mock.patch("messaging.quo.transport", side_effect=wordy):
            report = sync.run_pass()
            call_command("sync_quo_contacts", "--dry-run", stdout=output)
        output.write(report.line())
        output.write(self.row().last_error)
        text = output.getvalue()
        self.assertIn(str(self.customer.pk), text)
        for personal in ("Pat", "Example", "555", "pat@example.com", "Sample Rd", "RAV4"):
            self.assertNotIn(personal, text)
        self.assertEqual(self.row().last_error, "Quo answered 400: Contact [number] [email] is invalid")


class LengthTests(ContactsTestCase):
    """Quo answers 500 to a value too long, so none is ever sent."""

    def test_fit_cuts_at_a_word_and_ends_with_an_ellipsis(self):
        self.assertEqual(content.fit("Example Farms"), "Example Farms")
        self.assertEqual(content.fit("x" * 100), "x" * 100)
        cut = content.fit(("word " * 30).strip())
        self.assertLessEqual(len(cut), 100)
        self.assertTrue(cut.endswith("word…"))
        self.assertNotIn(" …", cut)
        # A word that ends just where the room does is kept whole.
        self.assertEqual(content.fit("a" * 98 + " " + "b" * 10), "a" * 98 + "…")
        self.assertEqual(content.fit("a" * 99 + " " + "b" * 10), "a" * 99 + "…")
        # One long word is cut inside it.
        self.assertEqual(content.fit("y" * 150), "y" * 99 + "…")
        self.assertEqual(content.fit("Short, " + "z" * 120), "Short…")

    def test_names_company_and_role_are_capped_at_100(self):
        # As long as the database takes: names 100, company 150, a second
        # contact's name 150; a role is the relationship and the customer's
        # whole name, so it can be longer still.
        self.customer.first_name = self.customer.last_name = " ".join(["Bartholomew"] * 8)
        self.customer.company = " ".join(["Bartholomew"] * 12)
        self.customer.save()
        SecondContact.objects.create(customer=self.customer, name=" ".join(["Bartholomew"] * 11) + " Example",
                                     phone="4235550111", relationship="Business partner")
        customer, second = content.contacts_of(self.customer)
        for contact in (customer, second):
            body = quo_target.fields(contact)
            for name in ("firstName", "lastName", "company", "role"):
                self.assertLessEqual(len(body.get(name) or ""), 100, name)
            self.assertEqual(body["company"], " ".join(["Bartholomew"] * 8) + "…")
        self.assertEqual(customer.first_name, " ".join(["Bartholomew"] * 8))
        self.assertEqual(second.first_name, " ".join(["Bartholomew"] * 8) + "…")
        self.assertTrue(second.role.startswith("Business partner of Bartholomew"))
        self.assertTrue(second.role.endswith("Bartholomew…"))

    @ON
    def test_a_long_customer_is_sent_without_a_server_error(self):
        self.customer.company = "Company " * 18
        self.customer.last_name = "Example " * 12
        self.customer.save()
        SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="4235550111", relationship="Neighbor")
        with override_settings(ALLOWED_HOSTS=["a" * 200 + ".ts.net"]):
            self.run_sync()
        self.assertEqual(set(QuoContact.objects.values_list("status", flat=True)), {QuoContact.Status.IN_QUO})
        made = self.quo_contact()
        self.assertTrue(made["company"].endswith("Company…") and len(made["company"]) <= 100)
        role = self.fake.of(content.second_contact_key(SecondContact.objects.get().pk))["role"]
        self.assertTrue(role.startswith("Neighbor of Pat Example") and role.endswith("…") and len(role) <= 100)
        self.assertIsNone(made["sourceUrl"])
        # Why the link was left out is kept, and Admin shows it.
        self.assertIn("Quo takes at most 200", self.row().left_out)
        page = self.client.get(reverse("quo-contacts"))
        self.assertContains(page, "Sent without something")
        self.assertContains(page, "Quo takes at most 200, so it is left out.")


@ON
class GiveUpTests(ContactsTestCase):
    """A write Quo answers 500 to is tried 3 times over a day, then the
    contact waits, Failed, with one System item on Alerts."""

    def fail_three_times(self, method="POST", prefix="/contacts", after=False):
        now = timezone.now()
        for hours in (0, 8, 16):
            self.fake.fail(method, prefix, 500, after=after)
            sync.run_pass(now + datetime.timedelta(hours=hours))
            if hours < 16:
                row = self.row()
                self.assertEqual((row.status, row.server_errors), (QuoContact.Status.FAILED, hours // 8 + 1))
                self.assertEqual(row.next_try_at, now + datetime.timedelta(hours=hours + 8))
                self.assertIsNone(row.gave_up_at)
                # Not tried again sooner.
                sync.run_pass(now + datetime.timedelta(hours=hours + 7))
                self.assertEqual(self.row().server_errors, hours // 8 + 1)
        return now

    def test_three_server_errors_over_a_day_and_it_gives_up(self):
        now = self.fail_three_times()
        row = self.row()
        self.assertEqual(row.status, QuoContact.Status.FAILED)
        self.assertEqual(row.gave_up_at, now + datetime.timedelta(hours=16))
        self.assertIsNone(row.next_try_at)
        self.assertEqual(row.last_error, "Quo answered 500: Made-up failure. Given up after 3 tries")
        before = len(self.fake.calls)
        sync.run_pass(now + datetime.timedelta(days=2))
        self.assertEqual(len(self.fake.calls), before)
        # The nightly check doesn't try it again either.
        sync.nightly(now + datetime.timedelta(days=2))
        sync.run_pass(now + datetime.timedelta(days=2))
        self.assertEqual(self.fake.made("POST", "/contacts")[3:], [])
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, "Given up after 3 tries")
        self.assertContains(page, "tried again when this customer changes")

    def test_one_system_item_on_alerts_for_every_contact_given_up(self):
        SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="4235550111")
        now = timezone.now()
        for hours in (0, 8, 16):
            self.fake.fail("POST", "/contacts", 500)
            self.fake.fail("POST", "/contacts", 500)
            sync.run_pass(now + datetime.timedelta(hours=hours))
        self.assertEqual(sync.given_up().count(), 2)
        items = [item for item in action_items.items() if item.kind == "quo_given_up"]
        self.assertEqual(len(items), 1)
        self.assertEqual((items[0].group, items[0].title, items[0].url), ("system", "Contacts not sent", reverse("quo-contacts")))
        self.assertIn("2 contacts.", items[0].detail)

    def test_try_again_sends_it_and_clears_the_alert(self):
        self.fail_three_times()
        page = self.client.get(reverse("quo-contacts"))
        self.assertContains(page, "not tried again")
        self.client.force_login(self.helper_user)
        self.client.post(reverse("quo-contacts-try-again"))
        self.assertEqual(sync.given_up().count(), 1)
        self.client.force_login(self.owner_user)
        self.client.post(reverse("quo-contacts-try-again"))
        self.assertEqual(sync.given_up().count(), 0)
        self.run_sync(at=timezone.now() + datetime.timedelta(days=1))
        self.assertEqual(self.row().status, QuoContact.Status.IN_QUO)
        self.assertEqual([item for item in action_items.items() if item.kind == "quo_given_up"], [])

    def test_a_change_to_the_customer_tries_again(self):
        self.fail_three_times()
        self.customer.last_name = "Sample"
        self.customer.save()
        self.run_sync(at=timezone.now() + datetime.timedelta(days=1))
        row = self.row()
        self.assertEqual((row.status, row.server_errors, row.gave_up_at), (QuoContact.Status.IN_QUO, 0, None))

    def test_a_create_that_got_500_but_was_made_is_not_made_twice(self):
        now = timezone.now()
        self.fake.fail("POST", "/contacts", 500, after=True)
        sync.run_pass(now)
        self.assertEqual(len(self.fake.contacts), 1)
        sync.run_pass(now + datetime.timedelta(hours=8))
        self.assertEqual(len(self.fake.contacts), 1)
        self.assertEqual(self.row().status, QuoContact.Status.IN_QUO)
        self.assertEqual(self.row().quo_id, next(iter(self.fake.contacts)))

    def test_property_writes_give_up_too(self):
        self.run_sync()
        self.vehicle.color = "silver"
        self.vehicle.save()
        now = timezone.now()
        for hours in (0, 8, 16):
            self.fake.fail("PATCH", f"/contacts/{self.row().quo_id}/properties/", 500)
            sync.run_pass(now + datetime.timedelta(hours=hours))
        self.assertIsNotNone(self.row().gave_up_at)

    def test_a_server_error_on_a_read_keeps_the_ordinary_backoff(self):
        now = timezone.now()
        self.fake.fail("GET", "/contacts/search", 500)
        sync.run_pass(now)
        row = self.row()
        self.assertEqual((row.server_errors, row.next_try_at), (0, now + datetime.timedelta(seconds=60)))


@ON
class NoContactListTests(ContactsTestCase):
    """GET /contacts, the list, answers 500: the sync, the nightly repair,
    the dry run and the probe never use it."""

    def test_nothing_uses_the_contact_list(self):
        self.customer.email = "pat@example.com"
        self.customer.save()
        SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="4235550111")
        self.fake.fail("POST", "/contacts", "lost", after=True)
        now = timezone.now()
        self.run_sync(at=now)
        self.run_sync(at=now + datetime.timedelta(minutes=5))
        self.assertEqual(set(QuoContact.objects.values_list("status", flat=True)), {QuoContact.Status.IN_QUO})
        sync.nightly(now)
        self.run_sync(at=now + datetime.timedelta(minutes=10))
        call_command("sync_quo_contacts", "--dry-run", stdout=io.StringIO())
        call_command("sync_quo_contacts", "--probe", stdout=io.StringIO())
        self.assertEqual([call for call in self.fake.calls if call[0] == "GET" and call[1] == "/contacts"], [])

    def test_find_own_searches_by_external_id(self):
        self.run_sync()
        key = content.customer_key(self.customer.pk)
        self.assertEqual(quo_target.find_own(key), self.row().quo_id)
        self.assertEqual(self.fake.calls[-1][1:3], ("/contacts/search", {"externalId": key}))
        self.fake.existing("Someone", source="openphone", external_id="customer:999")
        self.assertEqual(quo_target.find_own("customer:999"), "")


def dry_run():
    output = io.StringIO()
    call_command("sync_quo_contacts", "--dry-run", stdout=output)
    return output.getvalue()


@ON
class DryRunTests(ContactsTestCase):
    """The dry run reports customers and second contacts alike, and says
    what each match is."""

    def test_each_match_says_what_it_matched_and_on_what(self):
        self.customer.email = "pat@example.com"
        self.customer.save()
        by_number = self.fake.existing("Patty", "Example", numbers=["4235550101"])
        by_email = self.fake.existing("Pat", "Elsewhere", emails=["pat@example.com"])
        other = Customer.objects.create(first_name="Jo", mobile="4235550120")
        second = SecondContact.objects.create(customer=other, name="Kim Sample", phone="4235550130", relationship="Sister")
        neighbor = Customer.objects.create(first_name="Lee", mobile="4235550130")
        text = dry_run()
        pk = self.customer.pk
        self.assertIn("Matches that will go to Alerts: 3\n", text)
        self.assertIn(f"  customer {pk}: Quo contact {by_number} (Patty Example), on number\n", text)
        self.assertIn(f"  customer {pk}: Quo contact {by_email} (Pat Elsewhere), on email\n", text)
        self.assertIn(f"  customer {neighbor.pk}: second contact {second.pk} here, on number\n", text)
        self.assertIn(f"  second contact {second.pk}: customer {neighbor.pk} here, on number\n", text)
        # Only the record with no match is to create.
        self.assertIn(f"Customers to create: 1 ({other.pk})\n", text)
        self.assertIn("Second contacts to create: 0\n", text)

    def test_a_record_with_a_match_waiting_is_never_to_create_and_the_push_holds_it(self):
        theirs = self.fake.existing("Patty", numbers=["4235550101"])
        text = dry_run()
        self.assertIn("Customers to create: 0\n", text)
        self.assertIn(f"  customer {self.customer.pk}: Quo contact {theirs} (Patty), on number", text)
        self.run_sync()
        self.assertEqual(self.row().status, QuoContact.Status.NEEDS_CHOICE)
        self.assertEqual(list(self.fake.contacts), [theirs])
        # Still waiting on Alerts: the next dry run lists it there, not to create.
        text = dry_run()
        self.assertIn("Customers to create: 0\n", text)
        self.assertIn(f"  customer {self.customer.pk}: Quo contact {theirs} (Patty), on number", text)

    def test_second_contacts_are_reported_like_customers(self):
        spouse = SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="4235550111", relationship="Spouse")
        silent = SecondContact.objects.create(customer=self.customer, name="Max Example", phone="")
        text = dry_run()
        self.assertIn(f"Customers to create: 1 ({self.customer.pk})\n", text)
        self.assertIn(f"Second contacts to create: 1 ({spouse.pk})\n", text)
        self.assertIn(f"Second contacts left out, no number (not sent until one is entered): 1 ({silent.pk})", text)
        self.run_sync()
        spouse.relationship = "Husband"
        spouse.save()
        text = dry_run()
        self.assertIn(f"Second contacts to update: 1 ({spouse.pk})\n", text)
        spouse_pk = spouse.pk
        spouse.delete()
        text = dry_run()
        self.assertIn(f"Second contacts to remove from Quo: 1 ({spouse_pk})\n", text)

    def test_a_quo_contact_the_sync_made_and_deleted_is_never_a_match(self):
        self.run_sync()
        made = self.row().quo_id
        kept = self.fake.contacts[made]
        self.vehicle.delete()
        self.customer.delete()
        self.run_sync()
        self.assertEqual(self.fake.contacts, {})
        # Quo's search still returns it, without the system's source.
        kept["source"] = "openphone"
        self.fake.contacts[made] = kept
        again = Customer.objects.create(first_name="Pat", last_name="Example", mobile="4235550101")
        text = dry_run()
        self.assertIn("Matches that will go to Alerts: 0\n", text)
        self.assertIn(f"Customers to create: 1 ({again.pk})\n", text)
        self.run_sync()
        self.assertFalse(QuoMatch.objects.exists())
        self.assertEqual(self.row(content.customer_key(again.pk)).status, QuoContact.Status.IN_QUO)


@ON
class NoNumberTests(ContactsTestCase):
    """A customer or second contact with no number isn't sent to Quo."""

    def test_no_number_is_not_sent_until_one_is_entered(self):
        self.customer.mobile = ""
        self.customer.save()
        silent = SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="")
        self.run_sync()
        self.assertEqual(self.fake.calls, [])
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, "No number — not in Quo.")
        text = dry_run()
        self.assertIn(f"Customers left out, no number (not sent until one is entered): 1 ({self.customer.pk})", text)
        self.assertIn(f"Second contacts left out, no number (not sent until one is entered): 1 ({silent.pk})", text)
        self.customer.mobile = "4235550101"
        self.customer.save()
        silent.phone = "4235550111"
        silent.save()
        self.run_sync()
        self.assertEqual(self.fake.value(self.quo_contact(), "Mobile"), ["+14235550101"])
        self.assertEqual(self.fake.value(self.quo_contact(f"second-contact:{silent.pk}"), "Mobile"), ["+14235550111"])
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, "In Quo, updated")

    def test_a_number_taken_away_takes_the_contact_out_of_quo(self):
        self.run_sync()
        self.customer.mobile = ""
        self.customer.save()
        self.run_sync()
        self.assertEqual(self.fake.contacts, {})
        self.assertContains(self.client.get(reverse("customer", args=[self.customer.pk])), "No number — not in Quo.")

    def test_a_customer_with_no_number_and_a_second_contact_with_one(self):
        self.customer.mobile = ""
        self.customer.save()
        spouse = SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="4235550111")
        self.run_sync()
        self.assertEqual(list(contact["externalId"] for contact in self.fake.contacts.values()), [f"second-contact:{spouse.pk}"])
        page = self.client.get(reverse("customer", args=[self.customer.pk]))
        self.assertContains(page, "No number — not in Quo. Second contacts: In Quo, updated")


@ON
class SameNumberTests(ContactsTestCase):
    """A second contact on the customer's own number is no collision."""

    def test_a_second_contact_on_the_customers_own_number_is_named_on_the_customers_contact(self):
        wife = SecondContact.objects.create(customer=self.customer, name="Jane Smith", phone="4235550101", relationship="Wife")
        plain = SecondContact.objects.create(customer=self.customer, name="Lee Smith", phone="4235550101")
        self.run_sync()
        self.assertEqual(len(self.fake.contacts), 1)
        self.assertEqual(self.fake.value(self.quo_contact(), "Also on this number"), ["Jane Smith (wife)", "Lee Smith (second contact)"])
        self.assertFalse(QuoMatch.objects.exists())
        self.assertEqual([item for item in action_items.items() if item.kind == "quo_match"], [])
        self.assertFalse(QuoContact.objects.filter(key=f"second-contact:{wife.pk}").exists())
        text = dry_run()
        self.assertIn("Matches that will go to Alerts: 0\n", text)
        self.assertIn(f"named on the customer's contact: 2 ({wife.pk}, {plain.pk})", text)
        self.assertIn("Second contacts to create: 0\n", text)
        # The name changes with the record, and goes when they leave.
        wife.name = "Jane Example"
        wife.save()
        plain.delete()
        self.run_sync()
        self.assertEqual(self.fake.value(self.quo_contact(), "Also on this number"), ["Jane Example (wife)"])

    def test_a_second_contact_with_a_different_number_gets_its_own_contact(self):
        wife = SecondContact.objects.create(customer=self.customer, name="Jane Smith", phone="4235550111", relationship="Wife")
        self.run_sync()
        self.assertEqual(len(self.fake.contacts), 2)
        self.assertEqual(self.fake.value(self.quo_contact(), "Also on this number"), [])
        self.assertEqual(self.fake.value(self.quo_contact(f"second-contact:{wife.pk}"), "Mobile"), ["+14235550111"])
        # Moved onto the customer's number: their own contact goes, and the
        # customer's names them.
        wife.phone = "4235550101"
        wife.save()
        self.run_sync()
        self.assertEqual(len(self.fake.contacts), 1)
        self.assertEqual(self.fake.value(self.quo_contact(), "Also on this number"), ["Jane Smith (wife)"])
        self.assertFalse(QuoMatch.objects.exists())

    def test_two_different_customers_sharing_a_number_still_go_to_alerts(self):
        other = Customer.objects.create(first_name="Jo", last_name="Sample", mobile="4235550101")
        SecondContact.objects.create(customer=self.customer, name="Jane Smith", phone="4235550101", relationship="Wife")
        self.run_sync()
        match = QuoMatch.objects.get(kind=QuoMatch.Kind.SHARED)
        self.assertEqual(sorted(match.keys), sorted([f"customer:{self.customer.pk}", f"customer:{other.pk}"]))
        self.assertEqual([item.title for item in action_items.items() if item.kind == "quo_match"], ["Shared number"])
        self.assertEqual(self.fake.contacts, {})
        text = dry_run()
        self.assertIn(f"  customer {self.customer.pk}: customer {other.pk} here, on number", text)
        self.assertIn("Customers to create: 0\n", text)


@ON
class MatchButtonTests(ContactsTestCase):
    """Each choice of a Quo match is a button that sends it (decision 0182)."""

    def test_each_choice_of_a_quo_match(self):
        for number, (choice, label) in enumerate([("link", "Link and update"), ("separate", "Keep separate"), ("keep_out", "Keep out of Quo")]):
            with self.subTest(choice=choice):
                match = QuoMatch.objects.create(
                    kind=QuoMatch.Kind.QUO, match_key=f"invented-{choice}", customer_id=self.customer.pk, quo_id="CTinvented",
                    matched_on="number", theirs={"name": "Patty Example", "numbers": ["4235550101"], "emails": []},
                    contact=QuoContact.objects.create(key=f"customer:9{number}", kind=QuoContact.Kind.CUSTOMER, record_id=1,
                                                      customer_id=self.customer.pk, status=QuoContact.Status.NEEDS_CHOICE))
                url = reverse("quo-match", args=[match.pk])
                self.assertContains(self.client.get(url), f'<button type="submit" name="choice" value="{choice}">{label}</button>')
                self.client.post(url, {"choice": choice})
                match.refresh_from_db()
                self.assertEqual(match.choice, choice)
                self.assertNotContains(self.client.get(url), 'name="choice"')

    def test_a_shared_number_has_a_button_for_each_record(self):
        other = Customer.objects.create(first_name="Jo", last_name="Sample", mobile="4235550101")
        self.run_sync()
        match = QuoMatch.objects.get(kind=QuoMatch.Kind.SHARED)
        url, key = reverse("quo-match", args=[match.pk]), f"customer:{other.pk}"
        self.assertContains(self.client.get(url), f'<button type="submit" name="key" value="{key}">Show this one</button>')
        self.client.post(url, {"choice": "shows_number", "key": key})
        match.refresh_from_db()
        self.assertEqual((match.choice, match.chosen_key), ("shows_number", key))

    def test_only_a_manager_is_offered_them(self):
        match = QuoMatch.objects.create(kind=QuoMatch.Kind.QUO, match_key="invented", customer_id=self.customer.pk, matched_on="number")
        self.client.force_login(self.helper_user)
        page = self.client.get(reverse("quo-match", args=[match.pk]))
        self.assertContains(page, "Only a manager can decide.")
        self.assertNotContains(page, 'name="choice"')
