"""The outbox (decision 0133): every outgoing text is a Message, queued in
the same transaction as what caused it, and sent by the calendar worker
(manage.py calendar_worker), which calls send_due every few seconds.

Before each send the worker checks, in order, and records the first that
stops it as the text's reason:

1. The mode (TEXTS_MODE): off sends nothing; test sends only to
   TEST_PHONE_NUMBERS; live sends to anyone who passes the rest.
2. The number hasn't replied STOP (OptOut).
3. Consent: the customer's latest appointment-text answer is yes. A reply
   to the customer's own HELP or START needs none.
4. The text is still wanted: a confirmation request only while its job is
   unconfirmed, a booking text only while its job is booked and ahead; a
   reminder only on the evening before, for the job's time as queued; an
   advance reminder only for the job's start as queued, while the job
   still qualifies (decision 0169); a review request only for a completed job, with its switch and the
   customer's 90 days (decision 0136); a payment link only while the job
   is owed something (decision 0144); a receipt only while its page
   exists (decision 0190).
5. No duplicate: the same kind for the same job with the same details
   goes once. A receipt is the exception: someone sends each one, and may
   send it again (decision 0190).
6. Quiet hours (TEXTS_QUIET_START to TEXTS_QUIET_END, Eastern), by the
   template's rule and the text's trigger (decision 0142): "wait" waits
   until they end; "send" goes at once; "customer" goes at once when the
   customer's own action caused it right then (their website booking or
   YES reply), and otherwise waits. A customer-caused text not sent within
   CUSTOMER_MOMENT of being queued (the worker was down) waits too.

Quo has no idempotency key, so a text is never sent twice this way: the
worker sends only a text it holds in the queued state; it records the
attempt before calling Quo; and when Quo's answer is lost (a timeout or a
server error) the next try first asks Quo whether a text with these words
went to the number since the attempt, and records it as sent if it did.
"""

import datetime
import hashlib
import json
import logging
from dataclasses import dataclass, field

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import quo, sms, templates
from .models import Message, OptOut

log = logging.getLogger(__name__)

# How long a worker holds a text it took.
CLAIM = datetime.timedelta(minutes=2)
# After a lost answer or a 429: wait 30 seconds, doubling, at most 15
# minutes, for up to MAX_ATTEMPTS tries (about 45 minutes), then fail.
FIRST_WAIT, LONGEST_WAIT, MAX_ATTEMPTS = 30, 15 * 60, 8
# A queued text this long past its due time goes on Alerts.
STUCK = datetime.timedelta(minutes=30)
# Margin before an attempt when asking Quo whether it went.
CLOCK_MARGIN = datetime.timedelta(minutes=1)
# How long a text the customer caused counts as "right then" in quiet hours.
CUSTOMER_MOMENT = datetime.timedelta(hours=1)


# Quiet hours ---------------------------------------------------------------


def parse_time(text):
    hours, minutes = text.split(":")
    return datetime.time(int(hours), int(minutes))


def quiet_hours():
    return parse_time(settings.TEXTS_QUIET_START), parse_time(settings.TEXTS_QUIET_END)


def in_quiet_hours(moment):
    start, end = quiet_hours()
    now = timezone.localtime(moment).time()
    if start == end:
        return False
    if start < end:
        return start <= now < end
    return now >= start or now < end


def quiet_hours_end(moment):
    """When the quiet hours moment falls in end, Eastern."""
    _, end = quiet_hours()
    local = timezone.localtime(moment)
    day = local.date() if local.time() < end else local.date() + datetime.timedelta(days=1)
    return timezone.make_aware(datetime.datetime.combine(day, end))


def first_due(moment, waits):
    return quiet_hours_end(moment) if waits and in_quiet_hours(moment) else moment


# Queueing ------------------------------------------------------------------


def fingerprint(key, details):
    return hashlib.sha256(json.dumps({"template": key, **details}, sort_keys=True, default=str).encode()).hexdigest()


def ready_body(text):
    """The text as it is queued and sent: curly quotes, apostrophes and
    dashes made plain in the whole message, filled-in details included, and
    nothing else changed (decision 0134). Accented GSM-7 letters stay, and a
    name with characters outside GSM-7 stays as written and goes as UCS-2.
    Its parts and encoding are recorded; a text is never blocked or
    shortened for its length."""
    body = sms.plain(text)[0]
    counted = sms.parts(body)
    return {"body": body, "parts": counted.count, "encoding": counted.encoding}


def queue(kind, *, customer, trigger, appointment=None, gift_card_sale=None, details=None, template_key=None, phone=None,
          schedule_key="", due=None, unconfirmed=False):
    """Queue one text of kind to the customer's mobile (or phone). Returns
    the Message, or None when there is no number to text.

    trigger is what caused it (Message.Trigger), recorded on the text; with
    the template's rule it decides whether it waits out quiet hours.

    The scheduler gives schedule_key, which makes the text once per job
    (decision 0136), and due, when it is free to go."""
    phone = phone or (customer.mobile if customer else "")
    if not phone:
        return None
    key = template_key or kind
    template = templates.get(key)
    details = details if details is not None else templates.booking_details(appointment)
    now = timezone.now()
    due = due or now
    due = first_due(due, template.rules.waits(trigger))
    return Message.objects.create(
        direction=Message.Direction.OUTBOUND, kind=kind, customer=customer, appointment=appointment,
        gift_card_sale=gift_card_sale, phone=phone,
        **ready_body(template.render(unconfirmed=unconfirmed, **details)), status=Message.Status.QUEUED,
        fingerprint=fingerprint(key, details), schedule_key=schedule_key,
        due_at=due, send_after=due if due > now else None, trigger=trigger,
    )


def resend(message):
    """Queue a failed or blocked text again, as a new text with the same
    words. Someone tapped Resend, so its trigger is staff: it goes at once
    unless its template waits for a text staff cause (decision 0142). The
    checks run again."""
    if not message.can_resend:
        raise ValueError("Only a text that failed or wasn't sent can be sent again.")
    now = timezone.now()
    return Message.objects.create(
        direction=Message.Direction.OUTBOUND, kind=message.kind, customer=message.customer,
        appointment=message.appointment, gift_card_sale=message.gift_card_sale, phone=message.phone, **ready_body(message.body), status=Message.Status.QUEUED,
        fingerprint=message.fingerprint, due_at=now, trigger=Message.Trigger.STAFF, resent_from=message,
    )


def stop_for_jobs(appointments, reason):
    """Texts still queued for these jobs are not sent: the jobs are going."""
    return stop(Message.objects.filter(appointment__in=appointments), reason)


def stop_for_sale(sale, reason):
    """The same for a gift card sale being deleted."""
    return stop(Message.objects.filter(gift_card_sale=sale), reason)


def stop(messages, reason):
    return messages.filter(direction=Message.Direction.OUTBOUND, status=Message.Status.QUEUED).update(
        status=Message.Status.BLOCKED, reason=reason, claimed_until=None)


# The checks ----------------------------------------------------------------


def template_for(message):
    """The fixed rules of the message's template: its consent and quiet hours."""
    try:
        return templates.rules_for(message.kind)
    except templates.TemplateError:
        return None


def mode_reason(message):
    if settings.TEXTS_MODE == "off":
        return "Texts are off (TEXTS_MODE is off)."
    if settings.TEXTS_MODE == "test" and message.phone not in settings.TEST_PHONE_NUMBERS:
        return "Test mode: only numbers on the test list get texts."
    return None


def opt_out_reason(message):
    out = OptOut.objects.filter(phone=message.phone, active=True).first()
    if out:
        return f"The number replied {out.keyword} on {timezone.localtime(out.changed_at):%b %-d, %Y}."
    return None


def consent_reason(message, template):
    from customers.models import Consent

    if template is not None and not template.needs_consent:
        return None
    if message.customer is None:
        return "No customer record for this number, so no consent."
    latest = message.customer.consents.filter(kind=Consent.Kind.APPOINTMENT).order_by("-recorded_at", "-id").first()
    if latest is None or latest.is_mistake:
        return "No appointment-text consent recorded."
    if not latest.granted:
        return f"Appointment-text consent withdrawn on {timezone.localtime(latest.recorded_at):%b %-d, %Y}."
    return None


def still_wanted_reason(message, now):
    from appointments.models import Appointment

    job = message.appointment
    kind = message.kind
    if kind in (Message.Kind.HELP_REPLY, Message.Kind.OPT_IN_REPLY):
        return None
    if kind == Message.Kind.PAYMENT_LINK and message.gift_card_sale_id:
        return "The gift card is paid for." if message.gift_card_sale.is_paid else None
    if job is None:
        return "The job is gone."
    if kind == Message.Kind.CONFIRMATION_REQUEST:
        if not job.is_unconfirmed:
            return "The job is no longer waiting to be confirmed."
    if kind in (Message.Kind.CONFIRMATION_REQUEST, Message.Kind.BOOKING_CONFIRMATION, Message.Kind.CHANGE_NOTICE):
        if job.status != Appointment.Status.BOOKED:
            return f"The job is {job.get_status_display().lower()}."
        if job.scheduled_start <= now:
            return "The job's time has passed."
    if kind == Message.Kind.CANCELLATION_NOTICE and job.status != Appointment.Status.CANCELED:
        return "The job is no longer canceled."
    if kind == Message.Kind.PAYMENT_LINK:
        from billing import payments

        if job.status == Appointment.Status.CANCELED:
            return "The job is canceled."
        if payments.balance(job) <= 0:
            return "The job is paid."
    if kind == Message.Kind.RECEIPT:
        from billing import receipts

        return receipts.text_unwanted(message, job)
    if kind == Message.Kind.REMINDER:
        from . import scheduled

        return scheduled.reminder_unwanted(message, job, now)
    if kind == Message.Kind.ADVANCE_REMINDER:
        from . import scheduled

        return scheduled.advance_unwanted(message, job, now)
    if kind == Message.Kind.REVIEW_REQUEST:
        from . import scheduled

        return scheduled.review_unwanted(message, job, now)
    return None


def duplicate_reason(message):
    if not (message.appointment_id or message.gift_card_sale_id) or not message.fingerprint or message.kind == Message.Kind.RECEIPT:
        return None
    same = Message.objects.filter(
        direction=Message.Direction.OUTBOUND, kind=message.kind, appointment_id=message.appointment_id,
        gift_card_sale_id=message.gift_card_sale_id, fingerprint=message.fingerprint,
    ).exclude(pk=message.pk)
    if same.filter(Q(status__in=[Message.Status.SENT, Message.Status.DELIVERED]) | Q(status=Message.Status.QUEUED, pk__lt=message.pk)).exists():
        return "Already sent with the same details."
    return None


@dataclass
class Verdict:
    """What the checks decided: block with a reason, wait until a time, or go."""

    reason: str = ""
    wait_until: datetime.datetime = None
    # A confirmation request that can't go means someone calls instead.
    call_instead: bool = False

    @property
    def go(self):
        return not self.reason and self.wait_until is None


def verdict(message, now):
    template = template_for(message)
    for reason in (mode_reason(message), opt_out_reason(message), consent_reason(message, template)):
        if reason:
            return Verdict(reason, call_instead=True)
    for reason in (still_wanted_reason(message, now), duplicate_reason(message)):
        if reason:
            return Verdict(reason)
    if in_quiet_hours(now) and waits_now(message, template, now):
        return Verdict(wait_until=quiet_hours_end(now))
    return Verdict()


def waits_now(message, template, now):
    """Whether the text waits out quiet hours: by its template's rule and
    its trigger, a text with no known template always waits, and one the
    customer caused counts as theirs only for CUSTOMER_MOMENT."""
    if template is None:
        return True
    trigger = message.trigger
    if trigger == Message.Trigger.CUSTOMER and message.created_at and now - message.created_at > CUSTOMER_MOMENT:
        trigger = Message.Trigger.SCHEDULER
    return template.waits(trigger)


# Outcomes ------------------------------------------------------------------


def after_undeliverable(message):
    """A confirmation request that can't reach the customer puts its job on
    Alerts at once, to call (decision 0112, review finding H1)."""
    if message.kind == Message.Kind.CONFIRMATION_REQUEST and message.appointment_id:
        from appointments import confirmation

        confirmation.call_instead(message.appointment)


def block(message, reason, call_instead=False):
    message.status, message.reason, message.claimed_until = Message.Status.BLOCKED, reason[:300], None
    message.save(update_fields=["status", "reason", "claimed_until", "unsure", "updated_at"])
    if call_instead:
        after_undeliverable(message)


def fail(message, reason, now=None):
    message.status, message.reason, message.claimed_until = Message.Status.FAILED, reason[:300], None
    message.failed_at = now or timezone.now()
    message.save(update_fields=["status", "reason", "claimed_until", "failed_at", "unsure", "updated_at"])
    after_undeliverable(message)


def mark_sent(message, provider_id, now):
    message.status, message.provider_message_id, message.sent_at = Message.Status.SENT, provider_id, now
    message.unsure, message.claimed_until, message.reason = False, None, ""
    message.save(update_fields=["status", "provider_message_id", "sent_at", "unsure", "claimed_until", "reason", "updated_at"])


def wait_after(attempts):
    return datetime.timedelta(seconds=min(FIRST_WAIT * 2 ** max(attempts - 1, 0), LONGEST_WAIT))


def try_later(message, now, unsure):
    if message.attempts >= MAX_ATTEMPTS:
        maybe = " It may have gone: check the conversation in Quo before sending it again." if unsure else ""
        fail(message, f"Quo didn't take it after {message.attempts} tries.{maybe}", now)
        return
    message.unsure, message.claimed_until = unsure, None
    message.send_after = now + wait_after(message.attempts)
    message.save(update_fields=["unsure", "claimed_until", "send_after", "updated_at"])


def record_quo_opt_out(phone, now):
    """Quo refused the text because the number opted out with Quo (Quo's
    opt-outs cover every number on the account)."""
    OptOut.objects.update_or_create(phone=phone, defaults={"active": True, "keyword": "STOP to Quo", "changed_at": now})


# The worker's pass ---------------------------------------------------------


@dataclass
class Report:
    sent: int = 0
    blocked: int = 0
    failed: int = 0
    waiting: int = 0
    errors: list = field(default_factory=list)

    def line(self):
        return f"{self.sent} sent, {self.blocked} not sent, {self.failed} failed, {self.waiting} waiting"


def claim(now, limit=20):
    with transaction.atomic():
        ids = list(
            Message.objects.filter(direction=Message.Direction.OUTBOUND, status=Message.Status.QUEUED)
            .filter(Q(send_after__isnull=True) | Q(send_after__lte=now))
            .filter(Q(claimed_until__isnull=True) | Q(claimed_until__lt=now))
            .order_by("created_at").select_for_update(skip_locked=True).values_list("pk", flat=True)[:limit]
        )
        Message.objects.filter(pk__in=ids).update(claimed_until=now + CLAIM)
    return ids


def can_send():
    return bool(settings.QUO_API_KEY and settings.QUO_FROM_NUMBER)


def send_due(now=None, report=None):
    """Check and send every due text. Without the Quo key or the business
    number a text that passes the checks stays queued."""
    report = report or Report()
    now = now or timezone.now()
    for pk in claim(now):
        message = Message.objects.select_related("customer", "appointment").get(pk=pk)
        try:
            handle(message, now, report)
        except Exception as error:  # noqa: BLE001 - one bad text never stops the rest
            log.exception("Text %s: sending failed", message.pk)
            report.errors.append(f"text {message.pk}: {type(error).__name__}")
            Message.objects.filter(pk=pk).update(claimed_until=None)
    return report


def handle(message, now, report):
    if message.status != Message.Status.QUEUED:
        return
    decided = verdict(message, now)
    if decided.reason:
        block(message, decided.reason, decided.call_instead)
        report.blocked += 1
        return
    if decided.wait_until:
        message.send_after = message.due_at = decided.wait_until
        message.claimed_until = None
        message.save(update_fields=["send_after", "due_at", "claimed_until", "updated_at"])
        report.waiting += 1
        return
    if not can_send():
        Message.objects.filter(pk=message.pk).update(claimed_until=None)
        report.waiting += 1
        return
    if message.unsure:
        try:
            found = quo.find_sent(message.phone, message.body, message.last_attempt_at - CLOCK_MARGIN)
        except quo.QuoError as error:
            log.warning("Text %s: couldn't ask Quo whether it went: %s", message.pk, error)
            try_later(message, now, unsure=True)
            report.waiting += 1
            return
        if found:
            mark_sent(message, found, now)
            report.sent += 1
            return
    # Recorded before the call, so a worker stopped mid-call leaves a text
    # marked unsure, which the next try asks Quo about first.
    message.attempts += 1
    message.last_attempt_at, message.unsure = now, True
    message.save(update_fields=["attempts", "last_attempt_at", "unsure", "updated_at"])
    try:
        sent = quo.send(message.phone, message.body)
    except quo.QuoError as error:
        log.warning("Text %s: %s", message.pk, error)
        if error.opted_out:
            record_quo_opt_out(message.phone, now)
            message.unsure = False
            block(message, "Quo refused it: the number has opted out of texts from this business.", call_instead=True)
            report.blocked += 1
        elif error.lost or error.rate_limited:
            try_later(message, now, unsure=error.lost)
            report.waiting += 1
        else:
            message.unsure = False
            fail(message, f"Quo refused it: {error.title or error.status}.", now)
            report.failed += 1
        return
    mark_sent(message, sent.message_id, now)
    report.sent += 1


# Alerts ---------------------------------------------------------------------


def stuck(now=None):
    """Queued texts still waiting STUCK after they were due."""
    now = now or timezone.now()
    return Message.objects.filter(
        direction=Message.Direction.OUTBOUND, status=Message.Status.QUEUED, due_at__lt=now - STUCK,
    ).select_related("customer", "appointment")
