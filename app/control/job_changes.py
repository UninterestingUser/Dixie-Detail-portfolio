"""Saving a change to a job (decision 0177). Edit, Move and Reprice each
fill in a JobChange and save it here, so the rules check and its logged
reason, the drive, the price, the tax, the payment split, the change text,
the calendar and the notifications are the same whichever screen the change
came from. What a screen doesn't show keeps the job's own value."""

import dataclasses
import datetime
from dataclasses import dataclass, field
from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment
from calendars import sync as calendar_sync
from geo.drive import drive_from_home
from messaging import booking_texts
from notifications import notify
from scheduling import availability, changes as scheduling_changes
from scheduling.models import CONTROL_APP, RuleOverride
from staff.authorization import user_is_manager


@dataclass
class JobChange:
    """What a job becomes, and why. The last four are filled in by save."""

    appointment: Appointment
    vehicle: object
    address: object
    start: datetime.datetime
    notes: str
    # What the job is priced from; None leaves its lines alone.
    inputs: booking.JobInputs | None
    reason: str = ""
    text_customer: bool = True
    # A manager's reason for a time outside the scheduling rules.
    override_reason: str = ""
    # (off, reason) for "Don't use customer pricing for this job"; None keeps it.
    pricing_off: tuple | None = None
    # Add-ons outside the rules a manager is adding, and the reason.
    add_on_breaks: list = field(default_factory=list)
    add_on_reason: str = ""
    # A typed price before tax, made up by one on-site adjustment line.
    final_price: Decimal | None = None
    # Whether a price was typed, and the total typed after tax to keep
    # (billing.payments.price_for_total).
    typed: bool = False
    typed_total: Decimal | None = None
    # Check the rules with the job's own booked length, as Move lists the
    # days, rather than the length the price book gives it today.
    own_length: bool = False
    # Measure the drive even when neither the time nor the address changed.
    measure_drive: bool = False

    broken: list = field(default_factory=list)
    moved: bool = False
    changed_services: bool = False
    texted: bool = False

    @classmethod
    def keeping(cls, appointment, **changes):
        """The job as it is, but for changes."""
        inputs = booking.inputs_from_appointment(appointment)
        if inputs is not None:
            # An add-on outside the rules was allowed when it was booked.
            inputs.add_on_override = True
        kept = {
            "vehicle": appointment.vehicle, "address": appointment.service_address, "start": appointment.scheduled_start,
            "notes": appointment.notes, "inputs": inputs,
        }
        return cls(appointment, **{**kept, **changes})

    @property
    def is_moved(self):
        return self.start != self.appointment.scheduled_start or self.address != self.appointment.service_address


def same_inputs(old, new):
    return old is not None and (
        old.service.pk, old.vehicle_class.pk, getattr(old.size_variant, "pk", None), old.condition_level,
        sorted(a.pk for a in old.add_ons), old.crew_size, old.hand_amount, old.hand_minutes, old.customer_pricing,
    ) == (
        new.service.pk, new.vehicle_class.pk, getattr(new.size_variant, "pk", None), new.condition_level,
        sorted(a.pk for a in new.add_ons), new.crew_size, new.hand_amount, new.hand_minutes, new.customer_pricing,
    )


def only_pricing_changed(old, new):
    """Whether only the customer pricing changed, not the services."""
    return old is not None and same_inputs(old, dataclasses.replace(new, customer_pricing=old.customer_pricing))


def rule_ids(inputs, day):
    """The customer pricing rules a job would get on the day (decision 0171)."""
    if inputs is None or inputs.priced_by_hand:
        return []
    return sorted(rule.pk for rule in inputs.customer_rules(day))


def rules_broken(change):
    """[(start, [Reason])] when the change puts the job outside the
    scheduling rules: its date, time, address or services changed. A change
    to anything else, such as the notes, is not checked. May raise
    PricingError."""
    job = change.appointment
    old = booking.inputs_from_appointment(job)
    services_changed = change.inputs is not None and not same_inputs(old, change.inputs)
    if not (change.is_moved or services_changed):
        return []
    if change.own_length and not services_changed:
        reasons = availability.check(availability.job_from(job), change.start, exclude=job.pk, channel=CONTROL_APP)
        return [(change.start, reasons)] if reasons else []
    return booking.rules_broken(change.inputs or old, [change.start], change.address, job)


def save(request, change, said):
    """Save a change to a job. Raises RulesBroken, with the rules on
    change.broken, when it breaks a rule and a manager gave no reason, and
    PricingError or BookingError when it can't be priced or saved. Nothing
    is saved then. said(change) is the message to show."""
    job = change.appointment
    before = notify.snapshot(job)
    old_inputs, new_inputs = booking.inputs_from_appointment(job), change.inputs
    # Time Off is copied again as the change is sent; with Google down, the
    # check uses the last copy (decision 0057).
    calendar_sync.refresh_time_off_for_booking()
    old_day, new_day = booking.local_date(job.scheduled_start), booking.local_date(change.start)
    # A new date or vehicle can bring a customer pricing rule in or out.
    pricing_moved = new_inputs is not None and rule_ids(old_inputs, old_day) != rule_ids(new_inputs, new_day)
    change.changed_services = new_inputs is not None and (not same_inputs(old_inputs, new_inputs) or pricing_moved)
    change.moved = change.is_moved
    change.broken = rules_broken(change)
    if change.broken and not (user_is_manager(request.user) and change.override_reason.strip()):
        raise booking.RulesBroken(change.broken)
    with transaction.atomic():
        write(change, old_inputs, new_day)
    messages.success(request, said(change))
    action = RuleOverride.Action.MOVED if change.moved else RuleOverride.Action.CHANGED
    log_overrides(request, [job], change.broken, change.override_reason, action)
    log_add_on_overrides(request, [job], change.add_on_breaks, change.add_on_reason)
    if change.moved:
        scheduling_changes.job_moved(job, request.user)
    notify.appointment_changed(job, before, actor=request.user)
    warn_overlaps(request, job)


def write(change, old_inputs, new_day):
    """The job itself, its price, its payments' split and its change text."""
    job = change.appointment
    if change.pricing_off is not None:
        set_pricing_off(job, *change.pricing_off)
    if change.changed_services:
        reason = change.reason.strip()
        if not reason and only_pricing_changed(old_inputs, change.inputs):
            reason = "Customer pricing"
        booking.reprice(job, change.inputs, reason, on=new_day)
    if change.final_price is not None:
        booking.set_final_price(job, change.final_price, change.reason)
    if change.typed:
        booking.keep_typed_total(job, change.typed_total)
    job.refresh_from_db()
    job.vehicle = change.vehicle
    job.service_address = change.address
    job.scheduled_start = change.start
    job.notes = change.notes
    if change.moved or change.measure_drive:
        drive = drive_from_home(job.service_address, job.scheduled_start)
        job.drive_minutes = drive.minutes if drive else None
        job.drive_estimated = drive.estimated if drive else False
    job._change_reason = change.reason or "Details changed"
    job.save()
    # A new address or day can change the sales tax, and so the total.
    booking.resplit_payments(job, f"Job changed: {change.reason}" if change.reason else "Job changed")
    if (change.moved or change.changed_services) and job.status == Appointment.Status.BOOKED and change.text_customer:
        change.texted = booking_texts.change_notice(job) is not None


def set_pricing_off(appointment, off, words):
    """Record a manager's "Don't use customer pricing for this job"."""
    words = words.strip() if off else ""
    if (appointment.no_customer_pricing, appointment.no_customer_pricing_reason) == (off, words):
        return
    appointment.no_customer_pricing, appointment.no_customer_pricing_reason = off, words
    appointment._change_reason = f"Customer pricing off: {words}" if off else "Customer pricing on again"
    appointment.save(update_fields=["no_customer_pricing", "no_customer_pricing_reason"])


def log_overrides(request, appointments, broken, reason, action):
    by_start = {start: reasons for start, reasons in broken}
    for appointment in appointments:
        reasons = by_start.get(appointment.scheduled_start)
        if reasons:
            booking.log_override(appointment, reasons, reason, request.user, action)
    if broken:
        messages.warning(request, "Booked off hours. The reason is logged with the job.")


def log_add_on_overrides(request, appointments, breaks, reason):
    """Log a manager's add-on outside the rules on each job, with the reason
    (decision 0106)."""
    if not breaks:
        return
    for appointment in appointments:
        RuleOverride.objects.create(
            appointment=appointment, action=RuleOverride.Action.ADD_ONS, start=appointment.scheduled_start,
            rules_broken=breaks, reason=reason.strip(), made_by=request.user,
        )
    messages.warning(request, "Booked with an add-on outside the rules. The reason is logged with the job.")


def warn_overlaps(request, appointment):
    for other in booking.overlapping(appointment):
        when = timezone.localtime(other.scheduled_start).strftime("%a %b %-d at %-I:%M %p")
        messages.warning(request, f"This job overlaps {other.customer}'s job on {when}.")
