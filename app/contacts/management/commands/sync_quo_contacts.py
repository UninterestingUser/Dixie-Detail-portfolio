"""sync_quo_contacts (customer-contacts-in-quo.md, decision 0174), run in
the calendar worker's container, the only one with QUO_API_KEY:

    docker compose exec calendar-worker python manage.py sync_quo_contacts --probe
    docker compose exec calendar-worker python manage.py sync_quo_contacts --dry-run
    docker compose exec calendar-worker python manage.py sync_quo_contacts

--probe makes one contact for the first number in TEST_PHONE_NUMBERS, with
every kind of field the sync sends and invented details, reads it back,
prints what Quo stored, checks the duplicate refusal, the externalId lookup
and the search, and deletes it. It sends no customer's details, so it runs
with QUO_CONTACTS_SYNC off.

--dry-run reports, as counts and customer IDs, the contacts to create, the
matches that will go to Alerts, the records with no number, the test
records skipped and the customers kept out. It searches Quo (reads only)
unless --no-search is given, and changes nothing.

With neither, it runs the first push: every customer is looked at and every
waiting contact sent, paced. It needs QUO_CONTACTS_SYNC on.

Nothing it prints is a customer's name, number, email or address.
"""

import json
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from contacts import content, plan, quo_target, sync
from contacts.models import ContactChange, QuoContact, SyncState
from customers.models import Customer
from messaging import quo

PROBE_EMAIL = "probe@example.com"


class Command(BaseCommand):
    help = "Probe Quo's contacts API, report what a push would do, or run the first push of customer contacts to Quo."

    def add_arguments(self, parser):
        parser.add_argument("--probe", action="store_true", help="Make, read back and delete one test contact.")
        parser.add_argument("--dry-run", action="store_true", help="Report what a push would do; change nothing.")
        parser.add_argument("--no-search", action="store_true", help="With --dry-run: don't search Quo.")
        parser.add_argument("--hold", type=int, default=0, help="With --probe: seconds to wait before deleting, to look in the Quo app.")

    def handle(self, *args, probe, dry_run, no_search, hold, **options):
        if not settings.QUO_API_KEY and not (dry_run and no_search):
            raise CommandError("No Quo key: run this in the calendar worker's container, which has QUO_API_KEY.")
        try:
            if probe:
                self.hold = max(hold, 0)
                return self.probe()
            if dry_run:
                for line in plan.make(search=not no_search).lines():
                    self.stdout.write(line)
                return None
            return self.first_push()
        except quo.QuoError as error:
            # Quo's own words, with anything like a number or email taken out.
            raise CommandError(quo_target.reason(error)) from None

    # The first push -------------------------------------------------------------

    def first_push(self):
        if not sync.enabled():
            raise CommandError("QUO_CONTACTS_SYNC is off. Nothing is sent to Quo until it is on; --dry-run shows what would be.")
        for _ in range(120):
            with sync.lock() as held:
                if held:
                    return self.push_all()
            time.sleep(1)
        raise CommandError("The calendar worker is pushing contacts; try again in a minute.")

    def push_all(self):
        now = timezone.now()
        sync.mark(Customer.objects.filter(is_test=False).values_list("pk", flat=True), now)
        sync.mark(QuoContact.objects.values_list("customer_id", flat=True), now)
        while ContactChange.objects.exists():
            sync.refresh(timezone.now())
        report = sync.Report()
        while True:
            now = timezone.now()
            batch = list(sync.due(now).filter(attempts=0)[:50])
            if not batch:
                break
            before = len(report.sent) + len(report.removed) + len(report.held) + len(report.failed)
            sync.push(now, limit=50, report=report)
            after = len(report.sent) + len(report.removed) + len(report.held) + len(report.failed)
            if after == before:
                break
            self.stdout.write(f"... {report.line()}")
        self.stdout.write(f"First push: {report.line()}")
        held = sorted(set(report.held))
        if held:
            self.stdout.write(f"On Alerts for your choice, customer IDs: {', '.join(map(str, held))}")
        return None

    # The probe -----------------------------------------------------------------

    def show(self, label, value):
        self.stdout.write(f"{label}: {json.dumps(value, indent=2, sort_keys=True, default=str)}")

    def attempt(self, label, method, path, **options):
        try:
            answer = quo_target.paced(method, path, **options)
            self.stdout.write(f"{label}: OK")
            return answer
        except quo.QuoError as error:
            self.stdout.write(f"{label}: {quo_target.reason(error)}")
            return None

    def probe(self):
        if not settings.TEST_PHONE_NUMBERS:
            raise CommandError("TEST_PHONE_NUMBERS is empty: the probe uses its first number.")
        number = settings.TEST_PHONE_NUMBERS[0]
        external_id = f"probe:{int(time.time())}"
        body = {"firstName": "Probe", "lastName": "Dixie Detail", "company": "Dixie Detail probe", "role": "Probe of the contacts sync",
                "source": quo_target.SOURCE, "externalId": external_id, "sourceUrl": (content.page_url(1) or None)}
        created = self.attempt("Create a contact", "POST", "/contacts", body=body)
        quo_id = ((created or {}).get("data") or {}).get("id")
        if not quo_id:
            raise CommandError("Quo didn't create the probe contact; nothing else was tried.")
        try:
            self.probe_contact(quo_id, number, external_id, body)
        finally:
            try:
                quo_target.delete(quo_id)
                self.stdout.write("Delete the contact: OK")
            except quo.QuoError as error:
                self.stdout.write(f"Delete the contact: {quo_target.reason(error)}. Delete the contact named Probe in Quo by hand.")

    def probe_contact(self, quo_id, number, external_id, body):
        path = f"/contacts/{quo_id}/properties"
        line = "123 Sample St, Calhoun, TN 37309"
        for label, kind, name, value in [
            ("Add a phone number labeled Mobile", "phone-number", "Mobile", quo.e164(number)),
            ("Add an email", "email", "Email", PROBE_EMAIL),
            ("Add an address as type address, one line", "address", "Address", line),
            ("Add an address as type address, in parts", "address", "Address",
             {"street": "123 Sample St", "city": "Calhoun", "state": "TN", "postalCode": "37309", "country": "US"}),
            ("Add an address as text labeled Address", "string", "Address", line),
            ("Add vehicles as text labeled Vehicles", "string", "Vehicles", "2019 Toyota RAV4, silver; 2015 Honda Accord"),
        ]:
            self.attempt(label, "POST", path, body={"type": kind, "name": name, "value": value})
        self.show("The contact as Quo stored it", (self.attempt("Read the contact", "GET", f"/contacts/{quo_id}") or {}).get("data"))
        self.show("Its properties as Quo stored them", (self.attempt("Read its properties", "GET", path, params={"limit": 50}) or {}).get("data"))
        again = self.attempt("Create it again with the same source and externalId (409 expected)", "POST", "/contacts", body=body)
        if again and (again.get("data") or {}).get("id"):
            quo_target.delete(again["data"]["id"])
            self.stdout.write("Quo made a second one; it was deleted.")
        self.stdout.write(f"Find it by externalId: {'found' if quo_target.find_own(external_id) == quo_id else 'NOT found'}")
        found = quo_target.search(phones=[number])
        self.stdout.write(f"Find it by number: {'found' if any(item.quo_id == quo_id for item in found) else 'NOT found'}")
        found = quo_target.search(emails=[PROBE_EMAIL])
        self.stdout.write(f"Find it by email: {'found' if any(item.quo_id == quo_id for item in found) else 'NOT found'}")
        self.attempt("A sourceUrl of 201 characters (refused expected)", "PATCH", f"/contacts/{quo_id}",
                     body={"sourceUrl": "https://example.com/" + "a" * 181})
        self.attempt("A 300-character role", "PATCH", f"/contacts/{quo_id}", body={"role": "r" * 300})
        self.show("Shared with", (self.attempt("Read who it is shared with", "GET", f"/contacts/{quo_id}/shares") or {}).get("data"))
        self.stdout.write(f"Address type the sync uses now: {SyncState.get().address_type or 'not tried yet (address first, then text)'}")
        self.sources()
        if self.hold:
            self.stdout.write(f"Waiting {self.hold} seconds before deleting it: look for the contact named Probe in the Quo app now.")
            time.sleep(self.hold)

    def sources(self):
        """How many contacts the workspace has from each source: counts only,
        to see which sources it holds (a read-only one can't be linked)."""
        counts, after = {}, None
        for _ in range(40):
            params = {"limit": 50, **({"after": after} if after else {})}
            try:
                answer = quo_target.paced("GET", "/contacts", params=params)
            except quo.QuoError as error:
                self.stdout.write(f"List contacts: {quo_target.reason(error)}")
                return
            for item in answer.get("data") or []:
                counts[item.get("source") or "(none)"] = counts.get(item.get("source") or "(none)", 0) + 1
            after = answer.get("nextCursor")
            if not after:
                break
        self.show("Contacts in the workspace by source" + (" (first 2,000)" if after else ""), counts)
