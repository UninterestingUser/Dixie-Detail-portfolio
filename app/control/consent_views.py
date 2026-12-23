"""Text consent recorded in the control app, and the customers still to ask
(text-messages.md, decisions 0160 and 0165).

- Record text consent, on a customer's page: shows the consent question
  (data/consent-wording.yaml, phone_question) with a button to copy it, to
  read out or paste into the existing text conversation. Records the
  answer, yes or no, as appointment-text consent with how they answered
  ("How did they agree?": in person or on the phone, or by text), when
  they did (now or earlier, never in the future), an optional note, the
  words asked and their version, the customer's mobile number and who
  recorded it. Rows are never edited: a new answer adds a row. A yes
  doesn't undo a STOP reply; the customer has to reply START. Opened from
  a "Replied YES, no text consent on file" alert, it comes with "Replied
  yes by text" and the reply's time filled in, and saving a yes takes the
  alert off.
- Recorded by mistake: a manager cancels a control-app answer entered
  wrongly by adding a row with the reason; the customer has no answer
  recorded again, and START never gives it back.
- Need text consent, under Customers: every customer with a booked job from
  today on and no appointment-text consent on record, the soonest job
  first, with a call button each.
"""

import datetime
from functools import cache

import yaml
from django.conf import settings
from django.contrib import messages
from django.db.models import Exists, Min, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from appointments.models import Appointment
from customers.models import Consent, Customer
from messaging.models import Message, OptOut
from staff.authorization import user_is_manager

from .customer_view import customer_part
from .search import newest_city

ANSWERS = {"yes": True, "no": False}
# "How did they agree?": every answer is to the current consent question.
METHODS = [(source.value, source.label) for source in (Consent.Source.PHONE, Consent.Source.TEXT_YES)]
# A datetime-local input's value, in Eastern time, to the minute.
INPUT_FORMAT = "%Y-%m-%dT%H:%M"


@cache
def phone_question():
    """{"version": ..., "words": ...}: the consent question the control app
    shows, to read out or to text."""
    return yaml.safe_load((settings.DATA_DIR / "consent-wording.yaml").read_text())["phone_question"]


def opted_out(customer):
    return bool(customer.mobile) and OptOut.objects.filter(phone=customer.mobile, active=True).exists()


def input_value(moment):
    return timezone.localtime(moment).strftime(INPUT_FORMAT)


def parse_agreed(value):
    """The agreed time typed in Eastern time, or None."""
    try:
        moment = datetime.datetime.strptime((value or "").strip(), INPUT_FORMAT)
    except ValueError:
        return None
    return timezone.make_aware(moment)


def latest_answer(customer):
    """The customer's latest appointment-text answer, or None."""
    return customer.consents.filter(kind=Consent.Kind.APPOINTMENT).order_by("-recorded_at", "-id").first()


def consent_yes_alert(customer, pk):
    """The open "Replied YES, no text consent on file" alert this screen was
    opened from, or None."""
    if not str(pk or "").isdigit():
        return None
    return Message.objects.filter(
        pk=int(pk), customer=customer, kind=Message.Kind.CONSENT_YES, direction=Message.Direction.INBOUND,
    ).first()


def check(data, now):
    """(answer, method, agreed_at, note, errors) from the posted form."""
    errors = []
    answer = ANSWERS.get(data.get("answer"))
    if answer is None:
        errors.append("Pick Yes or No.")
    method = data.get("method", "")
    if method not in dict(METHODS):
        errors.append("Pick how they agreed.")
    agreed_at = parse_agreed(data.get("agreed_at"))
    if agreed_at is None:
        errors.append("Enter when they agreed.")
    elif agreed_at > now:
        errors.append("When they agreed can't be in the future.")
    note = data.get("note", "").strip()
    if len(note) > 200:
        errors.append("Keep the note to 200 characters.")
    return answer, method, agreed_at, note, errors


@require_http_methods(["GET", "POST"])
def record_consent(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    question = phone_question()
    now = timezone.now()
    source = request.POST if request.method == "POST" else request.GET
    alert = consent_yes_alert(customer, source.get("reply"))
    form = {
        "method": source.get("method", ""),
        "agreed_at": source.get("agreed_at") or (input_value(alert.created_at) if alert else input_value(now)),
        "note": source.get("note", ""),
    }
    if alert and not form["method"]:
        form["method"] = Consent.Source.TEXT_YES
    errors = []
    if request.method == "POST" and customer.mobile:
        answer, method, agreed_at, note, errors = check(request.POST, now)
        if not errors:
            Consent.objects.create(
                customer=customer, kind=Consent.Kind.APPOINTMENT, granted=answer, phone=customer.mobile,
                source=method, wording_version=question["version"], wording=question["words"],
                recorded_at=now, agreed_at=agreed_at, note=note, recorded_by=request.user,
            )
            how = Consent(source=method, granted=answer).method.lower()
            if answer:
                note_stop = " They replied STOP before, so no text goes until they reply START." if opted_out(customer) else ""
                messages.success(request, f"Recorded: {customer} agreed to appointment texts ({how}).{note_stop}")
            else:
                messages.success(request, f"Recorded: {customer} said no to texts ({how}).")
            if alert and answer and alert.handled_at is None:
                alert.handled_at, alert.handled_by = now, request.user
                alert.save(update_fields=["handled_at", "handled_by", "updated_at"])
            back = _local(request.POST.get("next", ""))
            return redirect(back) if back else customer_part(customer.pk, "texts")
    return render(request, "control/consent_record.html", {
        "customer": customer,
        "question": question,
        "methods": METHODS,
        "form": form,
        "errors": errors,
        "max_agreed": input_value(now),
        "alert": alert,
        "has_consent": customer.has_consent(Consent.Kind.APPOINTMENT),
        "opted_out": opted_out(customer),
        "next": _local(source.get("next", "")),
    })


def can_mark_mistake(latest):
    """Only an answer recorded in the control app can be marked a mistake."""
    return latest is not None and latest.source in (Consent.Source.PHONE, Consent.Source.TEXT_YES)


@require_POST
def consent_mistake(request, pk):
    """A manager cancels the latest control-app answer, entered wrongly, by
    adding a "Recorded by mistake" row with the reason. Nothing is deleted."""
    customer = get_object_or_404(Customer, pk=pk)
    if not user_is_manager(request.user):
        messages.error(request, "Only a manager can mark a consent recorded by mistake.")
        return customer_part(pk, "texts")
    latest = latest_answer(customer)
    reason = request.POST.get("reason", "").strip()[:200]
    if not can_mark_mistake(latest):
        messages.error(request, "Only an answer recorded in the control app can be marked recorded by mistake.")
    elif not reason:
        messages.error(request, "Say why it was recorded by mistake.")
    else:
        now = timezone.now()
        Consent.objects.create(
            customer=customer, kind=latest.kind, granted=False, phone=latest.phone, source=Consent.Source.MISTAKE,
            recorded_at=now, agreed_at=now, note=reason, recorded_by=request.user,
        )
        messages.success(request, "Marked recorded by mistake: no answer is recorded for this customer now.")
    return customer_part(pk, "texts")


def _local(path):
    """A path on this site to go back to, or "": never another site's address."""
    return path if path.startswith("/") and not path.startswith("//") else ""


def needing_consent(today=None):
    """Customers with a booked job from today on and no appointment-text
    consent on record (their latest answer missing or no), soonest job first."""
    today = today or timezone.localdate()
    start = timezone.make_aware(datetime.datetime.combine(today, datetime.time.min))
    booked = Appointment.objects.filter(customer=OuterRef("pk"), status=Appointment.Status.BOOKED, scheduled_start__gte=start)
    latest = Consent.objects.filter(customer=OuterRef("pk"), kind=Consent.Kind.APPOINTMENT).order_by("-recorded_at", "-id")
    return (
        Customer.objects.filter(Exists(booked))
        .annotate(latest_answer=Subquery(latest.values("granted")[:1]), latest_source=Subquery(latest.values("source")[:1]))
        .filter(Q(latest_answer__isnull=True) | Q(latest_answer=False))
        .annotate(city=newest_city(), next_job=Min("appointments__scheduled_start", filter=Q(
            appointments__status=Appointment.Status.BOOKED, appointments__scheduled_start__gte=start)))
        .order_by("next_job", "last_name", "first_name")
    )


@require_safe
def customers_needing_consent(request):
    customers = list(needing_consent())
    stopped = set(OptOut.objects.filter(active=True, phone__in=[c.mobile for c in customers if c.mobile]).values_list("phone", flat=True))
    for customer in customers:
        customer.stopped = customer.mobile in stopped
    return render(request, "control/customers_consent.html", {"customers": customers, "asking": len(customers)})
