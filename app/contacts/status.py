"""What the control app shows about the Quo contacts sync (decision 0174),
from the database and the row the calendar worker publishes: the control
app holds no Quo key.

- On a customer page, one line for the customer and their second
  contacts: In Quo, updated <date>; Waiting; Needs your choice (linking to
  the Alerts item); Kept out of Quo; No number — not in Quo; or Failed
  with the reason, and, once the worker gave up, how it is tried again.
- On Admin: the setting, the last push, and how many are waiting, failed
  or need a choice.
"""

import datetime
from dataclasses import dataclass

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from core import formats

from .models import ContactChange, QuoContact, QuoMatch, SyncState

Status = QuoContact.Status
# The worker publishes every few seconds; this long without means it stopped.
STALE = datetime.timedelta(minutes=10)
NO_NUMBER = "No number — not in Quo."


@dataclass
class Line:
    state: str
    text: str
    url: str = ""
    warn: bool = False


def match_url(match):
    return reverse("quo-match", args=[match.pk])


def for_customer(customer):
    if settings.QUO_CONTACTS_SYNC != "on":
        return Line("off", "Not sent: the Quo contacts sync is off.")
    if customer.is_test:
        return Line("test", "A test record: never sent to Quo.")
    if customer.keep_out_of_quo:
        return Line("kept_out", "Kept out of Quo. Nothing about this customer or their second contacts is sent.")
    rows = list(QuoContact.objects.filter(customer_id=customer.pk))
    if not customer.mobile:
        # The customer isn't sent; second contacts with their own number are.
        rows = [row for row in rows if row.kind == QuoContact.Kind.SECOND_CONTACT and row.status != Status.REMOVING]
        if not rows:
            return Line("no_number", NO_NUMBER)
        line = for_rows(customer, rows)
        line.text = f"{NO_NUMBER} Second contacts: {line.text}"
        return line
    return for_rows(customer, rows)


def for_rows(customer, rows):
    keys = [row.key for row in rows]
    match = QuoMatch.objects.filter(choice="", customer_id=customer.pk).first() or next(
        (found for found in QuoMatch.objects.filter(choice="", kind=QuoMatch.Kind.SHARED) if set(found.keys) & set(keys)), None)
    if match is not None:
        return Line("needs_choice", "Needs your choice", match_url(match), warn=True)
    failed = next((row for row in rows if row.status == Status.FAILED), None)
    if failed is not None:
        then = ("It is tried again when this customer changes, or from Admin, Contacts in Quo." if failed.gave_up_at
                else "It is tried again.")
        return Line("failed", f"Failed: {failed.last_error or 'no reason given'}. {then}", warn=True)
    if ContactChange.objects.filter(customer_id=customer.pk).exists() or any(
            row.status in (Status.WAITING, Status.REMOVING, Status.NEEDS_CHOICE) for row in rows):
        return Line("waiting", "Waiting to be sent.")
    sent = [row.synced_at for row in rows if row.status == Status.IN_QUO and row.synced_at]
    if sent:
        return Line("in_quo", f"In Quo, updated {formats.short_date(timezone.localtime(max(sent)))}")
    return Line("waiting", "Waiting to be sent.")


@dataclass
class Summary:
    on: bool
    state: SyncState
    waiting: int
    failed: int
    needs_choice: int
    worker_problem: str

    @property
    def line(self):
        if not self.on:
            return "Off: nothing is sent to Quo"
        parts = [f"{self.waiting} waiting", f"{self.failed} failed", f"{self.needs_choice} need a choice"]
        last = f"last push {formats.short_when(self.state.last_push_at)}" if self.state.last_push_at else "no push yet"
        return f"On · {last} · " + ", ".join(parts)

    @property
    def warn(self):
        return self.on and bool(self.failed or self.needs_choice or self.worker_problem)


def summary(now=None):
    now = now or timezone.now()
    state = SyncState.get()
    on = settings.QUO_CONTACTS_SYNC == "on"
    problem = ""
    if on:
        if state.worker_seen_at is None or now - state.worker_seen_at > STALE:
            problem = "The calendar worker hasn't reported lately, so nothing is being sent."
        elif not state.sync_on:
            problem = "The calendar worker has the sync off: QUO_CONTACTS_SYNC differs between its container and this one."
        elif not state.has_key:
            problem = "The calendar worker has no Quo key (QUO_API_KEY), so nothing is sent."
    return Summary(
        on=on, state=state,
        waiting=QuoContact.objects.filter(status__in=[Status.WAITING, Status.REMOVING]).count()
        + ContactChange.objects.count(),
        failed=QuoContact.objects.filter(status=Status.FAILED).count(),
        needs_choice=QuoMatch.objects.filter(choice="").count(),
        worker_problem=problem,
    )
