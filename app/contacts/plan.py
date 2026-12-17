"""What a push to Quo's contacts would do, without doing it: for
sync_quo_contacts --dry-run (decision 0174). It writes nothing to Quo or
the database; with search on it reads Quo, to find the matches that will
go to Alerts. Everything it reports is a count and customer IDs.
"""

from collections import defaultdict
from dataclasses import dataclass, field

from customers.models import Customer

from . import content, quo_target, sync
from .content import digest
from .models import QuoContact, QuoMatch


@dataclass
class Plan:
    create: set = field(default_factory=set)
    update: set = field(default_factory=set)
    remove: set = field(default_factory=set)
    matches: set = field(default_factory=set)
    no_number: set = field(default_factory=set)
    test: set = field(default_factory=set)
    kept_out: set = field(default_factory=set)
    searched: bool = False

    LINES = [
        ("create", "Contacts to create, for customers"),
        ("update", "Contacts to update, for customers"),
        ("remove", "Contacts to remove from Quo, for customers"),
        ("matches", "Matches that will go to Alerts, for customers"),
        ("no_number", "Customers with no number (sent without one)"),
        ("test", "Test records skipped"),
        ("kept_out", "Customers kept out of Quo"),
    ]

    def lines(self):
        found = []
        for name, label in self.LINES:
            ids = sorted(getattr(self, name))
            found.append(f"{label}: {len(ids)}" + (f" ({', '.join(map(str, ids))})" if ids else ""))
        if not self.searched:
            found.append("Quo wasn't searched, so matches with contacts already in Quo aren't counted.")
        return found


def make(search=True):
    plan = Plan(searched=search)
    rows = {row.key: row for row in QuoContact.objects.all()}
    current = set()
    to_check = []
    by_number = defaultdict(list)
    for customer in Customer.objects.order_by("pk").iterator():
        if customer.is_test:
            plan.test.add(customer.pk)
            continue
        if customer.keep_out_of_quo:
            plan.kept_out.add(customer.pk)
            current |= {row.key for row in rows.values() if row.customer_id == customer.pk}
            continue
        if not customer.mobile:
            plan.no_number.add(customer.pk)
        for contact in content.contacts_of(customer):
            current.add(contact.key)
            if contact.phone:
                by_number[contact.phone].append((contact.key, customer.pk))
            row = rows.get(contact.key)
            if row is None or not row.quo_id:
                plan.create.add(customer.pk)
                to_check.append((customer.pk, contact, row))
                continue
            if row.sent_hash != contact.fingerprint():
                plan.update.add(customer.pk)
            if (contact.phone and row.checked.get("phone") != digest(contact.phone)) or (
                    contact.email and row.checked.get("email") != digest(contact.email)):
                to_check.append((customer.pk, contact, row))
    plan.remove = {row.customer_id for key, row in rows.items() if key not in current and row.quo_id}
    for phone, members in by_number.items():
        if len(members) < 2:
            continue
        match = QuoMatch.objects.filter(match_key=sync.shared_key(phone, sorted(key for key, _ in members))).first()
        if match is None or match.is_open:
            plan.matches |= {customer_id for _, customer_id in members}
    plan.matches |= set(QuoMatch.objects.filter(choice="").values_list("customer_id", flat=True))
    if search and to_check:
        phones = sorted({contact.phone for _, contact, _ in to_check if contact.phone})
        emails = sorted({contact.email.lower() for _, contact, _ in to_check if contact.email})
        others = [found for found in quo_target.search(phones=phones, emails=emails) if not found.ours]
        for customer_id, contact, row in to_check:
            decided = sync.decided_ids(row) if row is not None and row.pk else set()
            for other in others:
                if other.quo_id in decided or (row is not None and other.quo_id == row.quo_id):
                    continue
                if (contact.phone and contact.phone in other.numbers) or (contact.email and contact.email.lower() in other.emails):
                    plan.matches.add(customer_id)
    return plan
