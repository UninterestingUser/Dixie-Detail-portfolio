"""Customer pricing rules (decision 0171): a customer's own price for some
services, such as a grandfathered price.

- rules_for() gives the rules in effect on a day for a vehicle, which the
  pricing engine applies with any promotions (pricebook.pricing, step 4).
- describe() is the rule's line on the customer page.
- overlaps() warns of another rule on the same service and vehicle on the
  same dates; the lower price is used.
- affected_jobs() lists the customer's booked jobs whose price a rule's
  change would change, and update_jobs() re-quotes the ones chosen.
- Website bookings: apply_to_website_booking() re-quotes a clean match
  with the customer's rules; a flagged one waits for its match to be
  settled (customer_pricing_pending).

Jobs priced by hand never change, and nothing here texts the customer.
"""

import datetime
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import CustomerPriceRule, PricebookVersion, Service

ZERO = Decimal("0.00")


def rules_for(customer, vehicle, on):
    """The customer's rules in effect on the day for the vehicle: one of
    theirs, still current. A retired vehicle gets none."""
    if customer is None or vehicle is None or not vehicle.active or vehicle.customer_id != customer.pk:
        return []
    rules = CustomerPriceRule.objects.filter(customer=customer).prefetch_related("services", "vehicles")
    return [rule for rule in rules if rule.in_effect_on(on) and rule.covers_vehicle(vehicle)]


def money(amount):
    return f"${amount:,.2f}"


def value_text(rule):
    if rule.kind == rule.Kind.PERCENT_OFF:
        return f"{rule.value.normalize():f}% off"
    if rule.kind == rule.Kind.AMOUNT_OFF:
        return f"{money(rule.value)} off"
    return f"set price {money(rule.value)}"


def vehicles_text(rule):
    if rule.all_vehicles:
        return "all vehicles"
    return ", ".join(str(vehicle) for vehicle in rule.vehicles.all()) or "no vehicle"


def regular_today(rule):
    """The regular price today of a set price's service for its one chosen
    vehicle, or None when there isn't one to show."""
    from .pricing import PricingError, base_price

    if rule.kind != rule.Kind.SET_PRICE or rule.all_vehicles:
        return None
    services, vehicles = list(rule.services.all()), list(rule.vehicles.all())
    if len(services) != 1 or len(vehicles) != 1 or vehicles[0].vehicle_class is None:
        return None
    version = PricebookVersion.current()
    if version is None:
        return None
    try:
        return base_price(version, services[0], vehicles[0].vehicle_class, vehicles[0].size_variant).price
    except (PricingError, ValueError):
        return None


def describe(rule):
    """"Grandfathered price: Monthly Maintenance, 2019 Chevrolet Tahoe, set
    price $100.00 (regular $165.00 today)"."""
    services = ", ".join(service.name for service in rule.services.all())
    text = f"{rule.name}: {services}, {vehicles_text(rule)}, {value_text(rule)}"
    regular = regular_today(rule)
    if regular is not None:
        text += f" (regular {money(regular)} today)"
    return text


def dates_text(rule):
    if rule.starts_on and rule.ends_on:
        return f"{rule.starts_on:%b %-d, %Y} to {rule.ends_on:%b %-d, %Y}"
    if rule.starts_on:
        return f"from {rule.starts_on:%b %-d, %Y}"
    if rule.ends_on:
        return f"until {rule.ends_on:%b %-d, %Y}"
    return ""


def is_ended(rule, today=None):
    today = today or timezone.localdate()
    return bool(rule.ends_on and rule.ends_on < today)


def retired_only(rule):
    """Whether every vehicle the rule is for is retired, so it doesn't apply."""
    if rule.all_vehicles:
        return False
    chosen = list(rule.vehicles.all())
    return bool(chosen) and not any(vehicle.active for vehicle in chosen)


def dates_overlap(one, other):
    starts = max(one.starts_on or datetime.date.min, other.starts_on or datetime.date.min)
    ends = min(one.ends_on or datetime.date.max, other.ends_on or datetime.date.max)
    return starts <= ends


def vehicles_of(rule):
    if rule.all_vehicles:
        return list(rule.customer.vehicles.filter(active=True))
    return list(rule.vehicles.all())


def overlaps(rule):
    """Warnings for the customer's other rules on the same service and
    vehicle with overlapping dates: "Overlaps 'Friends & Family' on Monthly
    Maintenance for the 2019 Chevrolet Tahoe. The lower price is used." """
    warnings = []
    services = {service.pk: service for service in rule.services.all()}
    vehicles = {vehicle.pk: vehicle for vehicle in vehicles_of(rule)}
    for other in CustomerPriceRule.objects.filter(customer=rule.customer).exclude(pk=rule.pk).prefetch_related("services", "vehicles"):
        if not dates_overlap(rule, other):
            continue
        shared_services = [services[service.pk] for service in other.services.all() if service.pk in services]
        shared_vehicles = [vehicles[vehicle.pk] for vehicle in vehicles_of(other) if vehicle.pk in vehicles]
        for service in shared_services:
            for vehicle in shared_vehicles:
                warnings.append(f"Overlaps '{other.name}' on {service.name} for the {vehicle}. The lower price is used.")
    return warnings


# Booked jobs a change would re-price ------------------------------------------


@dataclass
class Affected:
    appointment: object
    old_total: Decimal
    new_total: Decimal


def open_jobs(customer):
    """The customer's booked jobs not paid in full and priced from the
    pricebook, soonest first."""
    from appointments.models import Appointment

    return (
        Appointment.objects.filter(customer=customer, status=Appointment.Status.BOOKED, paid_at__isnull=True)
        .select_related("quote", "vehicle", "customer").order_by("scheduled_start")
    )


def new_price(appointment):
    """The job's priced lines as they would be now, with the customer's
    rules: (old total before tax, new total before tax), or None when the
    job is priced by hand or can't be priced."""
    from appointments import booking

    from .pricing import PricingError, price_job

    inputs = booking.inputs_from_appointment(appointment)
    if inputs is None or inputs.priced_by_hand or (appointment.quote_id and appointment.quote.priced_by_hand):
        return None
    day = booking.local_date(appointment.scheduled_start)
    try:
        job = price_job(
            inputs.service, inputs.vehicle_class, size_variant=inputs.size_variant, condition_level=inputs.condition_level,
            add_ons=inputs.add_ons, promotions=inputs.promotions, crew_size=inputs.crew_size, on=day,
            version=booking.version_for(day), check_promotion_dates=False, allow_any_add_on=True,
            customer_rules=inputs.customer_rules(day),
        )
    except (PricingError, ValueError):
        return None
    quoted = sum((line.amount for line in appointment.lines.all() if line.kind in booking.QUOTED_KINDS), ZERO)
    old = appointment.total_before_tax
    return old, old - quoted + job.total_before_tax


def affected_jobs(customer):
    """[Affected]: the customer's open jobs whose price would change."""
    found = []
    for appointment in open_jobs(customer):
        prices = new_price(appointment)
        if prices is not None and prices[0] != prices[1]:
            found.append(Affected(appointment, *prices))
    return found


def update_jobs(customer, ids, rule_name):
    """Re-quote the chosen jobs with the customer's rules, with the reason
    "Customer pricing: <name>". Their payments' splits are worked out again
    (billing.payments.resplit). Nothing is texted. Returns how many changed."""
    from appointments import booking

    changed = 0
    chosen = {int(pk) for pk in ids}
    for appointment in open_jobs(customer).filter(pk__in=chosen):
        inputs = booking.inputs_from_appointment(appointment)
        if inputs is None or inputs.priced_by_hand:
            continue
        inputs.add_on_override = True
        with transaction.atomic():
            booking.reprice(appointment, inputs, f"Customer pricing: {rule_name}")
        changed += 1
    return changed


# Website bookings -------------------------------------------------------------


def has_rules(customer):
    return customer is not None and CustomerPriceRule.objects.filter(customer=customer).exists()


def apply_to_website_booking(appointment, reason="Customer pricing applied to a website booking"):
    """Re-quote a website booking with the customer's rules and make that
    the price of record, keeping the website's quote. Returns True when
    the price changed. Never for a job priced by hand."""
    from appointments import booking

    prices = new_price(appointment)
    appointment.customer_pricing_pending = False
    if prices is None or prices[0] == prices[1]:
        appointment.save(update_fields=["customer_pricing_pending"])
        return False
    website = appointment.quote
    inputs = booking.inputs_from_appointment(appointment)
    inputs.add_on_override = True
    with transaction.atomic():
        booking.reprice(appointment, inputs, reason)
        appointment.website_quote = website
        appointment.save(update_fields=["website_quote", "customer_pricing_pending"])
    return True


def priced_services():
    """The services a rule can cover: main services, maintenance plans and
    add-ons on the price list."""
    return Service.objects.filter(
        on_price_list=True, kind__in=[Service.Kind.MAIN, Service.Kind.MAINTENANCE_PLAN, Service.Kind.ADD_ON],
    ).order_by("kind", "name")
