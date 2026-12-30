"""What a booked job comes to when it is changed (decision 0188).

What is on the job keeps its price; what is added gets the current one.
work_out() goes line by line, and Reprice, Edit, the rules check and the
save all use it, so the price shown is the price saved:

- A service or add-on already on the job keeps its amount, hours and
  discount, whatever has changed since in the pricebook or in the customer's
  pricing rules. Lines that never came from a quote, such as an on-site
  adjustment, always stay.
- A main service or add-on picked now gets the standard price a new booking
  for the job's day would get, less a customer pricing rule that names it or a
  promotion running today that covers it. An add-on's typed price is its price
  before tax, with nothing taken off.
- A promotion on the job stays as it was given, whatever has been edited or
  ended since (decision 0189). Only one picked by hand on Reprice changes it.
- A new condition level works out the condition line again, and a discount
  figured on it, from the pricebook version on the service's own line.
- A new vehicle class or size prices each line from its own version.
- The time on site moves only by the hours of the lines that changed.
- A price typed for the whole job (condition 3, or a quote request) stays as
  agreed, and an add-on added later goes on top as its own line.

A customer pricing rule updated on booked jobs works out only the discounts
(rediscount). Only "New" in a pricebook's booked-jobs review prices a whole
job again (booking.reprice with a version). Nothing here saves anything.
"""

import dataclasses
import itertools
import re
from collections import namedtuple
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

from core.scheduling import TimeOnSite, format_minutes, round_to_nearest, time_on_site
from pricebook import pricing
from pricebook.models import CustomerPriceRule, PricedLine, PricingRules
from pricebook.pricing import Discount, LineDraft, NotPriced, PricingError
from promotions import offers
from promotions.models import Promotion

Kind = PricedLine.Kind
# The lines a quote gives a job. Custom, on-site adjustment and no-charge
# lines are the owner's own and are kept when a job is re-priced.
QUOTED_KINDS = [Kind.SERVICE, Kind.ADD_ON, Kind.CONDITION, Kind.PROMOTION, Kind.CUSTOMER_PRICE]
DISCOUNTS = (Kind.PROMOTION, Kind.CUSTOMER_PRICE)
ZERO = Decimal("0.00")
HOURS_STEP = Decimal("0.0000001")


@dataclass
class Repriced:
    """A changed job as it would be saved: a PricedJob's fields, with the
    lines a quote gives it apart from the ones that stay (kept)."""

    version: object
    service: object
    vehicle_class: object
    size_variant: object
    condition_level: int
    add_ons: list
    promotions: list
    crew_size: int
    lines: list
    kept: list
    time_on_site: TimeOnSite
    full_day: bool = False
    priced_by_hand: bool = False
    # Whether the change needs a reason: anything but an add-on added or
    # taken off at its standard price.
    needs_reason: bool = False
    # What changed, in the log's words, without the price and time.
    words: list = field(default_factory=list)
    # The job, when a Full service gift card covers some of it.
    covered_job: object = None

    @property
    def total_before_tax(self):
        """The quoted lines alone, as a quote's total is."""
        return sum((line.amount for line in self.lines), ZERO)

    @property
    def job_total(self):
        """The whole job before tax, with the lines that stay, and any a gift
        card covers at the card's price."""
        from billing import covers

        quoted = self.total_before_tax
        cover = covers.active_cover(self.covered_job) if self.covered_job is not None else None
        if cover is not None:
            lines = [covers.as_line(line) for line in self.lines]
            quoted = sum((fields["amount"] for fields, _ in covers.laid(self.covered_job, lines, cover.gift_card, cover.before_tax)), ZERO)
        return quoted + sum((line.amount for line in self.kept), ZERO)

    @property
    def one_person_service_hours(self):
        return hours_of(self.lines)

    @property
    def service_minutes(self):
        return self.time_on_site.service_minutes

    @property
    def minutes(self):
        return self.time_on_site.total_minutes

    @property
    def versions(self):
        """The numbers of the pricebook versions its lines come from."""
        return sorted({line.pricebook_version.number for line in self.lines if line.pricebook_version is not None})


def same_inputs(old, new):
    """Whether two JobInputs price the same job."""
    return old is not None and (
        old.service.pk, old.vehicle_class.pk, getattr(old.size_variant, "pk", None), old.condition_level,
        sorted(a.pk for a in old.add_ons), old.crew_size, old.hand_amount, old.hand_minutes, old.customer_pricing, picked_ids(old),
    ) == (
        new.service.pk, new.vehicle_class.pk, getattr(new.size_variant, "pk", None), new.condition_level,
        sorted(a.pk for a in new.add_ons), new.crew_size, new.hand_amount, new.hand_minutes, new.customer_pricing, picked_ids(new),
    )


def picked_ids(inputs):
    """The promotions picked by hand, or None when nobody picked."""
    return None if inputs.picked_promotions is None else sorted({promotion.pk for promotion in inputs.picked_promotions})


def rule_ids(inputs, day):
    """The customer pricing rules a job would get on the day (decision 0171)."""
    if inputs is None or inputs.priced_by_hand:
        return []
    return sorted(rule.pk for rule in inputs.customer_rules(day))


def booked_lines(appointment):
    """The job's lines. The ones a Full service gift card covers are as they
    are without the card: a change is worked out on those, and the job is
    covered again after (billing.covers, decision 0199)."""
    from billing import covers

    lines = list(appointment.lines.select_related(
        "service", "promotion", "customer_price_rule", "pricebook_version", "vehicle_class", "size_variant"))
    cover = covers.active_cover(appointment)
    if cover is None:
        return lines
    return covers.lines_without(cover) + [line for line in lines if line.kind not in QUOTED_KINDS]


def main_line(lines):
    """The line of a job's main service, or None."""
    return next((line for line in lines if line.kind == Kind.SERVICE and line.service is not None), None)


def hours_of(lines):
    return sum((line.one_person_service_hours for line in lines if line.one_person_service_hours is not None), Decimal("0"))


def rules_of(version):
    rules = PricingRules.objects.filter(version=version).first() if version is not None else None
    if rules is None:
        raise PricingError("No published pricebook version is in effect.")
    return rules


def own_minutes(line, crew_size, current):
    """What an add-on beside a custom price adds to the time on site, by the
    crew rules of its own version."""
    return pricing.crew_service_minutes(line.one_person_service_hours or 0, crew_size, rules_of(line.pricebook_version or current))


def typed_hours(minutes, crew_size, rules):
    """One-person hours that come to these minutes for the crew."""
    factor = rules.two_person_time_factor if crew_size == 2 else Decimal("1")
    return (Decimal(minutes) / 60 / factor).quantize(HOURS_STEP, rounding=ROUND_HALF_UP)


def standard_price(version, add_on, vehicle_class, size_variant):
    """An add-on's price and hours in the version, or None without one."""
    try:
        return pricing.base_price(version, add_on, vehicle_class, size_variant)
    except NotPriced:
        return None


def is_typed(line):
    """Whether an add-on's price was typed: it isn't its version's own."""
    if line.kind != Kind.ADD_ON or line.pricebook_version is None or line.vehicle_class is None:
        return False
    found = standard_price(line.pricebook_version, line.service, line.vehicle_class, line.size_variant)
    return found is None or found.price != line.amount


def service_version(appointment, day_version):
    """The version a job's main service was priced from, or the day's for a
    job imported without one."""
    line = main_line(booked_lines(appointment))
    return (line.pricebook_version if line else None) or day_version


def unfit_on_change(old, version, day_version, service, add_ons):
    """The add-ons that don't go with the service once a job is changed: one
    on the job by its own version's rules, one picked now by the day's, and
    all of them by the day's with a new service."""
    had = {add_on.pk for add_on in old.add_ons} if old is not None and old.service == service else set()
    kept = [add_on for add_on in add_ons if add_on.pk in had]
    new = [add_on for add_on in add_ons if add_on.pk not in had]
    return pricing.unfit_add_ons(version, service, kept) + pricing.unfit_add_ons(day_version, service, new)


def level_prices(appointment, inputs, version, on=None):
    """[(level, Repriced)]: the changed job at each condition level the
    version has a price for, lowest first, beside a price typed by hand; none
    when it can't be priced, such as a Full-size Van."""
    if not version.takes_condition_level(inputs.service):
        return []
    try:
        return [(level.level, work_out(appointment, dataclasses.replace(inputs, condition_level=level.level, hand_amount=None, hand_minutes=None), on))
                for level in version.condition_levels.filter(booked_by_quote=False).order_by("level")]
    except PricingError:
        return []


def draft(line, **changes):
    """A booked line as a line of the next quote."""
    copied = {name: getattr(line, name) for name in PricedLine.COPIED_FIELDS if name != "position"}
    return LineDraft(**{**copied, **changes})


# Discounts already on the job --------------------------------------------------

# A discount as it was given: its kind and value then, and the services on the
# job it was taken from. discount is None when nothing on record explains it.
Given = namedtuple("Given", "line discount services")


def past_terms(record, when):
    """[(kind, value, service ids)] of a rule or promotion, as it was when the
    job was priced first, then every other version of it, latest first."""
    def services(row, own):
        return {found.pk if own else found.service_id for found in row.services.all()}

    versions = list(record.history.order_by("-history_date", "-history_id"))
    versions = [row for row in versions if row.history_date <= when] + [row for row in versions if row.history_date > when]
    return [(row.kind, row.value, services(row, False)) for row in versions] + [(record.kind, record.value, services(record, True))]


def terms(line, kind, value):
    """The discount of a line with the kind and value it had, for the engine
    to figure: the record itself may say something else by now."""
    if line.kind == Kind.PROMOTION:
        return Discount(promotion=Promotion(pk=line.promotion_id, name=line.description, kind=kind, value=value))
    return Discount(rule=CustomerPriceRule(pk=line.customer_price_rule_id, name=line.description, kind=kind, value=value))


def discounts_given(lines, units, when):
    """[Given] for each discount line: the terms whose arithmetic gives
    exactly its amount on services of the job that no other discount took."""
    found, taken = [], set()
    for line in lines:
        record = line.promotion if line.kind == Kind.PROMOTION else line.customer_price_rule
        given = Given(line, None, {unit.service.pk for unit in units} - taken)
        for kind, value, services in past_terms(record, when) if record is not None else []:
            covered = [unit for unit in units if unit.service.pk not in taken
                       and (unit.service.pk in services or (line.kind == Kind.PROMOTION and not services))]
            discount = terms(line, kind, value)
            match = next((chosen for size in range(len(covered), 0, -1) for chosen in itertools.combinations(covered, size)
                          if discount.amount_on(list(chosen)) == -line.amount), None)
            if match is not None:
                given = Given(line, discount, {unit.service.pk for unit in match})
                break
        taken |= given.services if given.discount is not None else set()
        found.append(given)
    return found


def discount_now(given, before, after):
    """A discount's amount on what it was taken from, as those services are
    now: the same until one of them changes or goes."""
    was = {unit.service.pk: unit for unit in before if unit.service.pk in given.services}
    now = [unit for unit in after if unit.service.pk in given.services]
    if not now:
        return ZERO
    if {unit.service.pk: (unit.amount, unit.base) for unit in now} == {pk: (unit.amount, unit.base) for pk, unit in was.items()}:
        return -given.line.amount
    if given.discount is not None:
        return given.discount.amount_on(now) or ZERO
    # Nothing on record gives its amount, such as an imported promotion: the
    # same share of what it was taken from.
    charged, paid = sum(unit.amount for unit in was.values()), sum(unit.amount for unit in now)
    return min(pricing.to_cents(-given.line.amount * paid / charged), paid) if charged else ZERO


def priced_when(appointment):
    return appointment.quote.created_at if appointment.quote else appointment.created_at


def beaten_promotions(appointment, lines):
    """The promotions the job was offered that a customer pricing rule beat,
    so they have no line, as they stood when it was priced."""
    if appointment.quote is None:
        return []
    used = {line.promotion_id for line in lines}
    found = [offers.as_it_was(promotion, appointment.quote.created_at) for promotion in appointment.quote.promotions.all() if promotion.pk not in used]
    return [promotion for promotion in found if promotion is not None]


def booked_percent(appointment, main):
    """The percentage of the condition level the job has now."""
    from .booking import version_for

    version = main.pricebook_version or version_for(timezone.localdate(appointment.scheduled_start))
    level = version.condition_levels.filter(level=main.condition_level).first()
    return level.adjustment_percent if level else None


def promotions_given(appointment):
    """The job's promotions with the terms they were given on, each for the
    services it came off, to price the whole job again from another version.
    One nothing on record explains, such as an imported one, is its record."""
    lines = booked_lines(appointment)
    main, discounts = main_line(lines), [line for line in lines if line.kind in DISCOUNTS]
    if main is None:
        return [line.promotion for line in discounts if line.promotion is not None]
    found = {}
    units = pricing.priced_units([line for line in lines if line.kind in QUOTED_KINDS], booked_percent(appointment, main)) if discounts else []
    for given in discounts_given(discounts, units, priced_when(appointment)):
        promotion = given.line.promotion
        if promotion is None:
            continue
        if given.discount is not None:
            promotion = given.discount.promotion
            already = found.get(promotion.pk)
            promotion.services_then = frozenset(given.services | (already.service_ids if already is not None else set()))
        found[promotion.pk] = promotion
    return [*found.values(), *beaten_promotions(appointment, discounts)]


# The whole job ---------------------------------------------------------------


def work_out(appointment, inputs, on=None, rediscount=False):
    """The booked job as inputs (booking.JobInputs) would make it, on its day
    or the day it moves to. rediscount gives it the discounts a new booking
    would get now; a change of day, vehicle or "Skip customer pricing" that
    brings a customer pricing rule in or out does too. Raises PricingError."""
    return _Work(appointment, inputs, on, rediscount).job()


class _Work:
    def __init__(self, appointment, inputs, on, rediscount):
        from billing import covers

        from . import booking

        self.appointment, self.inputs = appointment, inputs
        self.old = old = booking.inputs_from_appointment(appointment)
        day = booking.local_date(appointment.scheduled_start)
        self.on = on or day
        self.current = booking.version_for(self.on)
        if self.current is None:
            raise PricingError("No published pricebook version is in effect.")
        lines = booked_lines(appointment)
        self.kept = [line for line in lines if line.kind not in QUOTED_KINDS]
        self.booked = [line for line in lines if line.kind in QUOTED_KINDS]
        self.main = main_line(self.booked) if old is not None else None
        self.conditions = [line for line in self.booked if line.kind == Kind.CONDITION]
        self.own = {line.service_id: line for line in self.booked if line.kind == Kind.ADD_ON and line.service_id}
        self.discounts = [line for line in self.booked if line.kind in DISCOUNTS]
        known = {id(line) for line in [self.main, *self.conditions, *self.own.values(), *self.discounts]}
        # A second service on an imported job, or one with no service on record.
        self.loose = [line for line in self.booked if id(line) not in known]
        self.crew = inputs.crew_size or inputs.service.default_crew_size
        if self.crew not in (1, 2):
            raise PricingError("A crew is one or two people.")
        self.same_main = self.main is not None and self.main.service_id == inputs.service.pk
        self.same_vehicle = old is not None and (
            old.vehicle_class.pk, getattr(old.size_variant, "pk", None)) == (inputs.vehicle_class.pk, getattr(inputs.size_variant, "pk", None))
        self.was_by_hand = old is not None and old.priced_by_hand
        # The version the main service was priced from, or the day's for one
        # picked now or imported without one.
        self.version = (self.main.pricebook_version if self.same_main else None) or self.current
        self.rediscount = rediscount or rule_ids(old, day) != rule_ids(inputs, self.on)
        # The services whose price is worked out now, not kept.
        self.fresh = set()
        had = {add_on.pk for add_on in old.add_ons} if old is not None else set()
        self.added = [add_on for add_on in inputs.add_ons if add_on.pk not in had]
        self.typed = {add_on.pk for add_on in self.added if add_on.pk in inputs.add_on_prices}
        self.cover = covers.active_cover(appointment)

    def check_covered(self, whole):
        """What a gift card covers stays as it is until its payment is taken off."""
        if self.cover is None:
            return
        on_job = {add_on.pk for add_on in self.old.add_ons} if self.old is not None else set()
        card = {add_on.pk for add_on in self.cover.gift_card.add_ons.all()}
        taken_off = (card & on_job) - {add_on.pk for add_on in self.inputs.add_ons}
        if whole or taken_off or not (self.same_main and self.same_vehicle):
            raise PricingError("A gift card covers this work. Take its payment off first.")

    def job(self):
        inputs = self.inputs
        if len({add_on.pk for add_on in inputs.add_ons}) != len(inputs.add_ons):
            raise PricingError("An add-on is listed twice.")
        if not self.same_vehicle:
            pricing.check_vehicle(inputs.vehicle_class, inputs.size_variant)
        if not self.same_main:
            pricing.check_bookable(inputs.service)
        whole = inputs.priced_by_hand and not (self.was_by_hand and self.same_main)
        self.check_covered(whole)
        if not whole and not inputs.add_on_override:
            pricing.check_fit(self.current, inputs.service, self.added if self.same_main else inputs.add_ons)
        if whole:
            lines, stay = self.whole_by_hand()
        elif inputs.priced_by_hand:
            lines, stay = self.by_hand_with_add_ons()
        else:
            lines, stay = self.from_the_pricebook()
        by_hand = inputs.priced_by_hand
        same_but_add_ons = self.old is not None and same_inputs(self.old, dataclasses.replace(inputs, add_ons=self.old.add_ons, crew_size=self.crew))
        return Repriced(
            self.version, inputs.service, inputs.vehicle_class, inputs.size_variant, main_line(lines).condition_level,
            list(inputs.add_ons), [] if whole else self.promotions_of(lines), self.crew, lines, self.kept, stay,
            full_day=self.is_full_day(lines, stay), priced_by_hand=by_hand,
            needs_reason=not same_but_add_ons or bool(self.typed and not whole), words=self.words(whole),
            covered_job=self.appointment if self.cover is not None else None,
        )

    # A price typed for the whole job ------------------------------------------

    def whole_by_hand(self):
        """Condition 3 picked now: one line for the whole job, add-ons included."""
        inputs = self.inputs
        line, stay = pricing.hand_line(
            self.version, inputs.service, inputs.vehicle_class, inputs.hand_amount, inputs.hand_minutes,
            description=pricing.hand_description(inputs.service, inputs.condition_level, inputs.add_ons), crew_size=self.crew,
            size_variant=inputs.size_variant, condition_level=inputs.condition_level)
        return [line], stay

    def by_hand_with_add_ons(self):
        """A custom-priced job: its agreed price and time, or the ones typed
        over them, then each add-on that has a line of its own."""
        inputs, old = self.inputs, self.old
        if inputs.hand_amount is None or inputs.hand_amount <= 0:
            raise PricingError("Enter the price before tax.")
        included = [add_on for add_on in old.add_ons if add_on.pk not in self.own]
        still = [add_on for add_on in included if add_on in inputs.add_ons]
        changes = {"amount": inputs.hand_amount, "condition_level": inputs.condition_level}
        if not self.same_vehicle:
            changes.update(vehicle_class=inputs.vehicle_class, vehicle_class_name=inputs.vehicle_class.name, size_variant=inputs.size_variant,
                           size_variant_value=getattr(inputs.size_variant, "value", None), size_variant_label=getattr(inputs.size_variant, "label", ""))
        if still != included or inputs.condition_level != old.condition_level:
            reference = re.search(r"\(quote request (.+)\)$", self.main.description)
            changes["description"] = pricing.hand_description(inputs.service, inputs.condition_level, still, reference[1] if reference else "")
        stay = self.booked_stay()
        if (inputs.hand_minutes, self.crew) != (old.hand_minutes, self.appointment.crew_size) or stay is None:
            hand, stay = pricing.hand_line(self.version, inputs.service, inputs.vehicle_class, inputs.hand_amount, inputs.hand_minutes,
                                           description="", crew_size=self.crew)
            changes["one_person_service_hours"] = hand.one_person_service_hours
            service = stay.service_minutes
        else:
            service = inputs.hand_minutes - stay.setup_minutes - stay.breakdown_minutes
        add_ons = self.add_on_lines(included)
        service += sum(own_minutes(line, self.crew, self.current) for line in add_ons)
        lines = [draft(self.main, **changes), *map(draft, self.loose), *add_ons]
        return lines + self.discount_lines(lines, None), self.stay(stay.setup_minutes, service, stay.breakdown_minutes)

    # Line by line -----------------------------------------------------------------

    def standard(self, version, service, kind, level=None):
        """A service's line at its standard price for the job's vehicle: from
        its own version, or the day's when that one doesn't price the class,
        such as a class added since."""
        inputs = self.inputs
        try:
            base = pricing.base_price(version, service, inputs.vehicle_class, inputs.size_variant)
        except NotPriced:
            if version == self.current:
                raise
            version = self.current
            base = pricing.base_price(version, service, inputs.vehicle_class, inputs.size_variant)
        return pricing.service_line(version, service, inputs.vehicle_class, base, kind, level)

    def from_the_pricebook(self):
        inputs = self.inputs
        keeps = self.same_main and not self.was_by_hand
        had_level = self.main.condition_level if keeps else None
        level = None
        # An imported job with no level on record keeps none.
        if self.version.takes_condition_level(inputs.service) and not (keeps and had_level is None and inputs.condition_level is None):
            level = pricing.level_of(self.version, inputs.service, inputs.condition_level)
        number = level.level if level else None
        if keeps and self.same_vehicle:
            main = draft(self.main, condition_level=number)
        else:
            main = self.standard(self.version, inputs.service, Kind.SERVICE, number)
        if not keeps:
            self.fresh.add(inputs.service.pk)
        lines = [main]
        if keeps and self.same_vehicle and number == had_level:
            lines += map(draft, self.conditions)
        elif level is not None and level.adjustment_percent:
            basis = main
            if main.one_person_service_hours is None:
                basis = dataclasses.replace(main, one_person_service_hours=self.hours_of_main())
            lines.append(pricing.condition_line(basis, level))
        lines += map(draft, self.loose)
        included = [add_on for add_on in self.old.add_ons if add_on.pk not in self.own] if self.was_by_hand else []
        lines += self.add_on_lines(included)
        lines += self.discount_lines(lines, level)
        return lines, self.time(lines)

    def hours_of_main(self):
        found = standard_price(self.version, self.inputs.service, self.inputs.vehicle_class, self.inputs.size_variant)
        return found.one_person_service_hours if found else None

    def add_on_lines(self, included=()):
        """The add-ons: those on the job in their order, then the new ones.
        included are add-ons a custom price covered, which have no line: one
        kept on a job priced by hand still has none."""
        inputs = self.inputs
        wanted = {add_on.pk for add_on in inputs.add_ons}
        lines = [draft(line) if self.same_vehicle else self.for_new_vehicle(line) for pk, line in self.own.items() if pk in wanted]
        if not inputs.priced_by_hand:
            for add_on in included:
                if add_on.pk in wanted:
                    self.fresh.add(add_on.pk)
                    lines.append(self.standard(self.main.pricebook_version or self.current, add_on, Kind.ADD_ON))
        return lines + [self.new_add_on(add_on) for add_on in self.added]

    def for_new_vehicle(self, line):
        """An add-on on the job, for another vehicle class or size: a typed
        price stays, with the class's hours where it has any."""
        try:
            now = self.standard(line.pricebook_version or self.current, line.service, Kind.ADD_ON)
        except NotPriced:
            if not is_typed(line):
                raise
            inputs = self.inputs
            return draft(line, vehicle_class=inputs.vehicle_class, vehicle_class_name=inputs.vehicle_class.name, size_variant=None,
                         size_variant_value=None, size_variant_label="")
        return dataclasses.replace(now, amount=line.amount) if is_typed(line) else now

    def new_add_on(self, add_on):
        inputs = self.inputs
        pricing.check_add_on(add_on)
        self.fresh.add(add_on.pk)
        price = inputs.add_on_prices.get(add_on.pk)
        if price is not None and price < 0:
            raise PricingError(f"The price of {add_on} can't be below zero.")
        try:
            line = self.standard(self.current, add_on, Kind.ADD_ON)
        except NotPriced:
            minutes = inputs.add_on_minutes.get(add_on.pk)
            if price is None or minutes is None:
                raise
            if minutes <= 0 or minutes % 15:
                raise PricingError(f"Enter the time for {add_on} in steps of 15 minutes.")
            base = pricing.BasePrice(price, typed_hours(minutes, self.crew, rules_of(self.current)), None)
            return pricing.service_line(self.current, add_on, inputs.vehicle_class, base, Kind.ADD_ON)
        return line if price is None else dataclasses.replace(line, amount=pricing.to_cents(price))

    # Discounts ------------------------------------------------------------------------

    def discount_lines(self, lines, level):
        """The discounts on the job as they were given, then those of the
        services picked now: the customer's rules that name them and the
        promotions running today that cover them."""
        by_hand = self.inputs.priced_by_hand
        # A typed price is the price: nothing comes off it, now or later. A
        # custom price is typed too; only an add-on beside it gets a promotion.
        typed = self.typed | {pk for pk, line in self.own.items() if is_typed(line)}
        units = [unit for unit in pricing.priced_units(lines, level.adjustment_percent if level else None)
                 if unit.service.pk not in typed and not (by_hand and unit.service == self.inputs.service)]
        before = [unit for unit in pricing.priced_units(self.booked, booked_percent(self.appointment, self.main))
                  if unit.service.pk not in typed and not (self.was_by_hand and unit.service == self.main.service)] if self.discounts else []
        given = discounts_given(self.discounts, before, priced_when(self.appointment))
        stay = [unit for unit in units if unit.service.pk not in self.fresh]
        new = frozenset(unit.service.pk for unit in units) & self.fresh
        rules = [] if by_hand else self.inputs.customer_rules(self.on)
        if self.inputs.picked_promotions is not None:
            return self.picked_lines(given, before, units, stay, new, rules)
        if self.rediscount and not by_hand:
            # One nothing on record explains, such as an imported one, stays.
            held = [one for one in given if one.line.kind == Kind.PROMOTION and one.discount is None]
            kept = frozenset(unit.service.pk for unit in stay)
            again = [dataclasses.replace(one.discount, only=frozenset(one.services)) for one in given
                     if one.line.kind == Kind.PROMOTION and one.discount is not None]
            again += [Discount(promotion=promotion, only=frozenset(promotion.service_ids) & kept)
                      for promotion in beaten_promotions(self.appointment, self.discounts)]
            taken = set().union(*(one.services for one in held))
            free = [unit for unit in units if unit.service.pk not in taken]
            choices, version = again + [Discount(rule=rule) for rule in rules], self.version
        else:
            held, again, version = given, [], self.current
            free = [unit for unit in units if unit.service.pk in self.fresh]
            choices = [Discount(rule=rule) for rule in rules]
        found = [draft(one.line, amount=-amount) for one in held if (amount := discount_now(one, before, stay))]
        # Dollars off come off once a job, not again for each service added.
        used = {dollars_key(line) for line in found} | {("promotion", one.promotion.pk) for one in again if is_dollars(one.promotion)}
        if not self.rediscount:
            choices = [one for one in choices if ("rule", one.rule.pk) not in used]
        if new:
            choices += [Discount(promotion=promotion, only=self.covered(promotion, new)) for promotion in offers.active_at()
                        if ("promotion", promotion.pk) not in used and promotion.covers(new)]
        return found + [pricing.discount_line(discount, amount, version) for discount, amount in pricing.best_discounts(free, choices)]

    @staticmethod
    def covered(promotion, services):
        """Which of the services the promotion comes off."""
        return frozenset(pk for pk in services if promotion.covers([pk]))

    def picked_lines(self, given, before, units, stay, new, rules):
        """The discounts with the promotions picked by hand in place of the
        job's own. A customer pricing rule on the job stays, unless a picked
        promotion takes more off its service; a service left without its
        promotion gets the customer's rules, as an added one does."""
        mine = [one for one in given if one.line.kind == Kind.CUSTOMER_PRICE]
        held = [one for one in mine if one.discount is None]
        taken = set().union(*(one.services for one in held))
        found = [draft(one.line, amount=-amount) for one in held if (amount := discount_now(one, before, stay))]
        ruled = set().union(*(one.services for one in mine))
        open_to_rules = frozenset(unit.service.pk for unit in units if unit.service.pk not in ruled)
        choices = [dataclasses.replace(one.discount, only=frozenset(one.services)) for one in mine if one.discount is not None]
        choices += [Discount(rule=rule, only=frozenset(service.pk for service in rule.services.all()) & open_to_rules) for rule in rules]
        choices += [Discount(promotion=promotion) for promotion in self.inputs.picked_promotions]
        free = [unit for unit in units if unit.service.pk not in taken]
        as_given = {(one.line.customer_price_rule_id, -one.line.amount): one.line for one in mine}
        for discount, amount in pricing.best_discounts(free, choices):
            same = as_given.get((discount.rule.pk, amount)) if discount.rule is not None else None
            found.append(draft(same) if same is not None else pricing.discount_line(discount, amount, self.current))
        return found

    def promotions_of(self, lines):
        """The promotions the changed job is offered: those on its lines, and
        any a customer pricing rule beats there."""
        if self.inputs.picked_promotions is not None:
            offered = list(self.inputs.picked_promotions)
        else:
            kept = {line.service.pk for line in lines if line.service is not None and line.service.pk not in self.fresh}
            offered = [line.promotion for line in lines if line.promotion is not None]
            offered += [promotion for promotion in beaten_promotions(self.appointment, self.discounts) if promotion.covers(kept)]
        return list({promotion.pk: promotion for promotion in offered}.values())

    # Time -----------------------------------------------------------------------------

    def booked_stay(self):
        job = self.appointment
        if job.time_on_site_minutes is None:
            return None
        return TimeOnSite(job.setup_minutes, job.service_minutes, job.breakdown_minutes, job.time_on_site_minutes)

    def stay(self, setup, service, breakdown):
        return TimeOnSite(setup, service, breakdown, setup + service + breakdown)

    def time(self, lines):
        """The time on site: as booked, moved by the hours of the lines that
        changed at the crew factor of the job's day (decision 0161). A job
        with a new main service, or none booked, is timed from its hours."""
        from .booking import crew_hours

        rules = rules_of(self.current)
        booked, now, had = self.booked_stay(), hours_of(lines), hours_of(self.booked)
        # An imported line without hours that gets its class's is timed anew.
        gained = self.same_main and self.main.one_person_service_hours is None and main_line(lines).one_person_service_hours is not None
        if self.was_by_hand or not self.same_main or booked is None or gained:
            if main_line(lines).one_person_service_hours is None:
                now += self.hours_of_main() or 0
            service = pricing.crew_service_minutes(now, self.crew, rules)
        elif self.crew != self.appointment.crew_size:
            service = pricing.crew_service_minutes((crew_hours(self.appointment, rules) or 0) + now - had, self.crew, rules)
        else:
            change = pricing.crew_service_minutes(now, self.crew, rules) - pricing.crew_service_minutes(had, self.crew, rules)
            return self.stay(booked.setup_minutes, max(booked.service_minutes + change, 0), booked.breakdown_minutes)
        if booked is not None and self.crew == self.appointment.crew_size and not self.was_by_hand:
            return self.stay(booked.setup_minutes, service, booked.breakdown_minutes)
        return time_on_site(service, self.crew)

    def is_full_day(self, lines, stay):
        if self.inputs.priced_by_hand:
            return pricing.hand_full_day(self.version, stay, self.crew)
        alone = time_on_site(round_to_nearest(hours_of(lines) * 60, 1), 1)
        return alone.total_minutes >= rules_of(self.version).full_day_time_on_site_hours * 60

    # The log ---------------------------------------------------------------------------

    def words(self, whole):
        """What changed, a few words for each: "Condition 1 to 2", "Seats
        added at $50.00, standard $75.00"."""
        from control.service_names import short_name

        old, new, said = self.old, self.inputs, []
        if old is None:
            return [f"{short_name(new.service)} picked"]
        if old.service != new.service:
            said.append(f"{short_name(old.service)} to {short_name(new.service)}")
        if not self.same_vehicle:
            named = [", ".join(str(part) for part in (inputs.vehicle_class, getattr(inputs.size_variant, "label", "")) if part) for inputs in (old, new)]
            said.append(" to ".join(named))
        levels = [inputs.condition_level or ("custom" if inputs.priced_by_hand else 1) for inputs in (old, new)]
        if self.same_main and levels[0] != levels[1]:
            said.append(f"Condition {levels[0]} to {levels[1]}")
        for add_on in self.added:
            said.append(f"{short_name(add_on)} added" + ("" if whole else self.price_words(add_on)))
        wanted = {add_on.pk for add_on in new.add_ons}
        said += [f"{short_name(add_on)} taken off" for add_on in old.add_ons if add_on.pk not in wanted]
        if self.crew != self.appointment.crew_size:
            said.append(f"Crew {self.appointment.crew_size} to {self.crew}")
        if new.picked_promotions is not None:
            said.append(" and ".join(promotion.name for promotion in new.picked_promotions) or "No promotion")
        if self.rediscount and not (old.priced_by_hand or new.priced_by_hand):
            said.append("Customer pricing")
        return said

    def price_words(self, add_on):
        price = self.inputs.add_on_prices.get(add_on.pk)
        if price is None:
            return ""
        found = standard_price(self.current, add_on, self.inputs.vehicle_class, self.inputs.size_variant)
        return f" at {dollars(price)}" + (f", standard {dollars(found.price)}" if found else "")


def is_dollars(record):
    return record.kind == record.Kind.AMOUNT_OFF


def dollars_key(line):
    """What a dollars-off line is from, or None for any other line."""
    if line.promotion is not None:
        return ("promotion", line.promotion.pk) if is_dollars(line.promotion) else None
    rule = line.customer_price_rule
    return ("rule", rule.pk) if rule is not None and is_dollars(rule) else None


def dollars(amount):
    return f"${amount:,.2f}"


def said(words, before, after, reason=""):
    """The log's words for a changed price: what changed, then the price
    before tax and the time on site where they did, and the reason under it.
    before and after are (total before tax, minutes on site)."""
    parts = list(words)
    if before[0] != after[0]:
        parts.append(f"{dollars(before[0])} to {dollars(after[0])} before tax")
    if before[1] != after[1] and after[1] is not None:
        parts.append(f"{format_minutes(before[1]) if before[1] is not None else 'no time'} to {format_minutes(after[1])}")
    text = " · ".join(parts)
    return f"{text}\nReason: {reason}" if reason and text else text or reason
