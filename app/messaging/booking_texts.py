"""The booking texts (text-messages.md, decision 0133), queued in the same
transaction as the booking, change or cancellation that causes them. The
outbox checks the mode, consent and the rest before anything is sent.
Each caller says what caused the text (Message.Trigger): a confirmation
from the customer's website booking or YES goes at once in quiet hours,
the same text from the control app waits (decision 0142).

- Booking confirmation: a known customer's website booking at once; a new
  customer's after they reply YES; every booking made in the control app.
  A series gets one, for its first visit.
- Confirmation request: a new customer's website booking with text consent
  (appointments.confirmation.queue_request).
- Change notice: the date, time, services or address of a booked job
  changed in the control app, unless "Don't text the customer about this
  change" was ticked.
- Cancellation notice: "Customer canceled" and "Dixie Detail canceled".
  "Created by mistake" sends nothing, and stops any text still queued.
"""

from .models import Message
from .outbox import queue, stop_for_jobs


def booking_confirmation(appointment, trigger):
    return queue(Message.Kind.BOOKING_CONFIRMATION, customer=appointment.customer, appointment=appointment, trigger=trigger)


def change_notice(appointment, trigger=Message.Trigger.STAFF):
    return queue(Message.Kind.CHANGE_NOTICE, customer=appointment.customer, appointment=appointment, trigger=trigger)


def cancellation_notice(appointment, with_later_visits=False, trigger=Message.Trigger.STAFF):
    key = "cancellation_notice_series" if with_later_visits else "cancellation_notice"
    return queue(Message.Kind.CANCELLATION_NOTICE, customer=appointment.customer, appointment=appointment, template_key=key,
                 trigger=trigger)


def removed(appointments):
    """Jobs removed as created by mistake: their queued texts stay unsent."""
    return stop_for_jobs(appointments, "The job was removed as created by mistake.")
