"""Confirming bookings from new customers (decision 0112, booking-flow.md).

A website booking from a number that quietly matches a customer with at
least one completed job, and every booking made in the control app, is
confirmed at once. Any other website booking holds its time but starts
unconfirmed: with text consent, a confirmation request text is queued (the
calendar worker sends it, messaging.outbox) and the job waits for a reply
of YES (messaging.webhooks); without consent, or when the text can't be
sent or delivered, the job goes on "needs you" as "Call to confirm". A
manager can mark any job confirmed.

The caps keep a stranger from filling the calendar with unconfirmed
bookings: at most UNCONFIRMED_PER_NUMBER open unconfirmed bookings for one
new customer's number, and at most UNCONFIRMED_NEW_CUSTOMERS at once
(scheduling settings). Past either, the booking becomes a request instead
(publicapi.bookings).
"""

import datetime

from django.db import transaction
from django.utils import timezone

from .models import Appointment

# The confirmation request's wording is the confirmation_request template in
# data/message-templates.yaml (messaging.templates).
# A reply that confirms the soonest unconfirmed job for its number, in any
# case, with punctuation ignored (text-messages.md, messaging.webhooks).
CONFIRMING_REPLIES = {"YES", "Y", "CONFIRM"}


def is_known_customer(customer):
    """A customer with at least one completed job."""
    return customer is not None and customer.appointments.filter(status=Appointment.Status.COMPLETED).exists()


def open_unconfirmed(now=None):
    """Booked jobs not yet confirmed, from now on."""
    return Appointment.objects.filter(
        status=Appointment.Status.BOOKED, confirmation=Appointment.Confirmation.UNCONFIRMED,
        scheduled_start__gte=now or timezone.now(),
    )


def over_a_cap(customer, is_test, settings):
    """Whether one more unconfirmed booking would pass a cap: the customer's
    own (a new number has none yet), or all new customers' together. Test
    records count only against test records, so a smoke test never blocks
    a real customer."""
    lock_caps()
    found = open_unconfirmed().filter(is_test=is_test)
    if customer is not None and found.filter(customer=customer).count() >= settings.unconfirmed_per_number:
        return True
    return found.count() >= settings.unconfirmed_new_customers


# The key of the lock that has the caps counted one booking at a time, so
# two bookings on different days can't both take the last place.
CAPS_LOCK = (4_102, 0)


def lock_caps():
    """Hold the caps until the transaction ends (a PostgreSQL advisory lock,
    released at commit or rollback)."""
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", list(CAPS_LOCK))


def unconfirmed_fields(text_consent):
    """The fields a new customer's website booking starts with."""
    reason = Appointment.UnconfirmedReason.TEXT_REPLY if text_consent else Appointment.UnconfirmedReason.CALL
    return {"confirmation": Appointment.Confirmation.UNCONFIRMED, "unconfirmed_reason": reason}


def confirmed_fields(how, user=None, note=""):
    return {
        "confirmation": Appointment.Confirmation.CONFIRMED, "unconfirmed_reason": "", "confirmed_how": how,
        "confirmed_at": timezone.now(), "confirmed_by": user, "confirmation_note": note.strip()[:300],
    }


class ConfirmationError(ValueError):
    """The job can't be confirmed as asked."""


@transaction.atomic
def confirm(appointment, how, user=None, note=""):
    """Mark the job confirmed, recording how, when and by whom, in its change
    history. A text reply (Phase 4) uses how=TEXT_REPLY."""
    if appointment.status == Appointment.Status.CANCELED:
        raise ConfirmationError("A canceled job can't be confirmed.")
    if appointment.confirmation == Appointment.Confirmation.CONFIRMED:
        raise ConfirmationError("This job is already confirmed.")
    for name, value in confirmed_fields(how, user, note).items():
        setattr(appointment, name, value)
    appointment._change_reason = f"Confirmed: {Appointment.ConfirmedHow(how).label.lower()}"
    appointment.save()
    return appointment


def request_text(appointment):
    """The confirmation request text for a job, such as "… your Full Detail
    on Thursday, December 3 at 8:00 AM …"."""
    from messaging import templates

    return templates.get("confirmation_request").render(**templates.booking_details(appointment))


def queue_request(appointment):
    """Queue the confirmation request text; the calendar worker sends it
    (messaging.outbox). Only a website booking asks, so the customer caused
    it, and it goes at once in quiet hours too (decision 0142)."""
    from messaging import outbox
    from messaging.models import Message

    return outbox.queue(Message.Kind.CONFIRMATION_REQUEST, customer=appointment.customer, appointment=appointment,
                        trigger=Message.Trigger.CUSTOMER)


@transaction.atomic
def call_instead(appointment):
    """The confirmation request couldn't reach the customer: the job goes on
    "needs you" as "Call to confirm" at once (decision 0112, finding H1)."""
    appointment.refresh_from_db()
    if not appointment.is_unconfirmed or appointment.unconfirmed_reason == Appointment.UnconfirmedReason.CALL:
        return False
    appointment.unconfirmed_reason = Appointment.UnconfirmedReason.CALL
    appointment._change_reason = "The confirmation text couldn't be sent: call to confirm"
    appointment.save()
    return True


def soonest_for_number(phone, now=None):
    """The soonest unconfirmed job, from now on, of a customer with this
    mobile number, or None."""
    return open_unconfirmed(now).filter(customer__mobile=phone).order_by("scheduled_start").first()


def soon(hours, now=None):
    """Unconfirmed jobs that start within hours, soonest first."""
    now = now or timezone.now()
    return open_unconfirmed(now).filter(scheduled_start__lt=now + datetime.timedelta(hours=hours)).select_related(
        "customer"
    ).order_by("scheduled_start")
