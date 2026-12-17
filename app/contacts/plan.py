"""What a push to Quo's contacts would do, without doing it: for
sync_quo_contacts --dry-run (decisions 0174 and 0175). It writes nothing to
Quo or the database; with search on it reads Quo, to find the matches that
will go to Alerts.

Customers and second contacts are reported alike, each by its ID: to
create, to update, to remove, matches, and left out for having no number.
A second contact on the customer's own number is listed apart: it is named
on the customer's contact and has none of its own. Each match says what it
matched (a Quo contact, by its ID and name, or another record here) and on
what (number or email). A record with a match waiting is listed only under
the matches, never to create or update, as the push holds it back.

It prints no customer's name, number, email or address. A match with a
Quo contact shows that contact's name as Quo has it, as the match's screen
on Alerts does.
"""

from collections import defaultdict
from dataclasses import dataclass, field

from customers.models import Customer

from . import content, quo_target, sync
from .content import digest
from .models import QuoContact, QuoMatch

CUSTOMER, SECOND = "customer", "second-contact"
KIND_NAMES = {CUSTOMER: ("Customers", "customer"), SECOND: ("Second contacts", "second contact")}


def split_key(key):
    kind, _, pk = key.partition(":")
    return kind, int(pk)


def record(key):
    """ "customer 12" or "second contact 5" """
    kind, pk = split_key(key)
    return f"{KIND_NAMES[kind][1]} {pk}"


def counted(label, keys):
    """One line per kind: "Customers to create: 2 (12, 34)"."""
    found = []
    for kind in (CUSTOMER, SECOND):
        ids = sorted(pk for key in keys for each_kind, pk in [split_key(key)] if each_kind == kind)
        found.append(f"{KIND_NAMES[kind][0]} {label}: {len(ids)}" + (f" ({', '.join(map(str, ids))})" if ids else ""))
    return found


@dataclass
class Plan:
    create: set = field(default_factory=set)
    update: set = field(default_factory=set)
    remove: set = field(default_factory=set)
    # {key: {"what it matched, on what"}}
    matches: dict = field(default_factory=lambda: defaultdict(set))
    no_number: set = field(default_factory=set)
    on_customer_number: set = field(default_factory=set)
    test: set = field(default_factory=set)
    kept_out: set = field(default_factory=set)
    searched: bool = False

    def match(self, key, text):
        self.matches[key].add(text)

    def lines(self):
        found = []
        found += counted("to create", self.create)
        found += counted("to update", self.update)
        found += counted("to remove from Quo", self.remove)
        found.append(f"Matches that will go to Alerts: {len(self.matches)}")
        for key in sorted(self.matches, key=split_key):
            for text in sorted(self.matches[key]):
                found.append(f"  {record(key)}: {text}")
        found += counted("left out, no number (not sent until one is entered)", self.no_number)
        ids = sorted(split_key(key)[1] for key in self.on_customer_number)
        found.append(f"Second contacts on their customer's own number, named on the customer's contact: {len(ids)}"
                     + (f" ({', '.join(map(str, ids))})" if ids else ""))
        for label, ids in (("Test records skipped", self.test), ("Customers kept out of Quo", self.kept_out)):
            ids = sorted(ids)
            found.append(f"{label}: {len(ids)}" + (f" ({', '.join(map(str, ids))})" if ids else ""))
        if not self.searched:
            found.append("Quo wasn't searched, so matches with contacts already in Quo aren't counted.")
        return found


def quo_match_text(quo_id, name, matched_on):
    return f"Quo contact {quo_id} ({name or 'no name'}), on {matched_on}"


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
        sorted_out = content.sort(customer)
        plan.no_number |= set(sorted_out.no_number)
        plan.on_customer_number |= set(sorted_out.on_customer_number)
        for contact in sorted_out.contacts:
            current.add(contact.key)
            by_number[contact.phone].append(contact.key)
            to_check.append((contact, rows.get(contact.key)))
    plan.remove = {key for key, row in rows.items() if key not in current and row.quo_id}

    # Two records here on one number, the owner not having picked.
    shown_by = {}
    for phone, keys in by_number.items():
        if len(keys) < 2:
            continue
        keys = sorted(keys)
        match = QuoMatch.objects.filter(match_key=sync.shared_key(phone, keys)).first()
        if match is None or match.is_open:
            for key in keys:
                for other in keys:
                    if other != key:
                        plan.match(key, f"{record(other)} here, on number")
        else:
            for key in keys:
                shown_by[key] = match.chosen_key

    # Matches already waiting on Alerts.
    for match in QuoMatch.objects.filter(choice="").select_related("contact"):
        if match.kind == QuoMatch.Kind.QUO and match.contact is not None:
            plan.match(match.contact.key, quo_match_text(match.quo_id, (match.theirs or {}).get("name"), match.matched_on))
        elif match.kind == QuoMatch.Kind.SHARED:
            for key in match.keys:
                for other in match.keys:
                    if other != key:
                        plan.match(key, f"{record(other)} here, on number")

    # Quo contacts the system didn't make, with the same number or email.
    checks = []
    for contact, row in to_check:
        phone = contact.phone if shown_by.get(contact.key, contact.key) == contact.key else ""
        phone = phone if phone and (row is None or not row.quo_id or row.checked.get("phone") != digest(phone)) else ""
        email = contact.email.lower() if contact.email and (
            row is None or not row.quo_id or row.checked.get("email") != digest(contact.email)) else ""
        if phone or email:
            checks.append((contact, row, phone, email))
    if search and checks:
        others = quo_target.search(phones=sorted({phone for _, _, phone, _ in checks if phone}),
                                   emails=sorted({email for _, _, _, email in checks if email}))
        removed = sync.removed_ids(other.quo_id for other in others)
        others = [other for other in others if not sync.not_a_match(other, removed)]
        for contact, row, phone, email in checks:
            decided = sync.decided_ids(row) if row is not None and row.pk else set()
            for other in others:
                if other.quo_id in decided or (row is not None and other.quo_id == row.quo_id):
                    continue
                on = [name for name, hit in (("number", phone and phone in other.numbers), ("email", email and email in other.emails)) if hit]
                if on:
                    plan.match(contact.key, quo_match_text(other.quo_id, other.name, " and ".join(on)))

    # What goes, apart from what waits for the owner.
    for contact, row in to_check:
        if contact.key in plan.matches:
            continue
        if row is None or not row.quo_id:
            plan.create.add(contact.key)
        elif row.sent_hash != contact.fingerprint():
            plan.update.add(contact.key)
    return plan
