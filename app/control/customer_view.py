"""What the customer's screen shows that their fields don't say by
themselves: their jobs by kind, and the line under the count (decision
0181)."""

from decimal import Decimal

from django.db.models import Prefetch
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment
from billing.models import Payment
from pricebook import customer_pricing
from pricebook.models import CustomerPriceRule, PricedLine

from .service_names import short_name

SERVICE_KINDS = (PricedLine.Kind.SERVICE, PricedLine.Kind.ADD_ON, PricedLine.Kind.CUSTOM)


def customer_part(pk, part):
    """Back to a part of the customer's screen: details, texts or pricing."""
    return redirect(reverse("customer", args=[pk]) + f"#{part}")


def job_rows(customer):
    """Every job, newest first, with its price and what was paid."""
    jobs = customer.appointments.select_related("vehicle").prefetch_related(
        "lines", Prefetch("payments", queryset=Payment.objects.filter(cover__released_at__isnull=True).order_by("paid_at"))
    )
    rows = []
    for job in jobs:
        total = job.total_before_tax
        payments = list(job.payments.all())
        rows.append({
            "appointment": job,
            "services": [line.description for line in job.lines.all() if line.kind in SERVICE_KINDS],
            "total": total,
            "payments": payments,
            "balance": total - sum((payment.amount for payment in payments), Decimal("0.00")),
        })
    return rows


def jobs(customer):
    """Booked, soonest first; past and canceled, newest first (decision 0095)."""
    status = Appointment.Status
    rows = job_rows(customer)
    return {
        "booked": [row for row in reversed(rows) if row["appointment"].status not in (status.COMPLETED, status.CANCELED)],
        "past": [row for row in rows if row["appointment"].status == status.COMPLETED],
        "canceled": [row for row in rows if row["appointment"].status == status.CANCELED],
    }


def consent_words(customer, consented, opted_out):
    """(words, whether it is a problem): whether texts reach them."""
    if not customer.mobile:
        return "No phone number", True
    if opted_out:
        return f"Replied {opted_out.keyword}", True
    return ("Texts OK", False) if consented else ("No text consent", True)


def rule_words(rule):
    """A pricing rule in a few words: "10% off", "Tahoe 10% off" for one
    vehicle, or "Monthly $100.00" for a set price."""
    if rule.kind == CustomerPriceRule.Kind.SET_PRICE:
        text = " ".join([*(short_name(service) for service in rule.services.all()), customer_pricing.money(rule.value)])
    else:
        text = customer_pricing.value_text(rule)
    vehicles = [] if rule.all_vehicles else list(rule.vehicles.all())
    return f"{vehicles[0].model} {text}".strip() if len(vehicles) == 1 else text


def pricing_words(rule_rows):
    """The customer's pricing in effect today, "" with none."""
    today = timezone.localdate()
    rules = [row["rule"] for row in rule_rows if not row["retired"] and row["rule"].in_effect_on(today)]
    return ", ".join(rule_words(rule) for rule in rules) if len(rules) <= 2 else f"{len(rules)} pricing rules"
