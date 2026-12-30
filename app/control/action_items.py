"""Alerts (control-app.md, decisions 0107 and 0156): only what needs a
decision, each one an "action item", in groups, most urgent first; a
group with nothing in it isn't shown. The list is worked out on every request, so an item resolved
anywhere else is gone the next time the screen or the badge is read.

- Closed days: a booked job on a day the Closed days list has closed since
  (scheduling.changes.waiting_on_closed_days, decision 0192), to move or
  keep. First, so its Move button wins when the job is also unconfirmed.
- Confirm:
  - a new customer's booking with no text consent, or whose confirmation
    text couldn't be sent or delivered, to call and confirm (decisions
    0112 and 0133);
  - any other job still unconfirmed, waiting for the customer's text
    reply, that starts within the schedule banner's hours (a scheduling
    setting, 48 by default).
- Requests: quote requests to price, those with a saved price and no job
  ("Quoted, not booked", decision 0186), offline requests to price and book,
  and booking requests: a website booking taken as a request because the
  number has a job that day or is past a confirmation cap (decision 0113).
- Messages:
  - a customer's reply that the system doesn't act on (decision 0133),
    only for people with SMS text notifications on (decision 0148);
  - the carrier's keywords (decision 0162), whatever the SMS setting:
    - a customer's STOP (or another opt-out keyword), with their next
      appointment: the system only stops texts to the number, but the
      customer may mean "cancel my appointment" (decision 0139), and
      CANCEL's item says so;
    - a customer's START or UNSTOP: their texts are back on;
    - a customer's HELP, for a person to follow up (decision 0148).
  - a YES from a customer with no text consent on file, most likely a yes
    to the consent question the owner texted by hand: no job is confirmed,
    and its button opens Record text consent with "Replied yes by text"
    and the reply's time filled in (decision 0165).
- Customer matches: a website booking from a returning customer whose
  name, address or vehicle differs from the record (returning-customers.md),
  and a customer held back from Quo's contacts until the owner chooses: a
  Quo contact the system didn't make has the same number or email, or two
  records here share a number (customer-contacts-in-quo.md, decision 0174).
- Payments: a Stripe payment still not on a job 24 hours after it arrived,
  and a completed job unpaid 3 days (a setting) after it was completed
  (decisions 0144 and 0145). Before the launch (PAYMENTS_LIVE off) no
  Stripe payment is listed, nor one taken before it.
- System:
  - Time Off over a booked job (decision 0098), and a job the calendar sync
    keeps failing to push;
  - a text still queued 30 minutes after it was due (decision 0133), and
    texting through Quo gone stale (messaging.status, decision 0135);
  - Stripe gone quiet: a customer came back from paying 30 minutes ago and
    no Stripe event has arrived since (billing.payments.stripe_problem);
  - notifications failing: the worker's keys can't send, or a person's
    device refused its last push (shown to that person only);
  - the default staff member, or anyone assigned to a job booked for today
    or later, with no control app account: their job notifications go to
    the managers (decision 0166);
  - sales tax rates waiting for approval (sales-tax.md);
  - customer contacts the worker gave up pushing to Quo after Quo
    answered a server error 3 times over a day (customer-contacts-in-quo.md),
    as one item.

A new booking is not an item, and neither is staffing: every new booking
gets the default staff (decision 0107). Push notifications announce each
new item (notifications.notify, decisions 0140 and 0148).
An appointment has at most one item, in the most urgent group: when
several things need a decision on one job, the item names them all.
"""

import datetime
import uuid
from dataclasses import dataclass, field
from urllib.parse import urlencode

from django.urls import reverse
from django.utils import timezone

from appointments.confirmation import open_unconfirmed
from appointments.models import Appointment, MatchFlag
from billing.models import TaxRate
from calendars.models import CalendarFlag, SyncTask
from core import formats
from core.fields import format_phone
from customers.models import Consent
from messaging import outbox, status
from messaging.models import Message
from publicapi.models import QuoteRequest, SecondVehicleRequest, TimeRequest
from scheduling import changes as scheduling_changes
from scheduling.models import SchedulingSettings
from staff.authorization import user_is_manager

# The groups, most urgent first: (key, heading).
GROUPS = [
    ("closed", "Closed days"),
    ("confirm", "Confirm"),
    ("requests", "Requests"),
    ("messages", "Messages"),
    ("matches", "Matches"),
    ("payments", "Payments"),
    ("system", "System"),
]
GROUP_OF = {
    "closed_day": "closed",
    "call_to_confirm": "confirm", "unconfirmed": "confirm",
    "quote_request": "requests", "quoted": "requests", "time_request": "requests", "second_vehicle": "requests",
    "reply": "messages", "stop_reply": "messages", "start_reply": "messages", "help_reply": "messages",
    "consent_yes": "messages",
    "customer_match": "matches", "quo_match": "matches",
    "unmatched_payment": "payments", "unpaid": "payments",
}
# The screen listing a whole group, for "And 3 more".
GROUP_SCREEN = {"closed": "scheduling-waiting", "requests": "requests", "matches": "customer-matches", "payments": "payment-settings"}
# The most items a group lists; its count is always the full number.
SHOWN = 30
# A customer's ordinary text: listed, and told as a text, only for people
# with SMS text notifications on (decision 0148).
TEXT_KINDS = ("reply",)
# Listed, never pushed: a device's own failure is for its owner, and keys
# that can't send can't announce themselves. The owner just saved a quoted
# request's price.
NOT_PUSHED = (*TEXT_KINDS, "push_device", "push_keys", "quoted")
# A calendar push that has failed this many times in a row is listed; the
# worker keeps trying, but one failure is usually just a slow moment at Google.
FAILED_PUSHES = 3


@dataclass
class Item:
    kind: str
    when: object
    # What it is, in a few words: the row's first line and a push's title.
    title: str
    detail: str
    # The full detail, opened by tapping the row.
    url: str
    # Shown in the row in place of the time, when it says more: a quote
    # request's vehicle, the day an unpaid job was completed.
    about: str = field(default="", kw_only=True)
    is_test: bool = False
    # Who: the customer's first name (all a lock screen shows), or a number.
    who: str = ""
    # The customer the item is about, whose own screen lists it too.
    customer_id: int = None
    # The appointment the item is about, so a job is listed once.
    appointment_id: int = None
    # A job's start, shown as the item's time for a job to confirm.
    job_start: object = None
    also: list = field(default_factory=list)
    # The one main button: its label, and the screen it opens or, with
    # post, where it posts. A Call button opens Quo (phone).
    button: str = "Review"
    button_url: str = ""
    post: bool = False
    phone: str = ""
    # For push notifications (notifications.notify, decision 0140): a key
    # that names this item while it lasts, and the customer's first name.
    key: str = ""
    first_name: str = ""
    # Shown only to this user (a device's failure), or to everyone.
    user_id: int = None

    @property
    def group(self):
        return GROUP_OF.get(self.kind, "system")

    @property
    def also_text(self):
        """The other things about the same job, folded into this item."""
        return ", ".join(dict.fromkeys(self.also)).lower()

    @property
    def when_text(self):
        if self.about:
            return self.about
        if self.job_start is not None:
            return f"job {formats.short_when(self.job_start)}"
        return formats.short_when(self.when)


def when_text(moment):
    return formats.short_when(moment)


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
    """Fold the items about one appointment into its first one, which is in
    the most urgent group (each_item makes them in group order)."""
    kept, by_job = [], {}
    for item in found:
        first = by_job.get(item.appointment_id) if item.appointment_id is not None else None
        if first is None:
            kept.append(item)
            if item.appointment_id is not None:
                by_job[item.appointment_id] = item
            continue
        first.also.append(item.title)
        first.when = max(first.when, item.when)
    for item in kept:
        if item.also:
            item.detail += " · Also: " + item.also_text
    return kept


def next_appointment(customer):
    """The customer's next booked job, from now on, or None."""
    if customer is None:
        return None
    return customer.appointments.filter(
        status=Appointment.Status.BOOKED, scheduled_start__gte=timezone.now(),
    ).order_by("scheduled_start").first()


def first_name(customer):
    return customer.first_name if customer else ""


def who_texted(reply):
    return first_name(reply.customer) or format_phone(reply.phone)


def message_item(kind, reply, title, detail):
    """A customer's text: tapping it opens the text in full; Done takes it off."""
    return Item(
        kind, reply.created_at, title, detail, reverse("alert-text", args=[reply.pk]),
        reply.customer.is_test if reply.customer else False, who=who_texted(reply), customer_id=reply.customer_id,
        button="Done", button_url=reverse("message-handled", args=[reply.pk]), post=True,
        key=f"{kind}:{reply.pk}", first_name=first_name(reply.customer),
    )


def keyword_of(reply, default):
    from messaging import webhooks

    return webhooks.carrier_keyword(reply.body) or default


def stop_title(reply):
    word = keyword_of(reply, "STOP")
    return "Texted CANCEL" if word == "CANCEL" else f"Replied {word}"


def stop_detail(reply):
    """The system only stops the texts. CANCEL is the carrier's opt-out
    keyword, but the customer may mean their appointment (decision 0162)."""
    job = next_appointment(reply.customer)
    when = f"Next job {when_text(job.scheduled_start)}." if job else "No job booked."
    return f"{when} Texts are stopped; nothing was canceled." + (" Call to ask if they meant the job." if job else "")


def stop_item(reply):
    return message_item("stop_reply", reply, stop_title(reply), stop_detail(reply))


START_DETAIL = "Texts are back on, and their consent is recorded again."


def start_title(reply):
    return f"Replied {keyword_of(reply, 'START')}"


def start_item(reply):
    return message_item("start_reply", reply, start_title(reply), START_DETAIL)


HELP_DETAIL = "The carrier sent its standard reply. Call if they need more."


def help_item(reply):
    return message_item("help_reply", reply, "Replied HELP", HELP_DETAIL)


CONSENT_YES_TITLE = "Replied YES"
CONSENT_YES_DETAIL = "No text consent, so no job was confirmed. If you asked by text, record it."


def consent_yes_url(reply):
    """Record text consent, filled in with "Replied yes by text" and the reply's time."""
    from .consent_views import input_value

    query = urlencode({"method": Consent.Source.TEXT_YES, "agreed_at": input_value(reply.created_at), "reply": reply.pk})
    return f"{reverse('customer-consent', args=[reply.customer_id])}?{query}"


def consent_yes_item(reply):
    item = message_item("consent_yes", reply, CONSENT_YES_TITLE, CONSENT_YES_DETAIL)
    item.button, item.button_url, item.post = "Record consent", consent_yes_url(reply), False
    return item


def reply_item(reply):
    return message_item("reply", reply, "Customer replied", f"“{reply.body[:300]}”")


def sees_texts(user):
    from notifications.models import Preference

    return user is None or Preference.of(user).texts


def items(user=None):
    """[Item], each group's in its order: the list as user sees it
    (everything when None)."""
    found = each_item(user)
    if not sees_texts(user):
        found = [item for item in found if item.kind not in TEXT_KINDS]
    if user is not None:
        found = [item for item in found if item.user_id in (None, user.pk)]
    found = one_per_appointment(found)
    # Jobs to confirm soonest first; everything else newest first.
    found.sort(key=lambda item: item.when, reverse=True)
    found.sort(key=lambda item: item.job_start or datetime.datetime.max.replace(tzinfo=datetime.UTC))
    order = {key: number for number, (key, _) in enumerate(GROUPS)}
    found.sort(key=lambda item: order[item.group])
    return found


def about_customer(user, customer):
    """The items about one customer, as user sees the list, for their screen."""
    return [item for item in items(user) if item.customer_id == customer.pk]


def confirm_item(job, kind, title, detail):
    from .request_views import contact_links

    contact = contact_links(job.customer)
    return Item(
        kind, job.created_at, title, detail, reverse("appointment", args=[job.pk]), job.is_test,
        who=first_name(job.customer), customer_id=job.customer_id, appointment_id=job.pk, job_start=job.scheduled_start,
        button="Call" if contact else "Review", phone=contact["phone"] if contact else "",
        key=f"{kind}:{job.pk}", first_name=first_name(job.customer),
    )


def each_item(user=None):
    """[Item], one for each thing, in group order, before the items about
    one job are folded."""
    from billing import payments

    found = closed_day_items()
    # Confirm: before the rest, so a job's other items fold into this one and keep its button.
    unconfirmed = open_unconfirmed().select_related("customer")
    to_call = unconfirmed.filter(unconfirmed_reason=Appointment.UnconfirmedReason.CALL)
    text_failed = set(Message.objects.filter(
        kind=Message.Kind.CONFIRMATION_REQUEST, status__in=[Message.Status.FAILED, Message.Status.BLOCKED],
        appointment__in=to_call,
    ).values_list("appointment_id", flat=True))
    for job in to_call.order_by("scheduled_start"):
        why = "The text didn't reach them." if job.pk in text_failed else "No text consent."
        found.append(confirm_item(job, "call_to_confirm", "Call to confirm", f"New customer. {why}"))
    hours = SchedulingSettings.get().unconfirmed_banner_hours
    soon = unconfirmed.exclude(unconfirmed_reason=Appointment.UnconfirmedReason.CALL).filter(
        scheduled_start__lt=timezone.now() + datetime.timedelta(hours=hours))
    for job in soon.order_by("scheduled_start"):
        found.append(confirm_item(job, "unconfirmed", "Unconfirmed", f"Starts within {hours} hours. No reply yet."))

    # Requests.
    open_quotes = QuoteRequest.objects.filter(
        status__in=[QuoteRequest.Status.NEW, QuoteRequest.Status.REPLIED], appointment__isnull=True).select_related("customer", "quote")
    for item in open_quotes:
        url = reverse("quote-request", args=[item.pk])
        vehicle = item.vehicle_text or "Vehicle not given"
        common = {"who": first_name(item.customer), "customer_id": item.customer_id, "first_name": first_name(item.customer)}
        if item.is_quoted:
            price = payments.dollars(item.quote.total_before_tax)
            when = item.priced_at or item.created_at
            # Until it is booked or declined, and nothing else.
            found.append(Item("quoted", when, "Quoted, not booked", f"{price} before tax", url, item.is_test, button="Book", button_url=f"{url}#book",
                              about=f"{vehicle} · {price} · {when_text(when)}", key=f"quoted:{item.pk}", **common))
            continue
        found.append(Item(
            "quote_request", item.created_at, "Quote request", "Needs a price", url, item.is_test, button="Price it", button_url=url,
            about=vehicle + (" · check it" if item.problem else ""), key=f"quote_request:{item.pk}", **common,
        ))
    for item in TimeRequest.objects.filter(status=TimeRequest.Status.NEW).select_related("customer"):
        detail = "Sent while offline" + (" · price differs" if item.price_differs else "")
        # Kept whatever it held (decision 0114): say when something needs checking.
        detail += " · check it" if item.problem else ""
        found.append(Item("time_request", item.received_at, "Offline request", detail,
                          reverse("time-request", args=[item.pk]), item.is_test, who=first_name(item.customer), customer_id=item.customer_id,
                          key=f"time_request:{item.pk}", first_name=first_name(item.customer)))
    for item in SecondVehicleRequest.objects.filter(status=SecondVehicleRequest.Status.NEW).select_related("customer", "vehicle"):
        found.append(Item(
            "second_vehicle", item.created_at, "Booking request",
            f"{when_text(item.start)} · {item.vehicle} · {item.get_reason_display().lower()}",
            reverse("second-vehicle-request", args=[item.pk]), item.is_test, who=first_name(item.customer), customer_id=item.customer_id,
            key=f"second_vehicle:{item.pk}", first_name=first_name(item.customer),
        ))

    # Messages.
    replies = Message.objects.filter(direction=Message.Direction.INBOUND, handled_at__isnull=True).select_related("customer")
    for reply in replies.filter(kind=Message.Kind.REPLY):
        found.append(reply_item(reply))
    for reply in replies.filter(kind=Message.Kind.OPT_OUT):
        found.append(stop_item(reply))
    for reply in replies.filter(kind=Message.Kind.OPT_IN):
        found.append(start_item(reply))
    for reply in replies.filter(kind=Message.Kind.HELP):
        found.append(help_item(reply))
    for reply in replies.filter(kind=Message.Kind.CONSENT_YES, customer__isnull=False):
        found.append(consent_yes_item(reply))

    # Customer matches.
    flagged = {}
    for flag in MatchFlag.objects.filter(resolution="").select_related("appointment__customer").order_by("created_at"):
        flagged.setdefault(flag.appointment, []).append(flag)
    for job, flags in flagged.items():
        fields = ", ".join(dict.fromkeys(flag.get_field_display().lower() for flag in flags))
        found.append(Item(
            "customer_match", flags[-1].created_at, "Customer match",
            f"Differs from the record: {fields}", reverse("customer-match", args=[job.pk]),
            job.is_test, who=first_name(job.customer), customer_id=job.customer_id, appointment_id=job.pk,
            # The key keeps its old name, so a deploy announces nothing again.
            key=f"review:{job.pk}", first_name=first_name(job.customer),
        ))

    # Settled customer matches whose customer has their own pricing to
    # apply (decision 0171).
    pending = Appointment.objects.filter(customer_pricing_pending=True).select_related("customer")
    for job in pending:
        if job.match_flags.filter(resolution="").exists():
            continue
        found.append(Item(
            "customer_match", job.created_at, "Customer pricing",
            "The match is settled. Apply their own pricing?", reverse("customer-match", args=[job.pk]),
            job.is_test, who=first_name(job.customer), customer_id=job.customer_id, appointment_id=job.pk, button="Apply customer pricing",
            key=f"customer_pricing:{job.pk}", first_name=first_name(job.customer),
        ))

    found += quo_match_items()

    # Payments.
    for charge in payments.charges_to_match():
        found.append(Item(
            "unmatched_payment", charge.received_at, f"Stripe payment: {payments.dollars(charge.amount)}",
            f"{charge.get_kind_display()}, {when_text(charge.paid_at)}. Match it, or set it aside.",
            reverse("unmatched-payments"), button="Match", key=f"unmatched_payment:{charge.pk}",
        ))
    for job, owed in payments.unpaid_to_follow_up():
        found.append(Item(
            "unpaid", job.completed_at or job.scheduled_start, f"Unpaid: {payments.dollars(owed)}",
            f"Completed {when_text(job.completed_at or job.scheduled_start)}",
            payments.payment_screen(job), job.is_test, who=first_name(job.customer), customer_id=job.customer_id, appointment_id=job.pk,
            about=formats.short_date(job.completed_at or job.scheduled_start),
            key=f"unpaid:{job.pk}", first_name=first_name(job.customer),
        ))

    # System.
    for flag in CalendarFlag.objects.filter(outcome=CalendarFlag.Outcome.OPEN, kind=CalendarFlag.Kind.CLASH).select_related("appointment__customer"):
        job = flag.appointment
        found.append(Item(
            "clash", flag.created_at, "Time Off conflict", flag.summary if user is None or user_is_manager(user) else "Time off",
            reverse("schedule") + "#calendar-flags-heading", job.is_test if job else False,
            who=first_name(job.customer) if job else "", customer_id=job.customer_id if job else None,
            appointment_id=job.pk if job else None,
            key=f"clash:{flag.pk}", first_name=first_name(job.customer if job else None),
        ))
    for job, task in failed_pushes():
        found.append(Item(
            "sync", task.created_at, "Sync failing",
            f"{when_text(job.scheduled_start)} · not on Google after {task.attempts} tries", reverse("appointment", args=[job.pk]),
            job.is_test, who=first_name(job.customer), customer_id=job.customer_id, appointment_id=job.pk, key=f"sync:{task.pk}", first_name=first_name(job.customer),
        ))
    for text in outbox.stuck():
        found.append(Item(
            "text_stuck", text.due_at, "Text stuck",
            f"{text.kind_words}, due {when_text(text.due_at)}. Check Quo and the calendar worker.",
            reverse("appointment", args=[text.appointment_id]) if text.appointment_id else reverse("texts-settings"),
            text.appointment.is_test if text.appointment else False, who=first_name(text.customer) or format_phone(text.phone),
            customer_id=text.customer_id or (text.appointment.customer_id if text.appointment else None),
            appointment_id=text.appointment_id, key=f"text_stuck:{text.pk}", first_name=first_name(text.customer),
        ))
    for problem in status.problems():
        # Keyed by kind only: its time moves with each check.
        found.append(Item(problem.kind, problem.when, problem.title, problem.detail, reverse("texts-settings"), key=problem.kind))
    problem = payments.stripe_problem()
    if problem is not None:
        found.append(Item("stripe_quiet", problem.when, problem.title, problem.detail, reverse("payment-settings"), key="stripe_quiet"))
    found += notification_items()
    found += account_items()
    found += quo_given_up_items()
    for rate in TaxRate.objects.filter(approved_at__isnull=True, rejected_at__isnull=True).select_related("jurisdiction"):
        found.append(Item("tax_rate", rate.found_at, "New tax rate",
                          f"{rate.jurisdiction}: {rate.combined_rate}% from {formats.short_date(rate.effective_from)}",
                          reverse("sales-tax"), key=f"tax_rate:{rate.pk}"))
    return found


def closed_day_items():
    """One for each booked job on a closed day, until it is moved, kept or
    canceled. Tapping it opens the list with Keep as booked."""
    found = []
    for affected in scheduling_changes.waiting_on_closed_days():
        job = affected.appointment
        found.append(Item(
            "closed_day", affected.change.made_at, "Booked, now closed", "Move it, or keep it as booked.",
            reverse("scheduling-change", args=[affected.change_id]), job.is_test,
            who=first_name(job.customer), customer_id=job.customer_id, appointment_id=job.pk, job_start=job.scheduled_start,
            button="Move", button_url=reverse("appointment-move", args=[job.pk]),
            key=f"closed_day:{affected.pk}", first_name=first_name(job.customer),
        ))
    return found


def quo_match_items():
    """A contact held back from Quo until the owner chooses (decision 0174)."""
    from contacts.models import QuoMatch
    from customers.models import Customer

    matches = list(QuoMatch.objects.filter(choice=""))
    customers = Customer.objects.in_bulk([match.customer_id for match in matches])
    found = []
    for match in matches:
        customer = customers.get(match.customer_id)
        if match.kind == QuoMatch.Kind.SHARED:
            title, detail = "Shared number", f"{len(match.keys)} records have it. Pick the one Quo shows."
        else:
            title = "Quo match"
            detail = f"Quo already has a contact with the same {match.matched_on}."
        found.append(Item(
            "quo_match", match.created_at, title, detail, reverse("quo-match", args=[match.pk]),
            customer.is_test if customer else False, who=first_name(customer), customer_id=match.customer_id, button="Choose",
            key=f"quo_match:{match.pk}", first_name=first_name(customer),
        ))
    return found


def quo_given_up_items():
    """One item for every contact the worker gave up pushing to Quo."""
    from contacts import sync

    given_up = list(sync.given_up().order_by("gave_up_at").values_list("gave_up_at", flat=True))
    if not given_up:
        return []
    count = len(given_up)
    detail = f"{count} contact{'' if count == 1 else 's'}. Quo failed 3 times over a day."
    # Keyed by kind only, so a second contact given up announces nothing again.
    return [Item("quo_given_up", given_up[-1], "Contacts not sent", detail, reverse("quo-contacts"), key="quo_given_up")]


def notification_items():
    """Notifications failing: the worker's keys can't send (decision 0140),
    or a device refused its last push."""
    from notifications.models import State, Subscription

    found = []
    state = State.objects.filter(pk=1).first()
    if state is not None and state.key_problem:
        found.append(Item("push_keys", state.keys_checked_at, "Notifications down", state.key_problem,
                          reverse("notifications"), key="push_keys"))
    for device in Subscription.objects.exclude(last_error="").select_related("user"):
        found.append(Item(
            "push_device", device.last_error_at or device.created_at, "Notifications failing",
            f"{device.device or 'A device'}: {device.last_error}. Send a test, or turn it off and on.",
            reverse("notifications"), who=device.user.first_name or device.user.get_username(),
            key=f"push_device:{device.pk}", user_id=device.user_id,
        ))
    return found


def account_items():
    """One for each person whose job notifications can't reach them, because
    their staff record has no control app account (decision 0166)."""
    from staff import accounts

    found = []
    for member, is_default, job in accounts.missing():
        why = ["the default staff"] if is_default else []
        why += [f"assigned to a job {when_text(job.scheduled_start)}"] if job else []
        changed = member.history.first()
        found.append(Item(
            "no_account", changed.history_date if changed else timezone.now(), "No account",
            f"{member} is {' and '.join(why)}. Notifications can't reach them.",
            reverse("staff-member", args=[member.pk]), who=member.name,
            is_test=bool(job and job.is_test and not is_default), key=f"no_account:{member.pk}", first_name=member.name,
        ))
    return found


def board(user=None):
    """Alerts as user sees it: {"groups": [{key, name, items, count, more,
    url}], "count": every item}. A group with nothing in it is left out."""
    found = items(user)
    groups = []
    for key, name in GROUPS:
        mine = [item for item in found if item.group == key]
        if not mine:
            continue
        screen = GROUP_SCREEN.get(key)
        groups.append({"key": key, "name": name, "items": mine[:SHOWN], "count": len(mine),
                       "more": max(len(mine) - SHOWN, 0), "url": reverse(screen) if screen else ""})
    return {"groups": groups, "count": len(found)}


def count(user=None):
    """How many items the list has for user: the Alerts tab's badge."""
    return len(items(user))
