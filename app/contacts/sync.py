"""The push to Quo's contacts (customer-contacts-in-quo.md, decision 0174),
run by the calendar worker, which holds QUO_API_KEY, and by
sync_quo_contacts for the first push. Nothing happens while
QUO_CONTACTS_SYNC is off.

1. refresh(): each customer the triggers marked (ContactChange) is looked at
   again. Each of its contacts' content is worked out (contacts.content);
   one whose hash differs from what was last sent is marked waiting. A
   contact whose record is gone, or became a test record, is marked for
   removal. Records here that share a number are grouped, and a group the
   owner hasn't decided holds its contacts back.
2. push(): each waiting contact is sent, a few each pass, paced. Before a
   contact is created, or a number or email added to one, Quo is searched
   for contacts the system didn't make with that number or email; any
   match the owner hasn't decided holds it back, on Alerts.
3. A failure is tried again after 1 minute, doubling, at most 6 hours.
   A write (a contact or property create, change or delete) that Quo
   answers with 5xx is different: Quo answers 500 to a value it won't
   take, so it is tried GIVE_UP_AFTER times, SERVER_ERROR_WAIT apart, and
   then the contact is Failed with the reason and waits, with one System
   item on Alerts, until it changes or the owner tries again. A create is
   safe to repeat: Quo refuses a second one with the same externalId (409).
4. Every night at NIGHTLY_AT every customer is looked at again, so a
   record whose content drifted from what was sent goes again.

Nothing here uses Quo's contact list (GET /contacts), which answers 500:
a contact is found by search, by externalId, number or email. A Quo
contact the system made is never a match, by its source or, once deleted,
by RemovedQuoContact. A record with no number has no contact
(contacts.content), and a second contact on its customer's own number is
named on the customer's contact, not grouped with it.

Only one process pushes at a time (a PostgreSQL advisory lock). Nothing
here logs a name, number, email or address: only counts and record IDs.
"""

import datetime
import logging
from contextlib import contextmanager
from dataclasses import dataclass, field

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from customers.models import Customer, SecondContact
from messaging import quo

from . import content, quo_target
from .content import digest
from .models import ContactChange, QuoContact, QuoMatch, RemovedQuoContact, SyncState

log = logging.getLogger(__name__)

PASS_EVERY = datetime.timedelta(seconds=30)
NIGHTLY_AT = datetime.time(3, 0)
FIRST_WAIT, LONGEST_WAIT = 60, 6 * 3600
# A write Quo answers with 5xx: three tries, 8 hours apart, over a day.
GIVE_UP_AFTER = 3
SERVER_ERROR_WAIT = datetime.timedelta(hours=8)
# How many marked customers one pass looks at, and how many contacts it sends.
REFRESH_BATCH = 200
SEND_BATCH = 10
LOCK_ID = 174_0001

Status = QuoContact.Status
Choice = QuoMatch.Choice


def enabled():
    return settings.QUO_CONTACTS_SYNC == "on"


def can_send():
    return enabled() and bool(settings.QUO_API_KEY)


@contextmanager
def lock():
    """True when this process holds the push; False when another does."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_ID])
        held = cursor.fetchone()[0]
    try:
        yield held
    finally:
        if held:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK_ID])


def mark(customer_ids, now=None):
    """Mark customers to look at again, as the triggers do."""
    now = now or timezone.now()
    for customer_id in set(customer_ids):
        ContactChange.objects.update_or_create(customer_id=customer_id, defaults={"marked_at": now})


def customer_of_key(key):
    kind, _, pk = key.partition(":")
    if kind == "customer":
        return int(pk)
    return SecondContact.objects.filter(pk=int(pk)).values_list("customer_id", flat=True).first()


# Shared numbers ---------------------------------------------------------------


def number_group(phone):
    """The keys of every record here, not a test record and not kept out,
    that has this number. A second contact on its own customer's number is
    left out: it is named on the customer's contact, not a collision."""
    keys = [content.customer_key(pk) for pk in Customer.objects.filter(
        mobile=phone, is_test=False, keep_out_of_quo=False).values_list("pk", flat=True)]
    keys += [content.second_contact_key(pk) for pk in SecondContact.objects.filter(
        phone=phone, customer__is_test=False, customer__keep_out_of_quo=False).exclude(
        customer__mobile=phone).values_list("pk", flat=True)]
    return sorted(keys)


def shared_key(phone, keys):
    return f"shared:{digest(phone)[:20]}:{digest(','.join(keys))[:20]}"


def shared_match(phone, keys, create=True):
    match_key = shared_key(phone, keys)
    if not create:
        return match_key, QuoMatch.objects.filter(match_key=match_key).first()
    match, _ = QuoMatch.objects.get_or_create(match_key=match_key, defaults={
        "kind": QuoMatch.Kind.SHARED, "keys": keys, "customer_id": customer_of_key(keys[0]) or 0, "matched_on": "number"})
    return match_key, match


def apply_group(contact, create=True):
    """(group key, held) for the contact's number. A decided group that gave
    the number to another record takes it off this contact."""
    if not contact.phone:
        return "", False
    keys = number_group(contact.phone)
    if len(keys) < 2:
        return "", False
    match_key, match = shared_match(contact.phone, keys, create)
    if match is None or match.is_open:
        return match_key, True
    if match.chosen_key != contact.key:
        contact.phone = ""
    return match_key, False


def regroup(old_key, new_key, skip_customer):
    """A contact joined or left a group: the group's other records are
    looked at again, and an undecided match for a group that no longer is
    goes away."""
    others = set()
    for match_key in {old_key, new_key} - {""}:
        match = QuoMatch.objects.filter(match_key=match_key).first()
        if match is None:
            continue
        for key in match.keys:
            customer_id = customer_of_key(key)
            if customer_id and customer_id != skip_customer:
                others.add(customer_id)
    if old_key and old_key != new_key:
        QuoMatch.objects.filter(match_key=old_key, choice="").delete()
    mark(others)


# Refresh ----------------------------------------------------------------------


def refresh(now=None, limit=REFRESH_BATCH):
    """Look at the marked customers again. Returns how many."""
    now = now or timezone.now()
    changes = list(ContactChange.objects.order_by("marked_at")[:limit])
    for change in changes:
        with transaction.atomic():
            refresh_customer(change.customer_id, now)
            ContactChange.objects.filter(customer_id=change.customer_id, marked_at=change.marked_at).delete()
    return len(changes)


def refresh_customer(customer_id, now=None):
    customer, contacts = content.contacts_of_id(customer_id)
    keys = [contact.key for contact in contacts]
    rows = {row.key: row for row in QuoContact.objects.filter(Q(customer_id=customer_id) | Q(key__in=keys))}
    kept_out = bool(customer and customer.keep_out_of_quo)
    for contact in contacts:
        row = rows.get(contact.key) or QuoContact(key=contact.key, kind=contact.kind, record_id=contact.record_id)
        row.customer_id = contact.customer_id
        if kept_out:
            if row.group_key:
                regroup(row.group_key, "", customer_id)
                row.group_key = ""
            row.status = Status.KEPT_OUT
            row.save()
            continue
        group_key, held = apply_group(contact)
        if group_key != row.group_key:
            regroup(row.group_key, group_key, customer_id)
            row.group_key = group_key
        new_hash = contact.fingerprint()
        changed = new_hash != row.content_hash
        row.content_hash = new_hash
        if row.pk:
            # A match found for a number or email the record no longer has
            # no longer applies.
            current = {digest(value) for value in (contact.phone, contact.email.lower()) if value}
            for match in row.matches.filter(kind=QuoMatch.Kind.QUO, choice=""):
                if not set(match.value_hashes) & current:
                    match.delete()
        if held or (row.pk and row.matches.filter(choice="").exists()):
            row.status = Status.NEEDS_CHOICE
        elif row.content_hash != row.sent_hash or not row.quo_id:
            if changed or row.status not in (Status.FAILED,):
                row.status, row.attempts, row.next_try_at = Status.WAITING, 0, None
                row.server_errors, row.gave_up_at = 0, None
        else:
            row.status = Status.IN_QUO
        row.save()
    for key, row in rows.items():
        if key in keys or row.customer_id != customer_id:
            continue
        if row.group_key:
            regroup(row.group_key, "", customer_id)
        if row.quo_id:
            if row.status != Status.REMOVING:
                row.status, row.attempts, row.next_try_at, row.server_errors, row.gave_up_at = Status.REMOVING, 0, None, 0, None
            row.group_key = ""
            row.save()
        else:
            row.delete()


# Push -------------------------------------------------------------------------


@dataclass
class Report:
    sent: list = field(default_factory=list)
    removed: list = field(default_factory=list)
    held: list = field(default_factory=list)
    failed: list = field(default_factory=list)
    refreshed: int = 0

    def line(self):
        """Counts and customer IDs only."""
        parts = [f"{len(self.sent)} sent", f"{len(self.removed)} removed", f"{len(self.held)} need a choice", f"{len(self.failed)} failed"]
        ids = sorted(set(self.failed))
        return ", ".join(parts) + (f" (failed customer IDs: {', '.join(map(str, ids))})" if ids else "")

    @property
    def anything(self):
        return bool(self.sent or self.removed or self.held or self.failed)


def due(now):
    return QuoContact.objects.filter(status__in=[Status.WAITING, Status.FAILED, Status.REMOVING], gave_up_at__isnull=True).filter(
        Q(next_try_at__isnull=True) | Q(next_try_at__lte=now)).order_by("next_try_at", "updated_at")


def given_up():
    """Contacts the worker stopped trying after Quo answered 5xx to a write
    GIVE_UP_AFTER times."""
    return QuoContact.objects.filter(gave_up_at__isnull=False, status__in=[Status.FAILED, Status.REMOVING])


def try_again():
    """The owner's Try again: every given-up contact goes on the next pass.
    Returns how many."""
    return given_up().update(gave_up_at=None, server_errors=0, attempts=0, next_try_at=None)


def push(now=None, limit=SEND_BATCH, report=None):
    now = now or timezone.now()
    report = report or Report()
    for row in list(due(now)[:limit]):
        try:
            if row.status == Status.REMOVING:
                remove(row)
                report.removed.append(row.customer_id)
            elif send(row, now):
                report.sent.append(row.customer_id)
            elif QuoContact.objects.filter(pk=row.pk, status=Status.NEEDS_CHOICE).exists():
                report.held.append(row.customer_id)
        except quo.QuoError as error:
            fail(row, error, now)
            report.failed.append(row.customer_id)
            if error.status == 401:
                break
    if report.sent or report.removed:
        SyncState.record(last_push_at=now)
    return report


def fail(row, error, now):
    row.attempts += 1
    row.last_error = quo_target.reason(error)
    if getattr(error, "write", False) and error.status is not None and error.status >= 500:
        # Quo answers 500 to a value it won't take, so this is no passing
        # hiccup: a few tries over a day, then wait for the owner.
        row.server_errors += 1
        if row.server_errors >= GIVE_UP_AFTER:
            row.gave_up_at, row.next_try_at = now, None
            row.last_error = f"{row.last_error[:150]}. Given up after {row.server_errors} tries"
        else:
            row.next_try_at = now + SERVER_ERROR_WAIT
    else:
        wait = min(FIRST_WAIT * 2 ** (row.attempts - 1), LONGEST_WAIT)
        row.next_try_at = now + datetime.timedelta(seconds=wait)
    if row.status != Status.REMOVING:
        row.status = Status.FAILED
    row.save()
    SyncState.record(last_error=row.last_error, last_error_at=now)
    log.warning("Quo contact for customer %s failed (try %s): %s", row.customer_id, row.attempts, row.last_error)


def current_contact(row):
    customer, contacts = content.contacts_of_id(row.customer_id)
    for contact in contacts:
        if contact.key == row.key:
            return customer, contact
    return customer, None


def send(row, now):
    """Create or update the row's contact in Quo. Returns True when sent;
    False when it was held back or is no longer to send."""
    customer, contact = current_contact(row)
    if contact is None or customer.keep_out_of_quo:
        refresh_customer(row.customer_id, now)
        return False
    group_key, held = apply_group(contact)
    if held or group_key != row.group_key or row.matches.filter(choice="").exists():
        refresh_customer(row.customer_id, now)
        return False
    if find_matches(row, contact):
        row.status = Status.NEEDS_CHOICE
        row.save()
        return False
    if not row.quo_id:
        create(row, contact)
    else:
        try:
            quo_target.update(row.quo_id, quo_target.fields(contact))
        except quo.QuoError as error:
            if error.status != 404:
                raise
            # Deleted in Quo: made again, as the system's own, after a
            # fresh look for matches.
            forget(row.quo_id)
            row.quo_id, row.properties, row.linked, row.linked_from, row.checked, row.adopt = "", {}, False, {}, {}, False
            row.save()
            return send(row, now)
    reconcile(row, contact)
    row.sent_hash = row.content_hash = contact.fingerprint()
    row.status, row.attempts, row.next_try_at, row.last_error, row.synced_at = Status.IN_QUO, 0, None, "", now
    row.adopt, row.server_errors, row.gave_up_at = False, 0, None
    note = " ".join(contact.left_out)[:200]
    if note and note != row.left_out:
        log.warning("Quo contact for customer %s was sent without something: %s", row.customer_id, note)
    row.left_out = note
    row.save()
    return True


def create(row, contact):
    try:
        row.quo_id = quo_target.create(contact)
        row.properties = {}
    except quo.QuoError as error:
        if error.status != 409:
            if error.lost:
                row.adopt = True
                row.save()
            raise
        # Made before, its answer lost: find it and carry on with it.
        row.quo_id = quo_target.find_own(contact.key)
        if not row.quo_id:
            raise
        row.adopt = True
        row.save()
        quo_target.update(row.quo_id, quo_target.fields(contact))
    row.save()


# Matches in Quo ------------------------------------------------------------------


def decided_ids(row):
    return set(QuoMatch.objects.filter(contact=row).exclude(choice="").values_list("quo_id", flat=True))


def forget(quo_id):
    """A Quo contact the system made is gone: never a match."""
    if quo_id:
        RemovedQuoContact.objects.get_or_create(quo_id=quo_id)


def removed_ids(quo_ids):
    return set(RemovedQuoContact.objects.filter(quo_id__in=list(quo_ids)).values_list("quo_id", flat=True))


def not_a_match(other, removed):
    """A Quo contact never taken for a match: one the system made, by its
    source, or one it made and since deleted."""
    return other.ours or other.quo_id in removed


def find_matches(row, contact):
    """Search Quo before creating the contact, or adding a number or email
    to it. Returns the open matches, made now or before."""
    checks = {}
    if contact.phone and (not row.quo_id or row.checked.get("phone") != digest(contact.phone)):
        checks["phone"] = contact.phone
    if contact.email and (not row.quo_id or row.checked.get("email") != digest(contact.email)):
        checks["email"] = contact.email
    if not checks:
        return []
    found = quo_target.search(phones=[checks["phone"]] if "phone" in checks else [],
                              emails=[checks["email"]] if "email" in checks else [])
    decided = decided_ids(row)
    removed = removed_ids(other.quo_id for other in found)
    opened = []
    for other in found:
        if not_a_match(other, removed) or other.quo_id == row.quo_id or other.quo_id in decided:
            continue
        on = [name for name, value in (("number", checks.get("phone")), ("email", checks.get("email")))
              if value and (value in other.numbers or value.lower() in other.emails)]
        hashes = [digest(checks["phone"])] if "number" in on else []
        hashes += [digest(checks["email"].lower())] if "email" in on else []
        if not row.pk:
            row.save()
        match, _ = QuoMatch.objects.get_or_create(match_key=f"quo:{row.key}:{other.quo_id}", defaults={
            "kind": QuoMatch.Kind.QUO, "contact": row, "customer_id": row.customer_id, "quo_id": other.quo_id,
            "read_only": other.read_only, "theirs": {**other.shown(), "externalId": other.external_id},
            "matched_on": " and ".join(on) or "number", "value_hashes": hashes})
        if match.is_open:
            opened.append(match)
    if not opened:
        row.checked = {**row.checked, **{name: digest(value) for name, value in checks.items()}}
        row.save()
    return opened


# Properties ---------------------------------------------------------------------


def same_value(slot, one, other):
    if slot == quo_target.PHONE:
        return quo_target.digits(one) == quo_target.digits(other)
    if slot == quo_target.EMAIL:
        return str(one).strip().lower() == str(other).strip().lower()
    return str(one).strip() == str(other).strip()


def adoptable(row, existing, slot, name, value, used):
    """For a contact the system made, a property of its own whose answer was
    lost (same name and value): its ID. For a linked contact, a property
    the owner's contact already has with this value: "" (kept, never
    managed, nothing added)."""
    for item in existing:
        item_id = item.get("id")
        if not item_id or item_id in used:
            continue
        if not same_value(slot, quo_target.property_value(item), value):
            continue
        if row.linked:
            if slot in (quo_target.PHONE, quo_target.EMAIL) or item.get("name") == name:
                return ""
        elif item.get("name") == name:
            used.add(item_id)
            return item_id
    return None


def reconcile(row, contact):
    """Add, change or remove the properties the system manages, and nothing
    else. Progress is saved after each call."""
    wanted = quo_target.values(contact)
    existing = quo_target.list_properties(row.quo_id) if row.adopt else None
    used = set()
    for slot in quo_target.SLOTS:
        have = list(row.properties.get(slot, []))
        want = wanted[slot]
        result = []
        for index in range(max(len(have), len(want))):
            held = have[index] if index < len(have) else None
            wish = want[index] if index < len(want) else None
            if wish is None:
                if held and held.get("id"):
                    quo_target.delete_property(row.quo_id, held["id"])
                save_slot(row, slot, result + have[index + 1:])
                continue
            kind, name, value = wish
            value_hash = digest(value)
            if held and held.get("hash") == value_hash:
                result.append(held)
                continue
            if held and held.get("id"):
                try:
                    quo_target.update_property(row.quo_id, held["id"], value)
                    result.append({"id": held["id"], "hash": value_hash})
                    save_slot(row, slot, result + have[index + 1:])
                    continue
                except quo.QuoError as error:
                    if error.status != 404:
                        raise
            if existing is not None:
                found = adoptable(row, existing, slot, name, value, used)
                if found is not None:
                    result.append({"id": found, "hash": value_hash})
                    save_slot(row, slot, result + have[index + 1:])
                    continue
            property_id = add(row, slot, kind, name, value)
            result.append({"id": property_id, "hash": value_hash})
            save_slot(row, slot, result + have[index + 1:])
        save_slot(row, slot, result)


def add(row, slot, kind, name, value):
    try:
        return quo_target.add_property(row.quo_id, kind, name, value)
    except quo.QuoError as error:
        if error.lost:
            row.adopt = True
            row.save()
        raise


def save_slot(row, slot, items):
    row.properties = {**row.properties, slot: items}
    row.save(update_fields=["properties", "adopt", "updated_at"])


# Removing -------------------------------------------------------------------------


def remove(row):
    """The record is gone here: delete the contact the system made, or
    unlink the one the owner linked, giving back its own source and
    externalId and leaving everything on it."""
    if row.quo_id:
        if row.linked:
            before = row.linked_from or {}
            try:
                quo_target.update(row.quo_id, {"source": before.get("source") or None, "externalId": before.get("externalId") or None})
            except quo.QuoError as error:
                if error.status == 400:
                    # Quo wouldn't take its old source back: clear both, so
                    # it is never taken for one of the system's own.
                    quo_target.update(row.quo_id, {"source": None, "externalId": None})
                elif error.status != 404:
                    raise
        else:
            quo_target.delete(row.quo_id)
            forget(row.quo_id)
    row.delete()


# Owner's choices ------------------------------------------------------------------


class ChoiceError(ValueError):
    pass


def choices_for(match):
    """[(choice, label)] the match offers."""
    if match.kind == QuoMatch.Kind.SHARED:
        return [(Choice.SHOWS_NUMBER, "Quo shows this one")]
    offered = [] if match.read_only else [(Choice.LINK, "Link and update")]
    return offered + [(Choice.SEPARATE, "Create a separate contact"), (Choice.KEEP_OUT, "Keep out of Quo")]


@transaction.atomic
def decide(match, choice, user, chosen_key=""):
    """Record the owner's choice. The worker does the rest on its next pass."""
    match = QuoMatch.objects.select_for_update().get(pk=match.pk)
    if not match.is_open:
        raise ChoiceError("This match has already been decided.")
    if choice not in [value for value, _ in choices_for(match)]:
        raise ChoiceError("Choose one of the choices offered.")
    affected = {match.customer_id}
    if match.kind == QuoMatch.Kind.SHARED:
        if chosen_key not in match.keys:
            raise ChoiceError("Pick which record Quo shows.")
        match.chosen_key = chosen_key
        affected |= {customer_of_key(key) for key in match.keys} - {None}
    else:
        row = match.contact
        if choice == Choice.LINK:
            if row.quo_id and row.quo_id != match.quo_id:
                raise ChoiceError("This record is already in Quo as its own contact. Create a separate contact, or keep it out.")
            if QuoContact.objects.filter(quo_id=match.quo_id).exclude(pk=row.pk).exists():
                raise ChoiceError("That Quo contact is already linked to another record.")
            theirs = match.theirs or {}
            row.quo_id, row.linked, row.adopt, row.properties, row.sent_hash = match.quo_id, True, True, {}, ""
            row.linked_from = {"source": theirs.get("source", ""), "externalId": theirs.get("externalId", "")}
            row.status = Status.WAITING
            row.save()
        elif choice == Choice.KEEP_OUT:
            customer = Customer.objects.filter(pk=match.customer_id).first()
            if customer is not None and not customer.keep_out_of_quo:
                customer.keep_out_of_quo = True
                customer._change_reason = "Keep out of Quo, chosen on a Quo contact match"
                customer.save(update_fields=["keep_out_of_quo"])
    match.choice, match.decided_by, match.decided_at = choice, user, timezone.now()
    # The other contact's details were only for the owner to compare.
    match.theirs = {"source": (match.theirs or {}).get("source", "")} if match.kind == QuoMatch.Kind.QUO else {}
    match.save()
    mark(affected)
    return match


# The worker's pass and the nightly check --------------------------------------------------


def publish(now):
    SyncState.record(worker_seen_at=now, sync_on=enabled(), has_key=bool(settings.QUO_API_KEY))


def nightly_due(now, state=None):
    state = state or SyncState.get()
    local = timezone.localtime(now)
    if local.time() < NIGHTLY_AT:
        return False
    return state.nightly_at is None or timezone.localtime(state.nightly_at).date() < local.date()


def nightly(now):
    """Look at every customer again, and try failed contacts at once."""
    mark(Customer.objects.filter(is_test=False).values_list("pk", flat=True), now)
    mark(QuoContact.objects.values_list("customer_id", flat=True), now)
    # Not one Quo answered 5xx: its tries stay spread over the day.
    QuoContact.objects.filter(status=Status.FAILED, server_errors=0).update(next_try_at=None)
    SyncState.record(nightly_at=now)


def run_pass(now=None):
    """The worker's pass: None when the sync is off, has no key or another
    process holds it; otherwise a Report."""
    now = now or timezone.now()
    publish(now)
    if not can_send():
        return None
    with lock() as held:
        if not held:
            return None
        if nightly_due(now):
            nightly(now)
        report = Report(refreshed=refresh(now))
        return push(now, report=report)
