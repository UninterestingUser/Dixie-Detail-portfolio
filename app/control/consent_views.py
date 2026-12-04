"""Text consent taken on the phone, and the customers still to ask
(text-messages.md, decision 0160).

- Record text consent (by phone), on a customer's page: shows the phone
  question (data/consent-wording.yaml, phone_question) to read out, and
  records the answer, yes or no, as appointment-text consent with the
  source "Asked on the phone", the words asked and their version, and the
  customer's mobile number. Rows are never edited: a new answer adds a row.
  A yes doesn't undo a STOP reply; the customer has to reply START.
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
from django.views.decorators.http import require_http_methods, require_safe

from appointments.models import Appointment
from customers.models import Consent, Customer
from messaging.models import OptOut

ANSWERS = {"yes": True, "no": False}


@cache
def phone_question():
    """{"version": ..., "words": ...}: the question asked on the phone."""
    return yaml.safe_load((settings.DATA_DIR / "consent-wording.yaml").read_text())["phone_question"]


def opted_out(customer):
    return bool(customer.mobile) and OptOut.objects.filter(phone=customer.mobile, active=True).exists()


@require_http_methods(["GET", "POST"])
def record_phone_consent(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    question = phone_question()
    if request.method == "POST" and customer.mobile:
        answer = ANSWERS.get(request.POST.get("answer"))
        if answer is not None:
            Consent.objects.create(
                customer=customer, kind=Consent.Kind.APPOINTMENT, granted=answer, phone=customer.mobile,
                source=Consent.Source.PHONE, wording_version=question["version"], wording=question["words"],
            )
            if answer:
                note = " They replied STOP before, so no text goes until they reply START." if opted_out(customer) else ""
                messages.success(request, f"Recorded: {customer} agreed to appointment texts, asked on the phone.{note}")
            else:
                messages.success(request, f"Recorded: {customer} said no to texts, asked on the phone.")
            back = _local(request.POST.get("next", ""))
            return redirect(back) if back else redirect("customer", pk=customer.pk)
        messages.error(request, "Pick Yes or No.")
    return render(request, "control/consent_phone.html", {
        "customer": customer,
        "question": question,
        "has_consent": customer.has_consent(Consent.Kind.APPOINTMENT),
        "opted_out": opted_out(customer),
        "next": _local(request.GET.get("next", "")),
    })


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
        .annotate(latest_answer=Subquery(latest.values("granted")[:1]))
        .filter(Q(latest_answer__isnull=True) | Q(latest_answer=False))
        .annotate(next_job=Min("appointments__scheduled_start", filter=Q(
            appointments__status=Appointment.Status.BOOKED, appointments__scheduled_start__gte=start)))
        .order_by("next_job", "last_name", "first_name")
    )


@require_safe
def customers_needing_consent(request):
    customers = list(needing_consent())
    stopped = set(OptOut.objects.filter(active=True, phone__in=[c.mobile for c in customers if c.mobile]).values_list("phone", flat=True))
    for customer in customers:
        customer.stopped = customer.mobile in stopped
    return render(request, "control/customers_consent.html", {"customers": customers})
