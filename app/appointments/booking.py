"""Booking, re-pricing and changing jobs from the control app.

Every price comes from the pricing engine through a quote (decision 0059):
booking issues a quote and copies its lines, and changing a job's services
issues a new quote, with the reason kept in the change history. What is on
the job keeps its price then (appointments.repricing, decision 0188).

Every booking is checked against the scheduling rules (scheduling.availability),
with the website's scheduling window for a booking from the website and the
control app's for every booking made in the control app (decision 0172).
The website can only book an open time. The owner can book outside a rule in
the control app after a warning naming it, with a reason that is logged
(RuleOverride).
"""

import calendar
import datetime
from dataclasses import dataclass, field, replace
from decimal import Decimal

from django.db import models, transaction
from django.db.models import ProtectedError, RestrictedError
from django.utils import timezone

from core.scheduling import time_on_site
from geo.drive import drive_from_home
from pricebook.models import PricebookVersion, PricedLine, PricingRules, Quote, Service
from pricebook.pricing import PricingError, crew_service_minutes, hand_description, issue_hand_quote, issue_quote, price_job, promotion_row, store_quote
from promotions import offers
from scheduling import availability
from scheduling.models import CONTROL_APP, WEBSITE, RuleOverride

from .models import Appointment, AppointmentLine, MatchFlag, RecurringSeries
from .repricing import QUOTED_KINDS, booked_lines, main_line, own_minutes, promotions_given, work_out

ZERO = Decimal("0.00")


class BookingError(ValueError):
    """The job cannot be booked or changed as asked."""


class RulesBroken(BookingError):
    """The job breaks scheduling rules. broken is [(start, [Reason])]."""

    def __init__(self, broken):
        self.broken = broken
        super().__init__("; ".join(f"{timezone.localtime(start):%a %b %-d, %-I:%M %p}: {', '.join(map(str, reasons))}" for start, reasons in broken))


@dataclass
class JobInputs:
    """What a job is priced from. A job at a condition level booked by quote,
    or booked from a quote request, carries the owner's hand price and time on
    site instead (decision 0103), without the add-ons added since, which have
    lines of their own (decision 0188)."""

    service: Service
    vehicle_class: object
    size_variant: object = None
    condition_level: int = None
    add_ons: list = field(default_factory=list)
    # The promotions to price with: a booked job's own, or for a new job, None
    # for the ones running when the price is set (decision 0189).
    promotions: list = None
    crew_size: int = None
    hand_amount: Decimal = None
    hand_minutes: int = None
    # A manager's override for an add-on that doesn't go with the service
    # (decision 0106), logged as a RuleOverride with the reason.
    add_on_override: bool = False
    # Whose job it is, for the customer's pricing rules (decision 0171),
    # unless a manager turned them off for the job.
    customer: object = None
    vehicle: object = None
    customer_pricing: bool = True
    # For add-ons being added to a booked job, by service id: a typed price
    # before tax, and the minutes of one with no standard price.
    add_on_prices: dict = field(default_factory=dict)
    add_on_minutes: dict = field(default_factory=dict)
    # For a booked job, the promotions picked by hand on Reprice, in place of
    # the ones it has. None leaves them, and an added service gets today's.
    picked_promotions: list = None
    # When the customer asked for the price, for a request that waited; now
    # when None.
    priced_at: datetime.datetime = None

    def customer_rules(self, on):
        """The customer's pricing rules in effect on the day for the vehicle."""
        from pricebook.customer_pricing import rules_for

        return rules_for(self.customer, self.vehicle, on) if self.customer_pricing else []

    @property
    def priced_by_hand(self):
        return self.hand_amount is not None

    def running_promotions(self):
        """The promotions to price a new job with."""
        if self.promotions is not None:
            return self.promotions
        return offers.covering(offers.active_at(self.priced_at), [self.service, *self.add_ons])

    def priced(self, on, **changes):
        """The new job as the pricing engine prices it, nothing saved."""
        return price_job(**{**self.engine_inputs(on), **changes})

    def engine_inputs(self, on, version=None):
        return {
            "service": self.service, "vehicle_class": self.vehicle_class, "size_variant": self.size_variant,
            "condition_level": self.condition_level, "add_ons": self.add_ons, "promotions": self.running_promotions(),
            "crew_size": self.crew_size, "on": on, "version": version or version_for(on), "check_promotion_dates": False,
            "allow_any_add_on": self.add_on_override, "customer_rules": self.customer_rules(on),
        }

    def pick_promotions(self, on, sent="", sent_auto=""):
        """Price a new job with the chip sent, or the promotions that pick
        themselves. Returns the chip row (promotions.offers.Row). May raise
        PricingError."""
        if self.priced_by_hand:
            self.promotions = []
            return offers.Row()
        running = self.running_promotions()
        # The ones a customer pricing rule beats are kept on the quote too, so
        # they count if the rule goes.
        units = self.priced(on, promotions=[]).units if running else []
        row = promotion_row(units, self.customer_rules(on), running, sent, sent_auto)
        self.promotions = row.promotions if row.by_hand else running
        return row

    def quote(self, on, version=None, address=None):
        if self.priced_by_hand:
            return issue_hand_quote(
                self.service,
                self.vehicle_class,
                self.hand_amount,
                self.hand_minutes,
                description=hand_description(self.service, self.condition_level, self.add_ons),
                crew_size=self.crew_size or self.service.default_crew_size,
                size_variant=self.size_variant,
                condition_level=self.condition_level,
                add_ons=self.add_ons,
                address=address,
                on=on,
                version=version or version_for(on),
            )
        return issue_quote(address=address, **self.engine_inputs(on, version))


def version_for(day):
    """The published pricebook in effect on a day. A day before the first
    version took effect, such as a past job entered late, uses today's."""
    return PricebookVersion.current(day) or PricebookVersion.current()


def inputs_from_appointment(appointment):
    """The inputs a job was priced from: its quote's, or for a job booked
    without one, such as an imported job, read from its lines. None when
    nothing on it came from the pricebook."""
    quote = appointment.quote
    if quote is not None:
        hand_amount = hand_minutes = None
        if quote.priced_by_hand:
            # The agreed price and time, without the add-ons added since.
            lines = booked_lines(appointment)
            hand = main_line(lines)
            hand_amount = hand.amount if hand else quote.total_before_tax
            minutes = appointment.time_on_site_minutes
            hand_minutes = (quote.time_on_site_minutes if minutes is None else minutes) - sum(
                own_minutes(line, appointment.crew_size, quote.pricebook_version) for line in lines if line.kind == PricedLine.Kind.ADD_ON)
        return JobInputs(
            quote.service,
            quote.vehicle_class,
            quote.size_variant,
            quote.condition_level,
            list(quote.add_ons.all()),
            list(quote.promotions.all()),
            appointment.crew_size,
            hand_amount=hand_amount,
            hand_minutes=hand_minutes,
            **whose(appointment),
        )
    lines = booked_lines(appointment)
    main = main_line(lines)
    if main is None or main.vehicle_class is None:
        return None
    return JobInputs(
        main.service,
        main.vehicle_class,
        next((line.size_variant for line in lines if line.size_variant), None),
        main.condition_level,
        [line.service for line in lines if line.kind == PricedLine.Kind.ADD_ON and line.service],
        [line.promotion for line in lines if line.kind == PricedLine.Kind.PROMOTION and line.promotion],
        appointment.crew_size,
        **whose(appointment),
    )


def whose(appointment):
    """The job's customer and vehicle, for its customer pricing rules."""
    return {"customer": appointment.customer, "vehicle": appointment.vehicle,
            "customer_pricing": not appointment.no_customer_pricing}


def local_date(moment):
    return timezone.localtime(moment).date()


def job_to_place(inputs, day, address=None, appointment=None):
    """The job as the availability check sees it: the time on site priced
    for its date, its main service and its address's location. A booked job
    takes the time its change gives it (repricing.work_out), and one not
    priced from the pricebook its booked time."""
    point = address.point if address is not None else None
    if inputs is None:
        minutes = appointment.time_on_site_minutes if appointment is not None else None
        return availability.Job(minutes or 0, point=point)
    if appointment is not None:
        return availability.Job(work_out(appointment, inputs, day).minutes, inputs.service.pk, inputs.service.name, point)
    if inputs.priced_by_hand:
        return availability.Job(inputs.hand_minutes, inputs.service.pk, inputs.service.name, point)
    job = price_job(
        inputs.service, inputs.vehicle_class, size_variant=inputs.size_variant, condition_level=inputs.condition_level,
        add_ons=inputs.add_ons, crew_size=inputs.crew_size, on=day, version=version_for(day), check_promotion_dates=False,
        allow_any_add_on=inputs.add_on_override,
    )
    return availability.Job(job.time_on_site.total_minutes, inputs.service.pk, inputs.service.name, point)


def rules_broken(inputs, starts, address=None, appointment=None, channel=CONTROL_APP):
    """[(start, [Reason])] for each start that breaks a scheduling rule.
    appointment is the job being changed, left out of its own day. channel
    picks the scheduling window: the control app's unless the website books."""
    exclude = appointment.pk if appointment is not None else None
    found = []
    for start in starts:
        job = job_to_place(inputs, local_date(start), address, appointment)
        reasons = availability.check(job, start, exclude=exclude, channel=channel)
        if reasons:
            found.append((start, reasons))
    return found


# The rules that can be judged before the services are chosen: the day, the
# arrival time, Time Off, and two jobs a day (decisions 0097 and 0158).
RULES_WITHOUT_SERVICES = {"day", "start_time", "time_off", "capacity"}


def rules_broken_without_services(start, address=None, appointment=None):
    """[(start, [Reason])] for a start, before the job's services are known:
    only the rules in RULES_WITHOUT_SERVICES."""
    job = availability.Job(0, None, "a job with no services chosen yet", address.point if address is not None else None)
    exclude = appointment.pk if appointment is not None else None
    reasons = [reason for reason in availability.check(job, start, exclude=exclude, channel=CONTROL_APP)
               if reason.rule in RULES_WITHOUT_SERVICES]
    return [(start, reasons)] if reasons else []


# What a job that keeps its date, time and address can break: only what its new
# length runs into, closing time and the job buffer (decision 0188).
RULES_OF_LENGTH = set(availability.RULE_NAMES) - RULES_WITHOUT_SERVICES


def rules_broken_by_length(appointment, inputs):
    """[(start, [Reason])] when a job staying where it is gets longer and its
    new length doesn't fit; a job no longer than booked is not checked."""
    start = appointment.scheduled_start
    day = local_date(start)
    job = job_to_place(inputs, day, appointment.service_address, appointment)
    if job.minutes <= (appointment.time_on_site_minutes or 0):
        return []
    found = availability.check(job, start, rules=availability.load_rules(day, day), exclude=appointment.pk, window=False)
    reasons = [reason for reason in found if reason.rule in RULES_OF_LENGTH]
    return [(start, reasons)] if reasons else []


def log_override(appointment, reasons, reason, user, action=RuleOverride.Action.BOOKED):
    """Log a manager's booking or move outside the rules: the rules broken,
    in the alert's plain words, the reason, the start, who and when."""
    return RuleOverride.objects.create(
        appointment=appointment, action=action, start=appointment.scheduled_start,
        rules_broken=[broken.text for broken in reasons], reason=reason.strip(), made_by=user,
    )


def lock_day(day):
    """Hold the day until the transaction ends, so two bookings for one day
    are checked one after the other: the second sees the first's job and
    the availability check refuses a time the first took (public-api.md).
    A PostgreSQL advisory lock, keyed on the date, released at commit or
    rollback."""
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [DAY_LOCK, day.toordinal()])


# The first key of the per-day booking lock; the second is the date.
DAY_LOCK = 4_101


def job_from_quote(quote, address=None):
    """A website quote as the availability check sees it: the time on site
    the customer was shown."""
    point = address.point if address is not None else None
    return availability.Job(quote.time_on_site_minutes, quote.service_id, quote.service.name, point)


def check_online(inputs, start, address=None, quote=None):
    """Raise RulesBroken unless start is open for the job, after taking the
    day's lock. Run inside the booking's transaction. With quote, the job
    takes the quote's time on site. The website's scheduling window applies."""
    lock_day(local_date(start))
    if quote is not None:
        reasons = availability.check(job_from_quote(quote, address), start, channel=WEBSITE)
        broken = [(start, reasons)] if reasons else []
    else:
        broken = rules_broken(inputs, [start], address, channel=WEBSITE)
    if broken:
        raise RulesBroken(broken)


@transaction.atomic
def book_online(customer, vehicle, start, inputs, *, address=None, notes="", quote=None, **fields):
    """A booking from the website: only an open time, never an override.
    Time Off is copied again first, unless the copy is under a minute old;
    with Google down the last copy is used (decision 0057). The day is
    locked while the time is checked and the job written, so two visitors
    can never book the same time. With quote, the website's quote is booked
    as it was issued, its lines copied exactly (decision 0059); fields are
    the appointment's own details, such as the payment method."""
    from calendars.sync import refresh_time_off_for_booking

    refresh_time_off_for_booking()
    check_online(inputs, start, address, quote)
    if quote is None:
        return book(customer, vehicle, start, inputs, address=address, notes=notes, source=Appointment.Source.WEBSITE)
    drive = drive_from_home(address, start)
    return Appointment.book_from_quote(
        quote,
        customer=customer,
        vehicle=vehicle,
        service_address=address,
        scheduled_start=start,
        source=Appointment.Source.WEBSITE,
        notes=notes,
        status=Appointment.Status.BOOKED,
        drive_minutes=drive.minutes if drive else None,
        drive_estimated=drive.estimated if drive else False,
        **fields,
    )


@transaction.atomic
def book_request(quote, customer, vehicle, start, *, address=None, user=None, may_override=False, override_reason="",
                 notes="", **fields):
    """Book a website request from the control app (returning-customers.md,
    control-app.md): a quote request's hand price, an offline request priced
    for its day, or an approved second vehicle. The quote is booked as
    issued, through the same availability check as the website, with the
    day locked, but with the control app's scheduling window. A manager can
    book outside a rule with a reason, which is logged, as on the booking
    form. Booked in the control app, so it is
    confirmed (decision 0112)."""
    from calendars.sync import refresh_time_off_for_booking

    from .confirmation import confirmed_fields

    if Appointment.objects.filter(quote=quote).exists():
        raise BookingError("That quote has already been booked.")
    refresh_time_off_for_booking()
    lock_day(local_date(start))
    reasons = availability.check(job_from_quote(quote, address), start, channel=CONTROL_APP)
    if reasons and not (may_override and override_reason.strip()):
        raise RulesBroken([(start, reasons)])
    drive = drive_from_home(address, start)
    appointment = Appointment.book_from_quote(
        quote,
        customer=customer,
        vehicle=vehicle,
        service_address=address,
        scheduled_start=start,
        source=Appointment.Source.WEBSITE,
        notes=notes,
        status=Appointment.Status.BOOKED,
        drive_minutes=drive.minutes if drive else None,
        drive_estimated=drive.estimated if drive else False,
        is_test=customer.is_test,
        **confirmed_fields(Appointment.ConfirmedHow.CONTROL_APP, user),
        **fields,
    )
    if reasons:
        log_override(appointment, reasons, override_reason, user)
    # Booked in the control app: the booking confirmation, if the customer
    # agreed to texts (messaging.outbox checks).
    from messaging import booking_texts
    from messaging.models import Message

    booking_texts.booking_confirmation(appointment, Message.Trigger.STAFF)
    return appointment


@transaction.atomic
def book(customer, vehicle, start, inputs, *, address=None, notes="", series=None, source=Appointment.Source.OWNER):
    """Book one job: issue a quote priced from the pricebook in effect on its
    date, with the sales tax for its address, copy the quote's lines onto the
    new appointment, and work out the drive from the home base."""
    from .confirmation import confirmed_fields

    quote = inputs.quote(on=local_date(start), address=address)
    drive = drive_from_home(address, start)
    return Appointment.book_from_quote(
        quote,
        customer=customer,
        vehicle=vehicle,
        service_address=address,
        scheduled_start=start,
        source=source,
        notes=notes,
        series=series,
        status=Appointment.Status.BOOKED,
        drive_minutes=drive.minutes if drive else None,
        drive_estimated=drive.estimated if drive else False,
        **(confirmed_fields(Appointment.ConfirmedHow.CONTROL_APP) if source == Appointment.Source.OWNER else {}),
    )


def add_months(day, months):
    """The same day of the month, months later, or that month's last day."""
    month_index = day.month - 1 + months
    year, month = day.year + month_index // 12, month_index % 12 + 1
    return day.replace(year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1]))


def series_dates(first, frequency, visits):
    """The visit dates of a repeating series, from the first visit."""
    step = 1 if frequency == RecurringSeries.Frequency.MONTHLY else 3
    return [add_months(first, step * number) for number in range(visits)]


def series_starts(first_start, frequency, visits):
    """The start of each visit of a series, at the same Eastern time of day."""
    first = timezone.localtime(first_start)
    return [
        timezone.make_aware(datetime.datetime.combine(day, first.time().replace(tzinfo=None)))
        for day in series_dates(first.date(), frequency, visits)
    ]


@transaction.atomic
def book_series(customer, vehicle, first_start, inputs, frequency, visits, *, address=None, notes=""):
    """Book a repeating Monthly or Quarterly Maintenance series: one job per
    visit at the same time of day, each priced from the pricebook in effect
    on its own date. A promotion comes off the first visit only (decision
    0189)."""
    if inputs.service.kind != Service.Kind.MAINTENANCE_PLAN:
        raise BookingError("Only a maintenance plan can be booked as a repeating series.")
    if not 2 <= visits <= 24:
        raise BookingError("A series has 2 to 24 visits.")
    first = timezone.localtime(first_start)
    dates = series_dates(first.date(), frequency, visits)
    series = RecurringSeries.objects.create(
        customer=customer, vehicle=vehicle, service=inputs.service, frequency=frequency,
        starts_on=dates[0], ends_on=dates[-1], notes=notes,
    )
    for day in dates:
        start = timezone.make_aware(datetime.datetime.combine(day, first.time().replace(tzinfo=None)))
        book(customer, vehicle, start, inputs, address=address, notes=notes, series=series)
        inputs = replace(inputs, promotions=[])
    return series


def _replace_quoted_lines(appointment, quote):
    kept = list(appointment.lines.exclude(kind__in=QUOTED_KINDS).order_by("position", "id"))
    appointment.lines.filter(kind__in=QUOTED_KINDS).delete()
    position = 0
    for quote_line in quote.lines.all():
        AppointmentLine.objects.create(
            appointment=appointment,
            **{name: getattr(quote_line, name) for name in PricedLine.COPIED_FIELDS} | {"position": position},
        )
        position += 1
    for line in kept:
        line.position = position
        line.save(update_fields=["position"])
        position += 1


@transaction.atomic
def reprice(appointment, inputs, reason="", version=None, on=None, rediscount=False, log=True):
    """Change a booked job's services: issue a new quote and replace the lines
    it priced. What is on the job keeps its price (repricing.work_out); a
    version prices the whole job again from it, only for the pricebook's
    booked-jobs review. rediscount works out its discounts again. The reason
    is kept in the job's change history, with log off by the caller; adding or
    taking off an add-on at its standard price needs none. on is the job's new
    date when it is moving too. Returns what the job became, or None with a
    version."""
    from billing import covers

    if appointment.status != Appointment.Status.BOOKED:
        raise BookingError("Only a booked job can be re-priced.")
    reason, on = reason.strip(), on or local_date(appointment.scheduled_start)
    job = None if version is not None else work_out(appointment, inputs, on, rediscount)
    if not reason and (job is None or job.needs_reason):
        raise BookingError("Give a reason for changing the job's services.")
    if job is None:
        # The whole job from another version, with its promotions as given.
        inputs = replace(inputs, promotions=promotions_given(appointment))
        quote = inputs.quote(on=on, version=version, address=appointment.service_address)
    else:
        quote = store_quote(job, job.time_on_site, address=appointment.service_address, on=on, full_day=job.full_day,
                            priced_by_hand=job.priced_by_hand)
    _replace_quoted_lines(appointment, quote)
    appointment.quote = quote
    covers.repriced(appointment)
    appointment.crew_size = quote.crew_size
    appointment.setup_minutes = quote.setup_minutes
    appointment.service_minutes = quote.service_minutes
    appointment.breakdown_minutes = quote.breakdown_minutes
    appointment.typed_total = None
    why = reason or " · ".join(job.words)
    appointment._change_reason = why
    if log:
        appointment.save()
    else:
        appointment.save_without_historical_record()
    resplit_payments(appointment, f"Re-priced: {why}"[:300])
    return job


def resplit_payments(appointment, cause):
    """Its payments' splits worked out again for its new total (decision 0170)."""
    from billing import payments

    payments.resplit(appointment, cause)


def one_person_service_hours(appointment):
    hours = [line.one_person_service_hours for line in appointment.lines.all() if line.one_person_service_hours is not None]
    return sum(hours, Decimal("0")) if hours else None


def pricing_rules_for(appointment):
    """The crew rules in effect on the job's date (decision 0161), or, before
    any version took effect, those of the version the job was priced from."""
    version = PricebookVersion.current(local_date(appointment.scheduled_start))
    if version is None:
        line = appointment.lines.filter(pricebook_version__isnull=False).select_related("pricebook_version").first()
        version = line.pricebook_version if line else None
    return PricingRules.objects.filter(version=version).first() if version else None


def crew_hours(appointment, rules):
    """The one-person service hours to recalculate a job's time from: its
    services priced as booked under the rules' version, so a Monthly
    Maintenance booked before decision 0161 takes 75% of the Full Detail
    hours, or its booked hours for a job that version can't price, such as
    one priced by hand. The job's lines and price never change."""
    booked = one_person_service_hours(appointment)
    inputs = inputs_from_appointment(appointment)
    if rules is None or inputs is None or inputs.priced_by_hand or (appointment.quote_id and appointment.quote.priced_by_hand):
        return booked
    try:
        job = price_job(
            inputs.service, inputs.vehicle_class, size_variant=inputs.size_variant, condition_level=inputs.condition_level,
            add_ons=inputs.add_ons, crew_size=1, version=rules.version,
            check_promotion_dates=False, allow_any_add_on=True,
        )
    except (PricingError, ValueError):
        return booked
    return job.one_person_service_hours


@transaction.atomic
def change_crew_size(appointment, crew_size):
    """Recalculate the service time and time on site for a different crew:
    the crew factor in effect on the job's date on its service hours, and
    setup and breakdown divided by the crew (decisions 0061 and 0161). The
    price does not change."""
    if crew_size not in (1, 2):
        raise BookingError("A crew is one or two people.")
    if crew_size == appointment.crew_size:
        return appointment
    appointment.crew_size = crew_size
    rules = pricing_rules_for(appointment)
    hours = crew_hours(appointment, rules)
    if hours is not None and rules is not None:
        stay = time_on_site(crew_service_minutes(hours, crew_size, rules), crew_size)
        appointment.setup_minutes = stay.setup_minutes
        appointment.service_minutes = stay.service_minutes
        appointment.breakdown_minutes = stay.breakdown_minutes
    appointment._change_reason = f"Crew changed to {crew_size}"
    appointment.save()
    return appointment


def overlapping(appointment):
    """Other jobs that day, not canceled, whose time on site overlaps this one's."""
    day = local_date(appointment.scheduled_start)
    start = appointment.scheduled_start
    end = appointment.ends_at or start
    found = []
    for other in Appointment.objects.exclude(pk=appointment.pk).exclude(status=Appointment.Status.CANCELED).filter(
        scheduled_start__date=day
    ).select_related("customer"):
        other_end = other.ends_at or other.scheduled_start
        if (other.scheduled_start < end and start < other_end) or other.scheduled_start == start:
            found.append(other)
    return found


@transaction.atomic
def set_status(appointment, status):
    """Booked or completed. Completing records when. A job is canceled with
    cancel(), and a canceled job stays canceled."""
    if appointment.status == Appointment.Status.CANCELED:
        raise BookingError("A canceled job stays canceled. Book a new job instead.")
    if status not in (Appointment.Status.BOOKED, Appointment.Status.COMPLETED):
        raise BookingError("A job is marked booked or completed. Use Cancel job to cancel it.")
    appointment.status = status
    if status == Appointment.Status.COMPLETED:
        appointment.completed_at = appointment.completed_at or timezone.now()
    else:
        appointment.completed_at = None
    appointment._change_reason = f"Marked {appointment.get_status_display().lower()}"
    appointment.save()
    return appointment


ADJUSTMENT_DESCRIPTION = "On-site adjustment"


@transaction.atomic
def set_final_price(appointment, final_price, reason):
    """Make the job's total the final price with one on-site adjustment line
    for the difference, carrying its reason. A final price equal to the total
    without an adjustment removes the adjustment."""
    if appointment.status == Appointment.Status.CANCELED:
        raise BookingError("A canceled job has no final price.")
    if final_price < 0:
        raise BookingError("The final price cannot be below zero.")
    covered = sum((line.amount for line in appointment.lines.all() if line.covered), ZERO)
    if final_price < covered:
        raise BookingError(f"A gift card covers ${covered:,.2f} of this price. Take its payment off first.")
    appointment.lines.filter(kind=PricedLine.Kind.ADJUSTMENT, description=ADJUSTMENT_DESCRIPTION).delete()
    difference = final_price - appointment.total_before_tax
    if difference:
        if not reason.strip():
            raise BookingError("Give the reason for the on-site adjustment.")
        last = appointment.lines.order_by("-position").first()
        AppointmentLine.objects.create(
            appointment=appointment,
            position=(last.position + 1) if last else 0,
            kind=PricedLine.Kind.ADJUSTMENT,
            description=ADJUSTMENT_DESCRIPTION,
            amount=difference,
            reason=reason.strip(),
        )
    keep_typed_total(appointment, None)
    resplit_payments(appointment, f"On-site adjustment: {reason.strip()}" if difference else "On-site adjustment removed")
    return appointment


def keep_typed_total(appointment, total):
    """Record the total typed after tax that the job's tax makes up a cent
    of (decision 0177), or None once the price is set any other way."""
    if appointment.typed_total != total:
        appointment.typed_total = total
        Appointment.objects.filter(pk=appointment.pk).update(typed_total=total)


# Canceling and removing jobs (decision 0095).


def visits_from(appointment, later=False):
    """The job, or with later, it and its series' later booked visits."""
    if not later or appointment.series_id is None:
        return [appointment]
    return list(
        Appointment.objects.filter(
            series_id=appointment.series_id, scheduled_start__gte=appointment.scheduled_start, status=Appointment.Status.BOOKED,
        ).order_by("scheduled_start")
    )


def end_series_if_done(series):
    """A series with no booked visits left stops repeating."""
    if series is not None and not series.appointments.filter(status=Appointment.Status.BOOKED).exists():
        series.active = False
        series.save(update_fields=["active"])


@transaction.atomic
def cancel(appointment, canceled_by, user, later=False):
    """Cancel a booked job, or with later, it and its series' later visits.
    Each stays as the same record, marked canceled, with who canceled (the
    customer or the business), who pressed the button and when. A canceled
    job frees its time at once: the availability check and every list of
    booked jobs leave it out."""
    if appointment.status != Appointment.Status.BOOKED:
        raise BookingError("Only a booked job can be canceled.")
    if canceled_by not in Appointment.CanceledBy.values:
        raise BookingError("Say who canceled: the customer or Dixie Detail.")
    now = timezone.now()
    jobs = visits_from(appointment, later)
    for job in jobs:
        job.status = Appointment.Status.CANCELED
        job.canceled_by = canceled_by
        job.canceled_at = now
        job.canceled_by_user = user
        job.completed_at = None
        job._change_reason = Appointment.CanceledBy(canceled_by).label
        job.save()
    close_requests(jobs, now)
    end_series_if_done(appointment.series)
    return jobs


def reopen_requests(ids):
    """A website request booked as one of these jobs goes back to waiting
    for the owner when the job is removed as created by mistake: a quote
    request keeps its quote, description and photos (decision 0102)."""
    from publicapi.models import QuoteRequest, SecondVehicleRequest, TimeRequest

    QuoteRequest.objects.filter(appointment_id__in=ids).update(status=QuoteRequest.Status.NEW, appointment=None, closed_at=None)
    TimeRequest.objects.filter(appointment_id__in=ids).update(status=TimeRequest.Status.NEW, appointment=None, decided_at=None, decided_by=None)
    SecondVehicleRequest.objects.filter(appointment_id__in=ids).update(
        status=SecondVehicleRequest.Status.NEW, appointment=None, decided_at=None, decided_by=None,
    )


def close_requests(jobs, now):
    """A quote request booked as a canceled job closes with it, so its photos
    are deleted QUOTE_REQUEST_PHOTO_DAYS later (decision 0099)."""
    from publicapi.models import QuoteRequest

    QuoteRequest.objects.filter(appointment__in=jobs, status=QuoteRequest.Status.BOOKED).update(
        status=QuoteRequest.Status.CANCELED, closed_at=now,
    )


# A quote's own parts, deleted with it: its lines and its website number.
QUOTE_PARTS = {"lines", "web"}


def quote_in_use(quote):
    """Whether anything but the quote's own parts refers to it: a job, a
    quote request, an offline request or any other record, hidden
    references included. Change history (which never protects) is not
    counted."""
    for relation in Quote._meta.get_fields(include_hidden=True):
        if not (relation.auto_created and not relation.concrete):
            continue
        if relation.get_accessor_name() in QUOTE_PARTS or relation.on_delete is models.DO_NOTHING:
            continue
        if relation.related_model._base_manager.filter(**{relation.field.name: quote}).exists():
            return True
    return False


def delete_unused_quotes(quote_ids):
    """Delete the quotes nothing refers to any more; keep the rest. A quote
    whose parts are still protected, such as a website number a second
    vehicle request holds, is kept too. Returns how many were deleted."""
    deleted = 0
    for quote in Quote.objects.filter(pk__in=quote_ids):
        if quote_in_use(quote):
            continue
        try:
            with transaction.atomic():
                quote.delete()
        except (ProtectedError, RestrictedError):
            continue
        deleted += 1
    return deleted


def removal_refused(jobs):
    """Why these jobs can't be removed for good, or None."""
    for job in jobs:
        if job.payments.exists():
            return "A payment is recorded, so it can't be removed. Cancel it instead." if len(jobs) == 1 else (
                f"The {local_date(job.scheduled_start):%b %-d} visit has a payment recorded. Cancel these visits instead."
            )
        if job.assignments.filter(payout__isnull=False).exists():
            return "Someone was paid for this job. Cancel it instead of removing it."
    return None


@transaction.atomic
def remove(appointment, later=False):
    """Delete a job created by mistake, or with later, it and its series'
    later visits, as if they never existed: their lines, staff assignments,
    flags, override and review records, change history, and every quote
    they were priced from that nothing else uses. A series left with no
    visits goes too. A job with a payment can't be removed."""
    jobs = visits_from(appointment, later)
    refused = removal_refused(jobs)
    if refused:
        raise BookingError(refused)
    ids = [job.pk for job in jobs]
    quote_ids = set(Appointment.history.filter(id__in=ids, quote__isnull=False).values_list("quote_id", flat=True))
    series = appointment.series
    reopen_requests(ids)
    # Texts still queued for them are never sent; sent ones stay in the log.
    from messaging import booking_texts

    booking_texts.removed(ids)
    MatchFlag.objects.filter(appointment_id__in=ids).delete()
    Appointment.objects.filter(pk__in=ids).delete()
    # Deleting adds a last history record; remove it with the rest.
    Appointment.history.filter(id__in=ids).delete()
    AppointmentLine.history.filter(appointment_id__in=ids).delete()
    delete_unused_quotes(quote_ids)
    if series is not None:
        if series.appointments.exists():
            end_series_if_done(series)
        else:
            series.delete()
    return len(ids)
