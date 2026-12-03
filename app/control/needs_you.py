"""The "needs you" list on the home screen (control-app.md): only what needs
a decision, newest first, with a count (decision 0107):

- a new customer's booking with no text consent, or whose confirmation
  text couldn't be sent or delivered, to call and confirm (decisions 0112
  and 0133), with call and text links and "Mark confirmed";
- a customer's reply that the system doesn't act on, with the text and a
  link to the conversation in the Quo app, and "Done" (decision 0133),
  only for people with SMS text notifications on (decision 0148);
- a customer's STOP (or another opt-out word), with their next
  appointment, Open in Quo and "Done": the system only stops texts to the
  number, but the customer may mean "cancel my appointment" (decision 0139);
- a customer's HELP, answered with the help text, for a person to follow
  up (decision 0148), whatever the SMS setting;
- a text still queued 30 minutes after it was due (decision 0133), and
  texting through Quo gone stale: sending not checked for 30 minutes or
  refused, or no verified webhook delivery since a text sent 30 minutes ago
  (messaging.status, decision 0135);
- quote requests to price, offline requests to price and book, and booking
  requests: a website booking taken as a request because the number has a
  job that day or is past a confirmation cap (decision 0113);
- returning-customer differences: review flags from quiet matching;
- Time Off over a booked job (decision 0098), and a job the calendar sync
  keeps failing to push;
- sales tax rates waiting for approval (sales-tax.md);
- a Stripe payment still not on a job 24 hours after it arrived, and a
  completed job unpaid 3 days (a setting) after it was completed (decisions
  0144 and 0145). Before the launch (PAYMENTS_LIVE off) no Stripe payment
  is listed, nor one taken before it.

A new booking is not an item, and neither is staffing: every new booking
gets the default staff (decision 0107). Push notifications announce each
new item (notifications.notify, decisions 0140 and 0148).
An appointment has at most one item: when several things need a decision
on one job, the item names them all.
"""

import uuid
from dataclasses import dataclass, field

from django.urls import reverse
from django.utils import timezone

from appointments.confirmation import open_unconfirmed
from appointments.models import Appointment, MatchFlag
from billing.models import TaxRate
from calendars.models import CalendarFlag, SyncTask
from core.fields import format_phone
from messaging import outbox, status
from messaging.models import Message
from publicapi.models import QuoteRequest, SecondVehicleRequest, TimeRequest

# The most items the home screen lists; the count is always the full number.
SHOWN = 30
# A customer's ordinary text: listed, and told as a text, only for people
# with SMS text notifications on (decision 0148).
TEXT_KINDS = ("reply",)
# A calendar push that has failed this many times in a row is listed; the
# worker keeps trying, but one failure is usually just a slow moment at Google.
FAILED_PUSHES = 3


@dataclass
class Item:
    kind: str
    when: object
    title: str
    detail: str
    url: str
    is_test: bool = False
    # The appointment the item is about, so a job is listed once.
    appointment_id: int = None
    also: list = field(default_factory=list)
    # Call and text links (request_views.contact_links), and where "Mark
    # confirmed" posts, for a job to confirm.
    contact: dict = None
    confirm_url: str = ""
    # A customer's reply: the conversation in the Quo app, and where "Done" posts.
    quo_url: str = ""
    done_url: str = ""
    # For push notifications (notifications.notify, decision 0140): a key
    # that names this item while it lasts, and the customer's first name,
    # the only part of them a lock screen shows.
    key: str = ""
    first_name: str = ""


def when_text(moment):
    local = timezone.localtime(moment)
    return f"{local:%a %b} {local.day}, {local:%-I:%M %p}"


def failed_pushes():
    """[(appointment, task)] for each job whose calendar push keeps failing."""
    tasks = {}
    for task in SyncTask.objects.filter(link__startswith="job:", attempts__gte=FAILED_PUSHES):
        try:
            tasks[uuid.UUID(task.link.removeprefix("job:")).hex] = task
        except ValueError:
            continue
    if not tasks:
        return []
    found = Appointment.objects.filter(calendar_key__in=[uuid.UUID(key) for key in tasks]).select_related("customer")
    return [(job, tasks[job.calendar_key.hex]) for job in found]


def one_per_appointment(found):
    """Fold the items about one appointment into its first one."""
    kept, by_job = [], {}
    for item in found:
        first = by_job.get(item.appointment_id) if item.appointment_id is not None else None
        if first is None:
            kept.append(item)
            if item.appointment_id is not None:
                by_job[item.appointment_id] = item
            continue
        first.also.append(item.title.split(":")[0])
        first.when = max(first.when, item.when)
    for item in kept:
        if item.also:
            item.detail += " · Also: " + ", ".join(dict.fromkeys(item.also)).lower()
    return kept


def next_appointment(customer):
    """The customer's next booked job, from now on, or None."""
    if customer is None:
        return None
    return customer.appointments.filter(
        status=Appointment.Status.BOOKED, scheduled_start__gte=timezone.now(),
    ).order_by("scheduled_start").first()


def stop_item(reply):
    who = reply.customer or f"unknown number {format_phone(reply.phone)}"
    job = next_appointment(reply.customer)
    word = " ".join(reply.body.split()).upper()[:20] or "STOP"
    detail = (f"Replied {word} · next appointment {when_text(job.scheduled_start)}" if job else f"Replied {word} · no appointment booked")
    detail += ". Texts to this number are stopped; nothing was canceled. If they meant to cancel, call them."
    url = (reverse("appointment", args=[job.pk]) if job else
           reverse("customer", args=[reply.customer_id]) if reply.customer_id else reply.quo_link or reverse("home"))
    return Item(
        "stop_reply", reply.created_at, f"Customer replied STOP: {who}", detail, url,
        reply.customer.is_test if reply.customer else False,
        quo_url=reply.quo_link, done_url=reverse("message-handled", args=[reply.pk]),
        key=f"stop_reply:{reply.pk}", first_name=first_name(reply.customer),
    )


def help_item(reply):
    who = reply.customer or f"unknown number {format_phone(reply.phone)}"
    url = reverse("customer", args=[reply.customer_id]) if reply.customer_id else reply.quo_link or reverse("home")
    return Item(
        "help_reply", reply.created_at, f"Customer replied HELP: {who}",
        "They asked for help by text. Call them if they need more.", url,
        reply.customer.is_test if reply.customer else False,
        quo_url=reply.quo_link, done_url=reverse("message-handled", args=[reply.pk]),
        key=f"help_reply:{reply.pk}", first_name=first_name(reply.customer),
    )


def first_name(customer):
    return customer.first_name if customer else ""


def sees_texts(user):
    from notifications.models import Preference

    return user is None or Preference.of(user).texts


def items(user=None):
    """[Item], newest first: the list as user sees it (everything when None)."""
    found = each_item()
    if not sees_texts(user):
        found = [item for item in found if item.kind not in TEXT_KINDS]
    found = one_per_appointment(found)
    found.sort(key=lambda item: item.when, reverse=True)
    return found


def each_item():
    """[Item], one for each thing, before the items about one job are folded."""
    from .request_views import contact_links

    found = []
    # First, so a job's other items fold into this one and keep its buttons.
    to_call = open_unconfirmed().filter(unconfirmed_reason=Appointment.UnconfirmedReason.CALL).select_related("customer")
    text_failed = set(Message.objects.filter(
        kind=Message.Kind.CONFIRMATION_REQUEST, status__in=[Message.Status.FAILED, Message.Status.BLOCKED],
        appointment__in=to_call,
    ).values_list("appointment_id", flat=True))
    for job in to_call.order_by("scheduled_start"):
        why = "the confirmation text couldn't be sent or delivered" if job.pk in text_failed else "no text consent"
        found.append(Item(
            "call_to_confirm", job.created_at, f"Call to confirm: {job.customer}",
            f"{when_text(job.scheduled_start)} · a new customer, {why}", reverse("appointment", args=[job.pk]),
            job.is_test, appointment_id=job.pk, contact=contact_links(job.customer),
            confirm_url=reverse("appointment-confirm", args=[job.pk]),
            key=f"call_to_confirm:{job.pk}", first_name=first_name(job.customer),
        ))
    flagged = {}
    for flag in MatchFlag.objects.filter(resolution="").select_related("appointment__customer").order_by("created_at"):
        flagged.setdefault(flag.appointment, []).append(flag)
    for job, flags in flagged.items():
        fields = ", ".join(dict.fromkeys(flag.get_field_display().lower() for flag in flags))
        found.append(Item(
            "review", flags[-1].created_at, f"Check the booking: {job.customer}",
            f"The {fields} differ{'s' if len(flags) == 1 else ''} from the record", reverse("match-review", args=[job.pk]), job.is_test,
            appointment_id=job.pk, key=f"review:{job.pk}", first_name=first_name(job.customer),
        ))
    for item in QuoteRequest.objects.filter(status=QuoteRequest.Status.NEW).select_related("customer"):
        found.append(Item(
            "quote_request", item.created_at, f"Quote request: {item.customer}",
            (item.vehicle_text or "Vehicle not given") + (" · priced, not booked" if item.quote_id else "")
            + (" · something to check" if item.problem else ""),
            reverse("quote-request", args=[item.pk]), item.is_test,
            key=f"quote_request:{item.pk}", first_name=first_name(item.customer),
        ))
    for item in TimeRequest.objects.filter(status=TimeRequest.Status.NEW).select_related("customer"):
        detail = "Sent while the server was offline" + (", price differs" if item.price_differs else "")
        # Kept whatever it held (decision 0114): say when something needs checking.
        detail += ", something to check" if item.problem else ""
        found.append(Item("time_request", item.received_at, f"Offline request: {item.customer}", detail,
                          reverse("time-request", args=[item.pk]), item.is_test,
                          key=f"time_request:{item.pk}", first_name=first_name(item.customer)))
    for item in SecondVehicleRequest.objects.filter(status=SecondVehicleRequest.Status.NEW).select_related("customer", "vehicle"):
        found.append(Item(
            "second_vehicle", item.created_at, f"Booking request: {item.customer}",
            f"{when_text(item.start)} · {item.vehicle} · {item.get_reason_display().lower()}", reverse("second-vehicle-request", args=[item.pk]), item.is_test,
            key=f"second_vehicle:{item.pk}", first_name=first_name(item.customer),
        ))
    for flag in CalendarFlag.objects.filter(outcome=CalendarFlag.Outcome.OPEN, kind=CalendarFlag.Kind.CLASH).select_related("appointment__customer"):
        job = flag.appointment
        found.append(Item(
            "clash", flag.created_at, f"Time Off over a booked job: {job.customer if job else flag.summary}",
            flag.summary, reverse("schedule") + "#calendar-flags-heading", job.is_test if job else False,
            appointment_id=job.pk if job else None, key=f"clash:{flag.pk}", first_name=first_name(job.customer if job else None),
        ))
    for job, task in failed_pushes():
        found.append(Item(
            "sync", task.created_at, f"Calendar sync failing: {job.customer}",
            f"{when_text(job.scheduled_start)} · not on the Jobs calendar after {task.attempts} tries", reverse("appointment", args=[job.pk]),
            job.is_test, appointment_id=job.pk, key=f"sync:{task.pk}", first_name=first_name(job.customer),
        ))
    for reply in Message.objects.filter(
        direction=Message.Direction.INBOUND, kind=Message.Kind.REPLY, handled_at__isnull=True,
    ).select_related("customer"):
        who = reply.customer or f"unknown number {format_phone(reply.phone)}"
        found.append(Item(
            "reply", reply.created_at, f"Customer replied: {who}", f"\u201c{reply.body[:300]}\u201d",
            reverse("customer", args=[reply.customer_id]) if reply.customer_id else reply.quo_link or reverse("home"),
            reply.customer.is_test if reply.customer else False,
            quo_url=reply.quo_link, done_url=reverse("message-handled", args=[reply.pk]),
            key=f"reply:{reply.pk}", first_name=first_name(reply.customer),
        ))
    for reply in Message.objects.filter(
        direction=Message.Direction.INBOUND, kind=Message.Kind.OPT_OUT, handled_at__isnull=True,
    ).select_related("customer"):
        found.append(stop_item(reply))
    for reply in Message.objects.filter(
        direction=Message.Direction.INBOUND, kind=Message.Kind.HELP, handled_at__isnull=True,
    ).select_related("customer"):
        found.append(help_item(reply))
    for text in outbox.stuck():
        who = text.customer or format_phone(text.phone)
        found.append(Item(
            "text_stuck", text.due_at, f"Text not sent yet: {who}",
            f"{text.get_kind_display()}, due {when_text(text.due_at)}. Check the calendar worker and Quo.",
            reverse("appointment", args=[text.appointment_id]) if text.appointment_id else reverse("texts-settings"),
            text.appointment.is_test if text.appointment else False, appointment_id=text.appointment_id,
            key=f"text_stuck:{text.pk}", first_name=first_name(text.customer),
        ))
    for problem in status.problems():
        # Keyed by kind only: its time moves with each check.
        found.append(Item(problem.kind, problem.when, problem.title, problem.detail, reverse("texts-settings"), key=problem.kind))
    for rate in TaxRate.objects.filter(approved_at__isnull=True, rejected_at__isnull=True).select_related("jurisdiction"):
        found.append(Item("tax_rate", rate.found_at, f"New sales tax rate: {rate.jurisdiction}",
                          f"{rate.combined_rate}% from {rate.effective_from:%b %-d, %Y}", reverse("sales-tax"),
                          key=f"tax_rate:{rate.pk}"))
    from billing import payments

    for charge in payments.charges_needing_you():
        found.append(Item(
            "unmatched_payment", charge.received_at, f"Stripe payment not on a job: {payments.dollars(charge.amount)}",
            f"{charge.get_kind_display()}, {when_text(charge.paid_at)}. Match it to its job, or set it aside.",
            reverse("unmatched-payments"), key=f"unmatched_payment:{charge.pk}",
        ))
    for job, owed in payments.unpaid_needing_you():
        found.append(Item(
            "unpaid", job.completed_at or job.scheduled_start, f"Unpaid: {job.customer}",
            f"{payments.dollars(owed)} owed · completed {when_text(job.completed_at or job.scheduled_start)}",
            payments.payment_screen(job), job.is_test, appointment_id=job.pk, key=f"unpaid:{job.pk}",
            first_name=first_name(job.customer),
        ))
    return found


def summary(user=None):
    """{"items": the newest SHOWN, "count": all of them, "more": how many aren't shown}."""
    found = items(user)
    return {"items": found[:SHOWN], "count": len(found), "more": max(len(found) - SHOWN, 0)}


def count(user=None):
    """How many items the list has for user: the Alerts tab's badge."""
    return len(items(user))
