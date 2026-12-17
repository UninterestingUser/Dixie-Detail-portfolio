"""Customer contacts in Quo (customer-contacts-in-quo.md, decision 0174): a
one-way push from the database to Quo's contacts. Nothing here is ever read
back into a customer record.

- ContactChange: a customer whose contacts may hold something new, written
  by PostgreSQL triggers (migration 0001) whenever a customer, second
  contact, address or vehicle changes in a way a contact shows, from any
  path: a screen, a website booking, quiet matching, a Customer matches
  choice, the importer, a bulk update or a delete.
- QuoContact: one per contact the system pushes (a customer, or a second
  contact), with its Quo contact ID, a hash of what was last sent, the Quo
  IDs of the properties it created, its status and its last error.
- QuoMatch: a choice for the owner, on Alerts: a Quo contact the system
  didn't make with the same number or email, or two records here with the
  same number.
- SyncState: one row the worker publishes for the control app, which holds
  no Quo key.

No name, number, email or address is stored here, only hashes, IDs and,
while a match waits for the owner, the other Quo contact's details to show
side by side; they are cleared once the owner decides.
"""

from django.conf import settings
from django.db import models


class ContactChange(models.Model):
    """A customer to look at again. No foreign key: a deleted customer's
    row must stay, so its contacts are removed from Quo."""

    customer_id = models.BigIntegerField(primary_key=True)
    marked_at = models.DateTimeField()

    def __str__(self):
        return f"customer {self.customer_id}"


class QuoContact(models.Model):
    class Kind(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        SECOND_CONTACT = "second-contact", "Second contact"

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting"
        IN_QUO = "in_quo", "In Quo"
        NEEDS_CHOICE = "needs_choice", "Needs your choice"
        KEPT_OUT = "kept_out", "Kept out of Quo"
        FAILED = "failed", "Failed"
        # The record is gone here (or became a test record): the contact
        # the system made is deleted in Quo, one the owner linked unlinked.
        REMOVING = "removing", "Being removed from Quo"

    # "customer:12" or "second-contact:5", Quo's externalId.
    key = models.CharField(max_length=40, unique=True)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    record_id = models.BigIntegerField()
    # No foreign key, so the row outlives the customer until Quo is told.
    customer_id = models.BigIntegerField(db_index=True)
    quo_id = models.CharField(max_length=80, blank=True)
    # The owner chose "Link and update" for a Quo contact the system didn't
    # make: it is unlinked, never deleted, when the record goes. linked_from
    # holds that contact's own source and externalId, put back then.
    linked = models.BooleanField(default=False)
    linked_from = models.JSONField(default=dict, blank=True)
    # The properties the system created or adopted, by slot ("phone",
    # "email", "address", "vehicles"): [{"id": Quo's ID or "", "hash": the
    # value's hash}]. An empty id is a value the contact already had in a
    # property the system doesn't manage, so none was added.
    properties = models.JSONField(default=dict, blank=True)
    # List the contact's properties before adding any: an answer was lost,
    # or the contact was just linked.
    adopt = models.BooleanField(default=False)
    # The phone number and email last checked against Quo for matches, as
    # hashes, so a match is looked for only before one is added.
    checked = models.JSONField(default=dict, blank=True)
    # The shared-number match its number belongs to (QuoMatch.match_key), or
    # "" when no other record here has the number.
    group_key = models.CharField(max_length=200, blank=True)
    sent_hash = models.CharField(max_length=64, blank=True)
    # What it holds now, as last worked out, and whether that has been sent.
    content_hash = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.WAITING)
    last_error = models.CharField(max_length=200, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    # Writes Quo answered with 5xx in a row. Quo answers 500 to a value it
    # won't take, so after GIVE_UP_AFTER (contacts.sync) the contact waits,
    # Failed, until it changes or the owner tries again.
    server_errors = models.PositiveIntegerField(default=0)
    gave_up_at = models.DateTimeField(null=True, blank=True)
    # What was left out of the last send and why, such as a page link longer
    # than Quo takes. No personal details.
    left_out = models.CharField(max_length=200, blank=True)
    next_try_at = models.DateTimeField(null=True, blank=True)
    synced_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["status", "next_try_at"])]

    def __str__(self):
        return self.key


class QuoMatch(models.Model):
    """A choice for the owner before a contact goes to Quo."""

    class Kind(models.TextChoices):
        # A Quo contact the system didn't make has the same number or email.
        QUO = "quo", "A contact already in Quo"
        # Two records here have the same number.
        SHARED = "shared", "Two records with one number"

    class Choice(models.TextChoices):
        LINK = "link", "Link and update"
        SEPARATE = "separate", "Create a separate contact"
        KEEP_OUT = "keep_out", "Keep out of Quo"
        # For a shared number: this record's contact shows the number.
        SHOWS_NUMBER = "shows_number", "Quo shows this one"

    kind = models.CharField(max_length=10, choices=Kind.choices)
    # QUO: the contact and the Quo contact it matched. SHARED: a hash of the
    # number and of every record that has it, so a new record sharing it
    # asks again and a decided group never comes back.
    match_key = models.CharField(max_length=200, unique=True)
    contact = models.ForeignKey(QuoContact, on_delete=models.CASCADE, null=True, blank=True, related_name="matches")
    customer_id = models.BigIntegerField(db_index=True)
    quo_id = models.CharField(max_length=80, blank=True)
    # Quo marks it read-only (synced from Google or another integration):
    # only a separate contact or keeping out is offered.
    read_only = models.BooleanField(default=False)
    # QUO: the Quo contact as found ({"name", "company", "numbers",
    # "emails", "source"}), to show beside the record; cleared on decision.
    theirs = models.JSONField(default=dict, blank=True)
    # SHARED: the contacts' keys that have the number.
    keys = models.JSONField(default=list, blank=True)
    # Why it matched: "number", "email" or both, and the hashes of the
    # number and email it matched, so a match for a number the record no
    # longer has goes away.
    matched_on = models.CharField(max_length=40, blank=True)
    value_hashes = models.JSONField(default=list, blank=True)
    choice = models.CharField(max_length=20, choices=Choice.choices, blank=True)
    # SHARED: the key whose contact shows the number.
    chosen_key = models.CharField(max_length=40, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.get_kind_display()} for customer {self.customer_id}"

    @property
    def is_open(self):
        return not self.choice


class RemovedQuoContact(models.Model):
    """A Quo contact the system made and has since deleted, or found
    deleted in Quo: never taken for a match, should search still return
    it."""

    quo_id = models.CharField(max_length=80, unique=True)
    removed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.quo_id


class SyncState(models.Model):
    """One row the calendar worker writes: the setting as it sees it, the
    last push and error, and the last nightly check. The control app reads
    it."""

    worker_seen_at = models.DateTimeField(null=True, blank=True)
    sync_on = models.BooleanField(default=False)
    has_key = models.BooleanField(default=False)
    last_push_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=200, blank=True)
    last_error_at = models.DateTimeField(null=True, blank=True)
    nightly_at = models.DateTimeField(null=True, blank=True)

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]

    @classmethod
    def record(cls, **fields):
        cls.get()
        cls.objects.filter(pk=1).update(**fields)

    def __str__(self):
        return "Quo contacts sync state"
