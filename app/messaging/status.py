"""Whether texting through Quo works, as the services that hold the Quo
secrets see it, for the control app, which holds neither (decision 0135).

- Sending: the calendar worker, which holds QUO_API_KEY, checks at its start
  and every CHECK_EVERY by looking up the from number in Quo (GET
  /phone-numbers, a read that sends nothing) and records whether it has the
  key, the result and the time.
- The webhook: the public service, which holds QUO_WEBHOOK_SECRET, records
  for each delivery whether its signature verified, and when. Never the body.

What is recorded is only times, yes or no, and a short reason: Quo's HTTP
status and title, or the signature check's own words. Never a secret, part
of one, a phone number or a text's words.

Readings: the Texts screen shows them, and a stale one goes on "needs you":
sending not checked for STALE (the worker has stopped), a key Quo refuses or
can't be reached with, or a text sent STALE ago with no verified webhook
delivery since.
"""

import datetime
import logging
from dataclasses import dataclass

from django.conf import settings
from django.db.models import Max
from django.utils import timezone

from . import quo
from .models import Message, QuoStatus

log = logging.getLogger(__name__)

CHECK_EVERY = datetime.timedelta(minutes=15)
STALE = datetime.timedelta(minutes=30)


def row():
    return QuoStatus.objects.get_or_create(pk=1)[0]


def record(**fields):
    """Update only these fields, so the worker and the public service never
    overwrite each other's."""
    row()
    QuoStatus.objects.filter(pk=1).update(**fields)


# Sending (the calendar worker) ---------------------------------------------


def check_sending(now=None):
    """Look up the from number in Quo and record the result. Returns the
    error, or "" when the key works."""
    now = now or timezone.now()
    has_key = bool(settings.QUO_API_KEY)
    if not has_key:
        error = "No Quo key: the QUO_API_KEY secret is missing or empty."
    elif not settings.QUO_FROM_NUMBER:
        error = "No from number: QUO_FROM_NUMBER isn't set."
    else:
        try:
            # Not phone_number_id, which is asked once per process: this
            # must reach Quo each time to prove the key still works.
            answer = quo.call("GET", "/phone-numbers", params={"phoneNumber": quo.e164(settings.QUO_FROM_NUMBER)})
            found = any(number.get("phoneNumber") == quo.e164(settings.QUO_FROM_NUMBER) for number in answer.get("data") or [])
            error = "" if found else "The from number isn't in this Quo workspace."
        except quo.QuoError as failure:
            error = (f"Quo answered {failure.status}" if failure.status else "No answer from Quo") + (f": {failure.title}" if failure.title else "")
            # Quo's words, in case they ever repeated the key back.
            error = error.replace(settings.QUO_API_KEY, "[the key]")
    fields = {"has_key": has_key, "sending_checked_at": now, "sending_ok": not error, "sending_error": error[:200]}
    if not error:
        fields["sending_ok_at"] = now
    record(**fields)
    return error


# The webhook (the public service) ------------------------------------------


def webhook_verified(now=None):
    record(webhook_verified_at=now or timezone.now())


def webhook_refused(reason, now=None):
    """reason is the signature check's own words, such as "signature doesn't
    match": never a header, the secret or the body."""
    record(webhook_failed_at=now or timezone.now(), webhook_failure=str(reason)[:60])


# Readings (the control app) ------------------------------------------------


def when(moment, now=None):
    """'9:15 AM' today, 'Wed Nov 25, 9:15 AM' another day, Eastern."""
    local = timezone.localtime(moment)
    today = timezone.localtime(now or timezone.now()).date()
    return f"{local:%-I:%M %p}" if local.date() == today else f"{local:%a %b} {local.day}, {local:%-I:%M %p}"


@dataclass
class Reading:
    ok: bool
    text: str


def sending(now=None, status=None):
    now = now or timezone.now()
    status = status or row()
    last_working = f"Last seen working {when(status.sending_ok_at, now)}." if status.sending_ok_at else "Never seen working."
    if status.sending_checked_at is None:
        return Reading(False, "Not checked yet: the calendar worker hasn't reported. Texts stay queued until it does.")
    if now - status.sending_checked_at > STALE:
        return Reading(False, f"No check since {when(status.sending_checked_at, now)}: the calendar worker may have stopped, "
                              f"so texts stay queued. {last_working}")
    if not status.sending_ok:
        return Reading(False, f"{status.sending_error} Texts stay queued. Checked {when(status.sending_checked_at, now)}. {last_working}")
    return Reading(True, f"Ready (checked {when(status.sending_checked_at, now)})")


def webhook(now=None, status=None):
    now = now or timezone.now()
    status = status or row()
    verified, failed = status.webhook_verified_at, status.webhook_failed_at
    if failed and (verified is None or failed > verified):
        before = f"Last verified {when(verified, now)}." if verified else "None has verified yet."
        return Reading(False, f"The last one failed its signature check ({status.webhook_failure}, {when(failed, now)}). {before}")
    if verified is None:
        return Reading(True, "None received yet.")
    return Reading(True, f"Last verified {when(verified, now)}")


def webhook_overdue(now=None, status=None):
    """The newest text sent more than STALE ago with no verified webhook
    delivery since it was sent, or None. Quo reports every sent text's
    delivery, so a verified one should follow each send."""
    now = now or timezone.now()
    status = status or row()
    last_sent = Message.objects.filter(
        direction=Message.Direction.OUTBOUND, sent_at__lt=now - STALE,
    ).aggregate(last=Max("sent_at"))["last"]
    if last_sent is None or (status.webhook_verified_at and status.webhook_verified_at >= last_sent):
        return None
    return last_sent


@dataclass
class Problem:
    kind: str
    when: datetime.datetime
    title: str
    detail: str


def problems(now=None):
    """[Problem] for "needs you": sending stale or refused while there is a
    key, and the webhook overdue. Before the key exists the Texts screen says
    so, and nothing is listed: setting up isn't something gone wrong."""
    now = now or timezone.now()
    status = row()
    found = []
    reading = sending(now, status)
    if status.sending_checked_at is not None and not reading.ok and (status.has_key or now - status.sending_checked_at > STALE):
        found.append(Problem("texts_sending", status.sending_checked_at, "Texts can't be sent", reading.text))
    overdue = webhook_overdue(now, status)
    if overdue:
        found.append(Problem(
            "texts_webhook", overdue + STALE, "No delivery updates from Quo",
            f"A text sent {when(overdue, now)} has no verified webhook delivery since. {webhook(now, status).text}"
            " Replies and STOP may not be arriving either.",
        ))
    return found
