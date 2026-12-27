"""The pricing engine: the only place a price is worked out (decision 0059).

price_job() takes a service, vehicle class, size variant, condition level,
add-ons, promotions and crew size, and returns the priced lines, the total
before tax and the service time, as docs/reference/pricing.md describes:

1. Base price, looked up by service, vehicle class and size variant. A
   maintenance plan is a percentage of Full Detail (a derived price rule).
2. Condition adjustment, for the services that take a condition level in
   the version (Full Detail and Interior Only, decision 0103): the level's
   percentage of the base price, rounded to the whole dollar, and the same
   percentage of the base service hours, unrounded. A level booked by quote
   has no price: price_job refuses it with BookedByQuote, and the owner
   prices the job by hand (issue_hand_quote).
3. Add-ons, at their own price and hours; the condition level never changes
   them. An add-on goes only with the services the version lists for it
   (AddOnFit, decision 0106): price_job refuses any other with
   AddOnNotOffered, unless a manager's override allows it.
4. Discounts: the promotions given and the customer's pricing rules in
   effect (decision 0171). Which promotions a price gets is
   promotions.offers (decision 0189). Each service, with its condition line, gets at
   most one discount; when several could apply, the combination with the
   lowest total is used (best_discounts). A discount is its own line, never
   below zero, and never changes the time.

A booked job that is changed is not priced again as a whole: what is on it
keeps its price, and only the lines that changed are worked out, by
appointments.repricing from the pieces here (decision 0188).

issue_hand_quote() stores a price and time on site the owner typed as a
quote record too (decision 0059), for a quote request or a job at a
condition level booked by quote.

Sales tax is not a priced line: issue_quote() adds it for the service
address at the rate in effect on the day of service (billing.tax), and
stores the result as a quote, the price of record a booking copies.

How a vehicle class is priced is its price basis. Only the fixed price list
is built; another basis, such as per foot of length, is a new class in
PRICE_BASES and a new VehicleClass.PriceBasis choice, with nothing else changed
(decision 0060).
"""

import itertools
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone

from billing.tax import tax_line
from core.scheduling import TimeOnSite, current_values, round_to_nearest, time_on_site
from promotions.offers import make_row
from vehicles.models import VehicleClass

from .models import (
    ConditionLevel,
    DerivedPriceRule,
    Price,
    PricebookVersion,
    PricedLine,
    PricingRules,
    Quote,
    QuoteLine,
    Service,
)

CENT = Decimal("0.01")
DOLLAR = Decimal("1")
ZERO = Decimal("0.00")


class PricingError(ValueError):
    """The job cannot be priced as asked."""


class NotPriced(PricingError):
    """The combination is not in the pricebook, so it does not exist."""


class AddOnNotOffered(PricingError):
    """An add-on that doesn't go with the service in this version (decision
    0106). unfit holds the add-ons."""

    def __init__(self, message, unfit=()):
        super().__init__(message)
        self.unfit = list(unfit)


def unfit_add_ons(version, service, add_ons):
    """The add-ons that don't go with the service in the version."""
    fits = version.add_on_ids_for(service)
    return [add_on for add_on in add_ons if add_on.pk not in fits]


def add_on_rule_text(add_on, service):
    """The plain words for an add-on outside the rules."""
    return f"{add_on} doesn't go with {service}"


class BookedByQuote(PricingError):
    """The condition level is booked by quote: the job has no price or time
    until the owner prices it by hand (decision 0103)."""


def to_cents(amount):
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def format_percent(percent):
    """10.000 as "10", 12.5 as "12.5"."""
    text = f"{percent:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def format_hours(hours):
    """6.50 as "6.5", 4.00 as "4", 4.875 as "4.875": exact, never rounded
    (Monthly Maintenance hours have three places, decision 0161)."""
    return format_percent(Decimal(hours))


@dataclass(frozen=True)
class BasePrice:
    price: Decimal
    one_person_service_hours: Decimal
    # The size variant the price is for: None when the service ignores size.
    size_variant: object


class PriceListBasis:
    """The fixed price list: one price per service, vehicle class and size
    variant, from the price matrix."""

    def base_price(self, version, service, vehicle_class, size_variant):
        prices = Price.objects.filter(version=version, service=service, vehicle_class=vehicle_class)
        # A service that ignores size, such as Exterior Only, has one price
        # per class with no size variant.
        price = (size_variant and prices.filter(size_variant=size_variant).first()) or prices.filter(
            size_variant__isnull=True
        ).first()
        if price is None:
            size = f", size {size_variant.value}" if size_variant else ""
            raise NotPriced(f"{service} is not priced for {vehicle_class}{size}.")
        return BasePrice(price.price, price.one_person_service_hours, price.size_variant)


PRICE_BASES = {
    VehicleClass.PriceBasis.PRICE_LIST: PriceListBasis(),
}


def base_price(version, service, vehicle_class, size_variant=None):
    """The base price and one-person service hours of one service, before the
    condition adjustment. A derived service takes a percentage of its base
    service's price, rounded to the cent, and a percentage of its service
    hours, exact (Monthly Maintenance 75%, decision 0161): service time is
    rounded once, for the crew, after add-ons and the crew factor."""
    basis = PRICE_BASES[vehicle_class.price_basis]
    rule = DerivedPriceRule.objects.filter(version=version, service=service).select_related("base_service").first()
    if rule is None:
        return basis.base_price(version, service, vehicle_class, size_variant)
    base = basis.base_price(version, rule.base_service, vehicle_class, size_variant)
    hours = base.one_person_service_hours
    if rule.hours_percent != 100:
        hours = hours * rule.hours_percent / 100
        # Exact, without trailing zeros or an exponent: 4.875, 3.
        hours = hours.quantize(Decimal(1)) if hours == hours.to_integral_value() else hours.normalize()
    return BasePrice(to_cents(base.price * rule.percent / 100), hours, base.size_variant)


@dataclass
class LineDraft:
    """A priced line not yet stored, with the fields of PricedLine."""

    kind: str
    description: str
    amount: Decimal
    one_person_service_hours: Decimal = None
    vehicle_class_name: str = ""
    size_variant_value: int = None
    size_variant_label: str = ""
    condition_level: int = None
    service: object = None
    promotion: object = None
    customer_price_rule: object = None
    pricebook_version: object = None
    vehicle_class: object = None
    size_variant: object = None


@dataclass
class PricedJob:
    version: PricebookVersion
    service: Service
    vehicle_class: VehicleClass
    size_variant: object
    condition_level: int
    add_ons: list
    promotions: list
    crew_size: int
    customer_rules: list = field(default_factory=list)
    lines: list = field(default_factory=list)
    total_before_tax: Decimal = ZERO
    one_person_service_hours: Decimal = Decimal("0")
    # Service time for the crew, rounded to the nearest 15 minutes.
    service_minutes: int = 0
    full_day_time_on_site_hours: Decimal = None
    # What a discount can come off (Unit).
    units: list = field(default_factory=list)

    @property
    def time_on_site(self):
        """Setup + service time + breakdown for this crew."""
        return time_on_site(self.service_minutes, self.crew_size)

    @property
    def one_person_time_on_site(self):
        return time_on_site(round_to_nearest(self.one_person_service_hours * 60, 1), 1)

    @property
    def full_day(self):
        """Flagged for a second person: one-person time on site at or above the threshold."""
        return self.one_person_time_on_site.total_minutes >= self.full_day_time_on_site_hours * 60


def crew_service_minutes(one_person_service_hours, crew_size, rules):
    """Service time for the crew: one-person hours, times the two-person
    factor for two people, rounded once to the rounding step (pricing.md)."""
    factor = rules.two_person_time_factor if crew_size == 2 else Decimal("1")
    return round_to_nearest(Decimal(one_person_service_hours) * 60 * factor, rules.service_time_rounding_minutes)


def service_line(version, service, vehicle_class, base, kind, condition_level=None):
    return LineDraft(
        kind=kind,
        description=service.name,
        amount=base.price,
        one_person_service_hours=base.one_person_service_hours,
        vehicle_class_name=vehicle_class.name,
        size_variant_value=base.size_variant.value if base.size_variant else None,
        size_variant_label=base.size_variant.label if base.size_variant else "",
        condition_level=condition_level,
        service=service,
        pricebook_version=version,
        vehicle_class=vehicle_class,
        size_variant=base.size_variant,
    )


def condition_line(line, level):
    """The condition line a level adds to a main service's line: its
    percentage of that line's price, rounded to the whole dollar, and of its
    hours, unrounded (decision 0065)."""
    adjustment = (line.amount * level.adjustment_percent / 100).quantize(DOLLAR, rounding=ROUND_HALF_UP)
    hours = line.one_person_service_hours
    return LineDraft(
        kind=PricedLine.Kind.CONDITION,
        description=f"Condition level {level.level} (+{format_percent(level.adjustment_percent)}%)",
        amount=to_cents(adjustment),
        one_person_service_hours=None if hours is None else hours * level.adjustment_percent / 100,
        condition_level=level.level,
        service=line.service,
        pricebook_version=level.version,
        vehicle_class_name=line.vehicle_class_name,
        vehicle_class=line.vehicle_class,
    )


def discount_line(discount, amount, version):
    """The line of a discount that takes amount off."""
    return LineDraft(
        kind=PricedLine.Kind.CUSTOMER_PRICE if discount.rule is not None else PricedLine.Kind.PROMOTION,
        description=discount.name,
        amount=-amount,
        promotion=discount.promotion,
        customer_price_rule=discount.rule,
        pricebook_version=version,
    )


def level_of(version, service, number):
    """The version's condition level with that number, for a service that
    takes one. Raises BookedByQuote for one with no price."""
    if number is None:
        raise PricingError(f"{service} needs a condition level.")
    level = ConditionLevel.objects.filter(version=version, level=number).first()
    if level is None:
        raise PricingError(f"Condition level {number} is not in pricebook version {version.number}.")
    if level.booked_by_quote:
        raise BookedByQuote(f"{service} at condition level {level.level} is priced by hand.")
    return level


def check_bookable(service):
    if service.kind == Service.Kind.ADD_ON:
        raise PricingError(f"{service} is an add-on: it can't be booked on its own.")
    if service.kind not in (Service.Kind.MAIN, Service.Kind.MAINTENANCE_PLAN) or not service.on_price_list:
        raise PricingError(f"{service} is not a service on the price list.")


def check_vehicle(vehicle_class, size_variant):
    if not vehicle_class.active:
        raise PricingError(f"{vehicle_class} is retired and cannot be priced.")
    if size_variant is not None:
        if size_variant.vehicle_class_id != vehicle_class.pk:
            raise PricingError(f"{size_variant} does not belong to {vehicle_class}.")
        if not size_variant.active:
            raise PricingError(f"{size_variant} is retired and cannot be priced.")


def check_add_on(add_on):
    if add_on.kind != Service.Kind.ADD_ON or not add_on.on_price_list:
        raise PricingError(f"{add_on} is not an add-on on the price list.")


def check_fit(version, service, add_ons):
    """Raise AddOnNotOffered for the add-ons that don't go with the service."""
    unfit = unfit_add_ons(version, service, add_ons)
    if unfit:
        raise AddOnNotOffered("; ".join(add_on_rule_text(add_on, service) for add_on in unfit) + ".", unfit)


def price_job(
    service,
    vehicle_class,
    size_variant=None,
    condition_level=None,
    add_ons=(),
    promotions=(),
    crew_size=None,
    version=None,
    on=None,
    check_promotion_dates=True,
    allow_any_add_on=False,
    customer_rules=(),
):
    """Price one job. version defaults to the published version in effect on
    the date `on` (today by default). Raises PricingError, NotPriced for a
    combination missing from the pricebook, or AddOnNotOffered for an add-on
    that doesn't go with the service, unless allow_any_add_on (a manager's
    override in the control app, decision 0106). customer_rules are the
    customer's pricing rules for the job's vehicle (pricebook.customer_pricing);
    those not in effect on `on` are left out. A promotion must be running
    today, the day the price is set, whatever `on` is (decision 0189), unless
    check_promotion_dates is off."""
    on = on or timezone.localdate()
    version = version or PricebookVersion.current(on)
    if version is None:
        raise PricingError("No published pricebook version is in effect.")
    add_ons, promotions = list(add_ons), list(promotions)

    check_bookable(service)
    check_vehicle(vehicle_class, size_variant)
    for add_on in add_ons:
        check_add_on(add_on)
    if len({add_on.pk for add_on in add_ons}) != len(add_ons):
        raise PricingError("An add-on is listed twice.")
    if len({promotion.pk for promotion in promotions}) != len(promotions):
        raise PricingError("A promotion is listed twice.")
    crew_size = crew_size or service.default_crew_size
    if crew_size not in (1, 2):
        raise PricingError("A crew is one or two people.")
    rules = PricingRules.objects.filter(version=version).first()
    if rules is None:
        raise PricingError(f"Pricebook version {version.number} has no pricing rules.")
    if not allow_any_add_on:
        check_fit(version, service, add_ons)

    job = PricedJob(
        version=version,
        service=service,
        vehicle_class=vehicle_class,
        size_variant=size_variant,
        condition_level=condition_level,
        add_ons=add_ons,
        promotions=promotions,
        crew_size=crew_size,
        customer_rules=[rule for rule in customer_rules if rule.in_effect_on(on)],
        full_day_time_on_site_hours=rules.full_day_time_on_site_hours,
    )

    # 1. Base price. Only a service that takes a condition level in this
    # version gets one (decision 0103); a level given for any other service
    # is dropped, so a booked job re-priced by a later version loses a level
    # its service no longer takes.
    level = None
    if version.takes_condition_level(service):
        level = level_of(version, service, condition_level)
    else:
        job.condition_level = None
    base = base_price(version, service, vehicle_class, size_variant)
    job.lines.append(
        service_line(version, service, vehicle_class, base, PricedLine.Kind.SERVICE, level and level.level)
    )

    # 2. Condition adjustment: the level's percentage of the main service's
    # base price, rounded to the whole dollar, and of its base service hours,
    # unrounded (decision 0065). Add-ons, maintenance plans, setup and
    # breakdown are never adjusted. A level that adds nothing has no line.
    if level is not None and level.adjustment_percent:
        job.lines.append(condition_line(job.lines[0], level))

    # 3. Add-ons, at their own price for the class and size variant.
    for add_on in add_ons:
        job.lines.append(
            service_line(
                version,
                add_on,
                vehicle_class,
                base_price(version, add_on, vehicle_class, size_variant),
                PricedLine.Kind.ADD_ON,
            )
        )

    # 4. Discounts: promotions and the customer's pricing rules, at most one
    # to each service with its condition line, for the lowest total.
    for promotion in promotions:
        if not promotion.active:
            raise PricingError(f"{promotion} is not active.")
        if check_promotion_dates and not promotion.runs_on(timezone.localdate()):
            raise PricingError(f"{promotion} is not running today.")
    units = job.units = priced_units(job.lines, level.adjustment_percent if level is not None else None)
    discounts = [Discount(promotion=promotion) for promotion in promotions] + [
        Discount(rule=rule) for rule in job.customer_rules
    ]
    for discount in discounts:
        if discount.promotion is not None and not any(discount.covers(unit) for unit in units):
            raise PricingError(f"{discount.promotion} does not apply to these services.")
    total = sum((line.amount for line in job.lines), ZERO)
    for discount, amount in best_discounts(units, discounts):
        job.lines.append(discount_line(discount, amount, version))
        total -= amount

    job.total_before_tax = total
    job.one_person_service_hours = sum(
        (line.one_person_service_hours for line in job.lines if line.one_person_service_hours is not None),
        Decimal("0"),
    )
    job.service_minutes = crew_service_minutes(job.one_person_service_hours, crew_size, rules)
    return job


@dataclass
class Unit:
    """A service on the job with what it is charged: a main service with
    its condition line, or one add-on. A discount covers whole units."""

    service: Service
    amount: Decimal
    # The service line's own amount, before its condition line.
    base: Decimal
    condition_percent: Decimal = None


def priced_units(lines, condition_percent=None):
    """The job's units, in line order; condition_percent is the condition
    level's, for the main service's set price."""
    units = {}
    for line in lines:
        if line.service is None or line.amount <= 0:
            continue
        unit = units.get(line.service.pk)
        if unit is None:
            unit = units[line.service.pk] = Unit(line.service, ZERO, ZERO)
        unit.amount += line.amount
        if line.kind == PricedLine.Kind.CONDITION:
            unit.condition_percent = condition_percent
        else:
            unit.base += line.amount
    return list(units.values())


@dataclass(eq=False)
class Discount:
    """A promotion, or a customer pricing rule, that could take money off."""

    promotion: object = None
    rule: object = None
    # The ids of the services it may come off, when not all it names.
    only: frozenset = None

    @property
    def name(self):
        return (self.promotion or self.rule).name

    def covers(self, unit):
        if self.only is not None:
            return unit.service.pk in self.only
        if self.promotion is not None:
            return self.promotion.covers([unit.service.pk])
        return any(service.pk == unit.service.pk for service in self.rule.services.all())

    def amount_on(self, units):
        """What it takes off these units together, or None when it can't
        apply to them: never more than they cost."""
        charged = sum((unit.amount for unit in units), ZERO)
        if self.promotion is not None:
            return to_cents(self.promotion.discount_on(charged))
        rule, value = self.rule, self.rule.value
        if rule.kind == rule.Kind.PERCENT_OFF:
            return to_cents(charged * value / 100)
        if rule.kind == rule.Kind.AMOUNT_OFF:
            return min(value, charged)
        # A set price is for one service: its price before the condition
        # level, with the level's percentage figured on it, to the dollar.
        if len(units) != 1:
            return None
        unit = units[0]
        priced = value
        if unit.condition_percent:
            priced += to_cents((value * unit.condition_percent / 100).quantize(DOLLAR, rounding=ROUND_HALF_UP))
        off = unit.amount - priced
        return off if off >= 0 else None


# Past this many combinations, each service takes its best single discount.
MOST_COMBINATIONS = 50_000


def best_discounts(units, discounts):
    """[(discount, amount)]: at most one discount for each unit, the
    combination with the lowest total. A tie keeps the fewest discounts,
    then the earliest in the list."""
    choices = [[None] + [discount for discount in discounts if discount.covers(unit)] for unit in units]
    count = 1
    for options in choices:
        count *= len(options)
    if count > MOST_COMBINATIONS:
        picks = [best_single(unit, options) for unit, options in zip(units, choices)]
        return applied(units, picks, discounts) or []
    best, best_key = [], (ZERO, 0)
    for picks in itertools.product(*choices):
        result = applied(units, picks, discounts)
        if result is None:
            continue
        key = (-sum((amount for _, amount in result), ZERO), len(result))
        if key < best_key:
            best, best_key = result, key
    return best


def promotion_row(units, customer_rules, promotions, sent="", sent_auto=""):
    """The promotion chips for a job not booked yet (promotions.offers): the
    ones the lowest total takes, and each other that would come off alone."""
    rules = [Discount(rule=rule) for rule in customer_rules]

    def taken(given):
        found = best_discounts(units, [Discount(promotion=promotion) for promotion in given] + rules)
        return [discount.promotion for discount, _ in found if discount.promotion is not None]

    return make_row(taken(promotions), [promotion for promotion in promotions if taken([promotion])], sent, sent_auto)


def best_single(unit, options):
    found, most = None, ZERO
    for discount in options[1:]:
        amount = discount.amount_on([unit])
        if amount is not None and amount > most:
            found, most = discount, amount
    return found


def applied(units, picks, discounts):
    """[(discount, amount)] for one choice per unit, in the discounts'
    order, or None when a discount can't apply to what it was given."""
    result = []
    for discount in discounts:
        mine = [unit for unit, pick in zip(units, picks) if pick is discount]
        if not mine:
            continue
        amount = discount.amount_on(mine)
        if amount is None:
            return None
        if amount > 0:
            result.append((discount, amount))
    return result


@transaction.atomic
def issue_quote(service, vehicle_class, address=None, tax_address=None, **inputs):
    """Price a job and store it as a quote, the price of record (decision 0059).
    Only a published version can be quoted. With a service address, the quote
    gets its tax line at that address's rate on the day of service (`on`,
    today by default); without one, its sales tax is zero until the address
    is known. tax_address is a verified address not saved to a customer yet,
    such as a place picked on the website: it sets the tax, and the quote
    keeps no link to it."""
    job = price_job(service, vehicle_class, **inputs)
    if not job.version.is_published:
        raise PricingError("Quotes are priced from a published pricebook version.")
    stay = job.time_on_site
    quote = store_quote(
        job, stay, address=address, tax_address=tax_address, on=inputs.get("on"), full_day=job.full_day,
    )
    return quote


def store_quote(job, stay, *, address=None, tax_address=None, on=None, full_day=False, priced_by_hand=False):
    """Store what a job was priced at as a quote, with its sales tax. job has
    a PricedJob's fields; stay is its time on site."""
    taxed = address or tax_address
    tax = tax_line(taxed, job.total_before_tax, on or timezone.localdate()) if taxed else None
    quote = Quote.objects.create(
        pricebook_version=job.version,
        service=job.service,
        vehicle_class=job.vehicle_class,
        size_variant=job.size_variant,
        condition_level=job.condition_level,
        crew_size=job.crew_size,
        total_before_tax=job.total_before_tax,
        service_address=address,
        tax_jurisdiction=tax.jurisdiction if tax else None,
        taxable_amount=tax.taxable_amount if tax else ZERO,
        state_rate=tax.state_rate if tax else Decimal("0"),
        local_rate=tax.local_rate if tax else Decimal("0"),
        state_tax=tax.state_tax if tax else ZERO,
        local_tax=tax.local_tax if tax else ZERO,
        tax_rate=tax.rate if tax else Decimal("0"),
        sales_tax=tax.sales_tax if tax else ZERO,
        tax_needs_check=tax.needs_check if tax else False,
        total=job.total_before_tax + (tax.sales_tax if tax else ZERO),
        one_person_service_hours=job.one_person_service_hours,
        service_minutes=stay.service_minutes,
        setup_minutes=stay.setup_minutes,
        breakdown_minutes=stay.breakdown_minutes,
        time_on_site_minutes=stay.total_minutes,
        full_day=full_day,
        priced_by_hand=priced_by_hand,
    )
    quote.add_ons.set(job.add_ons)
    # By id: one may be a copy as it once stood (promotions.offers.as_it_was).
    quote.promotions.set([promotion.pk for promotion in job.promotions])
    for position, line in enumerate(job.lines):
        QuoteLine.objects.create(quote=quote, position=position, **vars(line))
    return quote


def split_minutes(minutes, crew_size):
    """Setup, service time and breakdown for a time on site typed by hand:
    the setup and breakdown settings for the crew, the rest service time."""
    values = current_values()
    setup = round(values.setup_minutes_one_person / crew_size)
    breakdown = round(values.breakdown_minutes_one_person / crew_size)
    service = minutes - setup - breakdown
    if service < 15:
        raise PricingError(
            f"The time on site must be at least {setup + breakdown + 15} minutes: setup and breakdown take {setup + breakdown}."
        )
    return setup, service, breakdown


@transaction.atomic
def issue_hand_quote(service, vehicle_class, amount, minutes, *, description, crew_size=1, size_variant=None,
                     condition_level=None, add_ons=(), address=None, on=None, version=None):
    """Store a price before tax and a time on site the owner typed as a quote
    record, the price of record (decision 0059): one line for the whole job,
    add-ons included, with the sales tax at the address's rate on the day
    (`on`, today by default). Used for a quote request and for a job at a
    condition level booked by quote (decision 0103). The quote is marked
    priced by hand, so a pricebook change never re-prices it."""
    on = on or timezone.localdate()
    version = version or PricebookVersion.current(on) or PricebookVersion.current()
    if version is None or not version.is_published:
        raise PricingError("No pricebook version is published.")
    add_ons = list(add_ons)
    line, stay = hand_line(version, service, vehicle_class, amount, minutes, description=description, crew_size=crew_size,
                           size_variant=size_variant, condition_level=condition_level)
    job = PricedJob(version, service, vehicle_class, size_variant, condition_level, add_ons, [], crew_size, lines=[line],
                    total_before_tax=amount, one_person_service_hours=line.one_person_service_hours)
    return store_quote(job, stay, address=address, on=on, full_day=hand_full_day(version, stay, crew_size), priced_by_hand=True)


def hand_line(version, service, vehicle_class, amount, minutes, *, description, crew_size, size_variant=None, condition_level=None):
    """(line, time on site) of a price and a time typed by hand: one line for
    everything the price covers."""
    if amount is None or amount <= 0:
        raise PricingError("Enter the price before tax.")
    if minutes is None or minutes % 15:
        raise PricingError("Enter the time on site in steps of 15 minutes.")
    if crew_size not in (1, 2):
        raise PricingError("A crew is one or two people.")
    setup, service_minutes, breakdown = split_minutes(minutes, crew_size)
    line = LineDraft(
        kind=PricedLine.Kind.SERVICE,
        description=description,
        amount=amount,
        one_person_service_hours=Decimal(service_minutes * crew_size) / 60,
        vehicle_class_name=vehicle_class.name,
        size_variant_value=size_variant.value if size_variant else None,
        size_variant_label=size_variant.label if size_variant else "",
        condition_level=condition_level,
        service=service,
        pricebook_version=version,
        vehicle_class=vehicle_class,
        size_variant=size_variant,
    )
    return line, TimeOnSite(setup, service_minutes, breakdown, minutes)


def hand_full_day(version, stay, crew_size):
    rules = PricingRules.objects.filter(version=version).first()
    return bool(rules and stay.total_minutes * crew_size >= rules.full_day_time_on_site_hours * 60)


def hand_description(service, condition_level=None, add_ons=(), reference=""):
    """The one line of a hand-priced quote: "Full Detail, condition level 3,
    with Seat Extraction, priced by hand"."""
    parts = [service.name]
    if condition_level is not None:
        parts.append(f"condition level {condition_level}")
    if add_ons:
        parts.append("with " + " and ".join(add_on.name for add_on in add_ons))
    text = ", ".join(parts) + ", priced by hand"
    return f"{text} (quote request {reference})" if reference else text


def reference_prices(service, vehicle_class, size_variant=None, add_ons=(), crew_size=None, on=None):
    """[JobPrice] at each condition level that has a price, lowest first, for
    reference beside a hand price; none when the job can't be priced, such
    as a class booked by quote or a size not known yet."""
    on = on or timezone.localdate()
    version = PricebookVersion.current(on) or PricebookVersion.current()
    if version is None or not version.takes_condition_level(service):
        return []
    levels = ConditionLevel.objects.filter(version=version, booked_by_quote=False).order_by("level")
    try:
        return [price_job(service, vehicle_class, size_variant=size_variant, condition_level=level.level,
                          add_ons=add_ons, crew_size=crew_size, version=version, on=on, check_promotion_dates=False,
                          allow_any_add_on=True) for level in levels]
    except PricingError:
        return []


def reference_price(*args, **kwargs):
    """The job at the highest condition level that has a price (Level 2 at
    launch), or None: reference_prices' last."""
    prices = reference_prices(*args, **kwargs)
    return prices[-1] if prices else None
