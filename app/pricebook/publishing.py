"""What publishing a pricebook draft would change (pricebook-changes.md).

Completed jobs are never touched. affected_jobs() lists every booked job on
or after the effective date whose price, service hours or service the draft
would change, so the owner can decide each one; publish() publishes the draft
and applies and logs the owner's choice for each.

A job booked in a class since retired, as the body-type classes were by the
switch to the size-based classes (decision 0083), is re-priced in its
vehicle's class now. apply_size_classes publishes with every booked job
keeping its quoted price and logs no choice, so the owner decides each later
on the version's booked-job review (undecided_jobs() and decide()). Such a
job with no vehicle, or whose vehicle has no live class or no size variant,
is not re-priced: it keeps its quoted price and is listed to check by hand.

A job priced by hand, from a quote request or at a condition level booked
by quote (decision 0103), is never re-priced and never listed.

A job with an add-on the draft says doesn't go with its service (decision
0106) is listed as breaking the add-on rules, unless a manager booked it
that way with a reason. It is re-priced with the add-on all the same, so
the owner can keep it, use the new price or give a custom amount.

A job whose service time the draft changes, through its service hours or
the two-person factor (decision 0161), is listed with its booked and new
service time and time on site, and any scheduling rule the new time would
break, with every changed job on its day taking its new time. The owner
takes the new time (the default) or keeps the booked time, apart from the
price choice, which is offered only when there is a price to decide. Setup
and breakdown stay as booked, and the job's lines, its snapshot, never
change for a time choice. Taking the new time saves the job, which updates
its calendar event.
"""

import datetime
from dataclasses import dataclass, field, replace
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from core.scheduling import format_job_hours, round_to_nearest, time_on_site

from .customer_pricing import rules_for
from .models import PricedLine
from .pricing import PricingError, add_on_rule_text, price_job, unfit_add_ons

PRICED_KINDS = [PricedLine.Kind.SERVICE, PricedLine.Kind.ADD_ON, PricedLine.Kind.CONDITION, PricedLine.Kind.PROMOTION,
                PricedLine.Kind.CUSTOMER_PRICE]


@dataclass
class AffectedJob:
    appointment: object
    booked_total: Decimal
    booked_service_hours: Decimal
    # None when the draft can no longer price the job, such as a removed service.
    new_total: Decimal = None
    new_service_hours: Decimal = None
    reasons: list = field(default_factory=list)
    # The new service hours push a job that was not a full day into one.
    becomes_full_day: bool = False
    # The class and size it is re-priced in, when its own class is retired.
    new_class: object = None
    new_size: object = None
    # Booked in a retired class with no vehicle, or a vehicle with no live
    # class or size variant: not re-priced, keeps its quoted price.
    check_by_hand: bool = False
    # Whether the owner has a price to decide: the price changes, the job
    # can no longer be priced, it is re-priced in another class or it breaks
    # the add-on rules. A change to time alone leaves the price as booked.
    price_choice: bool = False
    # Service time for the crew and time on site, in minutes, as booked and
    # under the draft (None when the draft can't price the job or the job
    # has no booked time).
    booked_setup_minutes: int = None
    booked_service_minutes: int = None
    booked_breakdown_minutes: int = None
    booked_time_on_site_minutes: int = None
    new_service_minutes: int = None
    new_time_on_site_minutes: int = None
    # The scheduling rules the new time breaks that the booked time did not.
    time_rules_broken: list = field(default_factory=list)

    @property
    def time_changes(self):
        return self.new_service_minutes is not None and self.new_service_minutes != self.booked_service_minutes

    def describe(self):
        """The job without the customer's name: id, date and vehicle."""
        return describe_appointment(self.appointment)


def describe_appointment(appointment):
    """An appointment as command output shows it: id, date and vehicle, never the customer."""
    day = f"appointment {appointment.pk} on {timezone.localtime(appointment.scheduled_start):%Y-%m-%d}"
    vehicle = appointment.vehicle
    if vehicle is None:
        return f"{day}, no vehicle"
    name = " ".join(str(part) for part in (vehicle.year, vehicle.make, vehicle.model) if part) or "no year, make or model"
    return f"{day}, vehicle {vehicle.pk}: {name}"


CHECK_BY_HAND = "no vehicle or class: check by hand"


class RepriceFailed(ValueError):
    """Re-pricing one booked job failed for a reason nobody foresaw."""


def affected_jobs(version, effective_date):
    """The booked, not-yet-completed jobs from effective_date on that version
    would change, re-priced from the inputs their lines were booked with."""
    from appointments.models import Appointment

    start = timezone.make_aware(datetime.datetime.combine(effective_date, datetime.time.min))
    appointments = (
        Appointment.objects.filter(status=Appointment.Status.BOOKED, scheduled_start__gte=start)
        .exclude(quote__priced_by_hand=True)
        .select_related("vehicle__vehicle_class", "vehicle__size_variant")
        .prefetch_related("lines__service", "lines__promotion", "lines__vehicle_class", "lines__size_variant")
        .order_by("scheduled_start")
    )
    affected = []
    for appointment in appointments:
        try:
            job = _reprice(appointment, version)
        except Exception as error:
            raise RepriceFailed(f"re-pricing {describe_appointment(appointment)}: {type(error).__name__}: {error}") from error
        if job is not None:
            affected.append(job)
    flag_time_rules(affected)
    return affected


def flag_time_rules(affected):
    """For each job whose time changes, the scheduling rules (closing time,
    the buffer between two jobs, Time Off) its new time breaks that its
    booked time did not, with every changed job taking its new time."""
    from scheduling.availability import load_rules
    from scheduling.changes import broken

    changing = [job for job in affected if job.time_changes]
    if not changing:
        return
    days = [timezone.localtime(job.appointment.scheduled_start).date() for job in changing]
    before = load_rules(min(days), max(days))
    after = load_rules(min(days), max(days))
    new_minutes = {job.appointment.pk: job.new_time_on_site_minutes for job in changing}
    after.booked = {
        day: [replace(booked, minutes=new_minutes.get(booked.pk, booked.minutes)) for booked in jobs]
        for day, jobs in after.booked.items()
    }
    after.drives = before.drives
    for job in changing:
        had = set(broken(before, job.appointment))
        job.time_rules_broken = [
            reason for reason in broken(after, job.appointment, job.new_time_on_site_minutes) if reason not in had
        ]


def vehicle_class_and_size(vehicle):
    """(class, size variant) to re-price a job in its vehicle's class, or
    None when the vehicle is missing, has no live class, or has no size
    variant of a class that has them."""
    if vehicle is None or vehicle.vehicle_class is None or not vehicle.vehicle_class.active:
        return None
    vehicle_class, size_variant = vehicle.vehicle_class, vehicle.size_variant
    if vehicle_class.size_variants.filter(active=True).exists():
        if size_variant is None or size_variant.vehicle_class_id != vehicle_class.pk:
            return None
    return vehicle_class, size_variant


def _reprice(appointment, version):
    lines = [line for line in appointment.lines.all() if line.kind in PRICED_KINDS]
    main = next((line for line in lines if line.kind == PricedLine.Kind.SERVICE and line.service), None)
    if main is None or main.vehicle_class is None:
        return None  # Nothing priced from the pricebook, such as a custom job.
    booked_total = sum((line.amount for line in lines), Decimal("0.00"))
    booked_hours = sum((line.one_person_service_hours or 0 for line in lines), Decimal("0"))
    result = AffectedJob(
        appointment, booked_total, booked_hours,
        booked_setup_minutes=appointment.setup_minutes,
        booked_service_minutes=appointment.service_minutes,
        booked_breakdown_minutes=appointment.breakdown_minutes,
        booked_time_on_site_minutes=appointment.time_on_site_minutes,
    )
    vehicle_class = main.vehicle_class
    size_variant = next((line.size_variant for line in lines if line.size_variant), None)
    if not vehicle_class.active:
        found = vehicle_class_and_size(appointment.vehicle)
        if found is None:
            result.check_by_hand = result.price_choice = True
            result.reasons.append(CHECK_BY_HAND)
            return result
        vehicle_class, size_variant = found
        result.new_class, result.new_size = vehicle_class, size_variant
        result.price_choice = True
    add_ons = [line.service for line in lines if line.kind == PricedLine.Kind.ADD_ON]
    unfit = unfit_add_ons(version, main.service, [add_on for add_on in add_ons if add_on is not None])
    if unfit and not has_add_on_override(appointment):
        result.reasons.append("Breaks the add-on rules: " + "; ".join(add_on_rule_text(add_on, main.service) for add_on in unfit))
        result.price_choice = True
    try:
        job = price_job(
            main.service,
            vehicle_class,
            size_variant=size_variant,
            condition_level=main.condition_level,
            add_ons=add_ons,
            allow_any_add_on=True,
            promotions=booked_promotions(appointment, lines),
            crew_size=appointment.crew_size,
            version=version,
            check_promotion_dates=False,
            # The customer's pricing rules keep applying (decision 0171).
            customer_rules=[] if appointment.no_customer_pricing else rules_for(
                appointment.customer, appointment.vehicle, timezone.localtime(appointment.scheduled_start).date()),
        )
    except PricingError as error:
        result.reasons.append(f"Can no longer be priced: {error}")
        result.price_choice = True
        return result
    result.new_total = job.total_before_tax
    result.new_service_hours = job.one_person_service_hours
    if job.total_before_tax != booked_total:
        result.reasons.append(f"Price changes from ${booked_total} to ${job.total_before_tax}")
        result.price_choice = True
    if job.one_person_service_hours != booked_hours:
        before, after = format_job_hours(booked_hours), format_job_hours(job.one_person_service_hours)
        result.reasons.append(f"One-person service time changes from {before} to {after}" if before != after
                              else f"One-person service time, {before}, changes by less than a minute")
        booked_stay = time_on_site(round_to_nearest(booked_hours * 60, 1), 1)
        result.becomes_full_day = job.full_day and booked_stay.total_minutes < job.full_day_time_on_site_hours * 60
    if appointment.service_minutes is not None and appointment.time_on_site_minutes is not None:
        # Setup and breakdown stay as booked; only the service time changes.
        result.new_service_minutes = job.service_minutes
        result.new_time_on_site_minutes = appointment.time_on_site_minutes - appointment.service_minutes + job.service_minutes
    return result if (result.reasons or result.time_changes) else None


def booked_promotions(appointment, lines):
    """The promotions the job was priced with: its quote's, so one a
    customer pricing rule beat on the job still counts (decision 0171), or
    for a job without a quote, those on its lines."""
    if appointment.quote_id is not None:
        return list(appointment.quote.promotions.all())
    return [line.promotion for line in lines if line.kind == PricedLine.Kind.PROMOTION]


def has_add_on_override(appointment):
    """Whether a manager gave a reason for the job's add-ons (decision 0106)."""
    from scheduling.models import RuleOverride

    return appointment.rule_overrides.filter(action=RuleOverride.Action.ADD_ONS).exists()


class PublishError(ValueError):
    """The draft cannot be published with these choices."""


TIME_CHOICES = ("new", "keep")


def check_choice(job, choice, amount):
    if choice != "keep" and not job.price_choice:
        raise PublishError(f"{job.describe()} has no price to decide; its price stays as booked.")
    if choice == "use_new" and job.new_total is None:
        raise PublishError(f"{job.describe()} can no longer be priced; keep it or give a custom amount.")
    if choice == "custom" and (amount is None or amount < 0):
        raise PublishError(f"Give a custom amount for {job.describe()}.")
    if choice not in ("keep", "use_new", "custom"):
        raise PublishError(f"Unknown choice {choice!r}.")


def decide(version, job, choice, amount=None, user=None, time_choice="new"):
    """Apply and log the owner's choice for one affected job of a published
    version: the price choice, and for a job whose time changes, "new" to
    take the new time (the default) or "keep" to keep the booked time."""
    from appointments.booking import inputs_from_appointment, reprice, set_final_price
    from appointments.models import RepricingDecision

    check_choice(job, choice, amount)
    if time_choice not in TIME_CHOICES:
        raise PublishError(f"Unknown time choice {time_choice!r}.")
    appointment = job.appointment
    if choice == "use_new":
        inputs = inputs_from_appointment(appointment)
        # The new price was worked out with the job's add-ons as booked.
        inputs.add_on_override = True
        if job.new_class is not None:
            inputs.vehicle_class, inputs.size_variant = job.new_class, job.new_size
        reprice(appointment, inputs, f"New price from pricebook version {version.number}", version=version)
    elif choice == "custom":
        set_final_price(appointment, amount, f"Custom amount chosen for pricebook version {version.number}")
    appointment.refresh_from_db()
    if job.time_changes:
        set_time(appointment, job, time_choice, version)
    return RepricingDecision.objects.create(
        appointment=appointment,
        pricebook_version=version,
        choice=choice,
        old_amount=job.booked_total,
        new_amount=appointment.total_before_tax if choice != "keep" else job.booked_total,
        time_choice=time_choice if job.time_changes else "",
        old_time_on_site_minutes=job.booked_time_on_site_minutes if job.time_changes else None,
        new_time_on_site_minutes=appointment.time_on_site_minutes if job.time_changes else None,
        decided_by=user,
    )


def set_time(appointment, job, time_choice, version):
    """Give a job the new service time or keep its booked one, with setup
    and breakdown as booked. "Use new price" re-quotes the job, so keeping
    the booked time puts it back. Saving the job updates its calendar event."""
    service = job.new_service_minutes if time_choice == "new" else job.booked_service_minutes
    wanted = (job.booked_setup_minutes, service, job.booked_breakdown_minutes)
    if (appointment.setup_minutes, appointment.service_minutes, appointment.breakdown_minutes) == wanted:
        return
    appointment.setup_minutes, appointment.service_minutes, appointment.breakdown_minutes = wanted
    appointment._change_reason = (
        f"New service time from pricebook version {version.number}" if time_choice == "new"
        else f"Booked service time kept for pricebook version {version.number}"
    )
    appointment.save()


@transaction.atomic
def publish(version, effective_date, choices, user=None, log_choices=True, time_choices=None):
    """Publish a draft and apply the owner's choice for every affected job.

    choices maps an appointment id to ("keep", None), ("use_new", None) or
    ("custom", amount). A job with no choice keeps its booked price, the
    default. A job the draft can no longer price can only be kept or given a
    custom amount. time_choices maps an appointment id to "new" or "keep"
    for a job whose time changes; a job with none takes the new time.
    Every choice is logged with the old and new amounts and times;
    with log_choices off, as apply_size_classes publishes, none is, and the
    owner decides each job later on the booked-job review. Once it commits,
    the website is asked to rebuild (site_rebuild).
    """
    from .site_rebuild import request_rebuild

    affected = affected_jobs(version, effective_date)
    for job in affected:
        check_choice(job, *choices.get(job.appointment.pk, ("keep", None)))
    version.publish(effective_date)
    # The website shows the published prices from its next build. A version
    # effective later is picked up by the nightly `rebuild_website --if-due`.
    transaction.on_commit(lambda: request_rebuild(f"pricebook version {version.number} published"))
    if log_choices:
        time_choices = time_choices or {}
        for job in affected:
            decide(version, job, *choices.get(job.appointment.pk, ("keep", None)), user=user,
                   time_choice=time_choices.get(job.appointment.pk, "new"))
    return affected


def undecided_jobs(version):
    """The affected jobs of a published version with no logged choice yet."""
    from appointments.models import RepricingDecision

    if not version.is_published:
        return []
    decided = set(RepricingDecision.objects.filter(pricebook_version=version).values_list("appointment_id", flat=True))
    return [job for job in affected_jobs(version, version.effective_date) if job.appointment.pk not in decided]
