"""A Full service gift card paying for the work it was sold for (decision 0199).

- It covers a job of the same service, vehicle class and size, or, for a
  manager with a reason, any job with a main service ("Cover it anyway").
- The covered lines are the main service, its condition up to the card's
  level, and the card's add-ons on the job. The card's amount becomes their
  price: before tax and tax at the job's own rate, coming to exactly the
  card's amount. A promotion or customer discount comes off them, and so does
  their share of an on-site adjustment that took money off.
- Everything else keeps its price and is paid another way: a condition
  above the card's, another add-on, an on-site charge, and their part of a
  discount.
- What the lines were is kept (GiftCardCover.lines_before). A later change
  to the job is worked out on those, then covered again, so Reprice never
  moves the covered lines, and taking the payment off puts them back.

gift_cards.use() is the only way in. Nothing here depends on a screen.
"""

from decimal import Decimal

from django.utils import timezone

from pricebook.models import PricedLine
from pricebook.pricing import NotPriced, base_price, condition_line, priced_units

from .models import GiftCardCover, Payment
from .tax import active_cover, tax_line, to_cents

ZERO = Decimal("0.00")
Kind = PricedLine.Kind
# What a line is kept and copied by; the links by id, the numbers as text.
LINKS = ("service", "promotion", "customer_price_rule", "pricebook_version", "vehicle_class", "size_variant")
NUMBERS = ("amount", "one_person_service_hours")
FIELDS = [name for name in PricedLine.COPIED_FIELDS if name != "position"]


# The price of the covered lines -----------------------------------------------


def rate_known(job):
    """Whether the job's address has a sales tax rate on file, 0% included.
    Without one the card's whole amount would count as income."""
    if job.service_address is None:
        return False
    line = tax_line(job.service_address, ZERO, timezone.localtime(job.scheduled_start).date())
    return bool(line.rate) or not line.needs_check


def figures(job, amount):
    """(before tax, sales tax) of the covered lines: together exactly the
    amount, at the job's rate on its day. State and local tax round apart, so
    the last cent of some amounts goes on the tax, as for a total typed on
    Reprice (decision 0177)."""
    line = tax_line(job.service_address, amount, timezone.localtime(job.scheduled_start).date())
    before_tax = to_cents(amount * 100 / (100 + line.rate))
    return before_tax, amount - before_tax


# Lines, kept and copied --------------------------------------------------------


def copied(line, **changes):
    """A line's own fields, from an appointment line or a draft."""
    return {**{name: getattr(line, name) for name in FIELDS}, **changes}


def as_line(draft):
    """A line not saved, from a draft of one."""
    from appointments.models import AppointmentLine

    return AppointmentLine(**copied(draft))


def priced_at(line, amount):
    line = as_line(line)
    line.amount = amount
    return line


def packed(line):
    row = {}
    for name in FIELDS:
        value = getattr(line, name)
        if name in LINKS:
            value = value.pk if value is not None else None
        elif name in NUMBERS:
            value = str(value) if value is not None else None
        row[name] = value
    return row


def unpacked(rows):
    """[fields] of the lines kept, with their records. One deleted since,
    such as a promotion no other job used, is left empty."""
    from appointments.models import AppointmentLine

    found = {name: AppointmentLine._meta.get_field(name).related_model.objects.in_bulk({row[name] for row in rows if row[name]}) for name in LINKS}
    lines = []
    for row in rows:
        fields = {name: found[name].get(value) if name in LINKS else Decimal(value) if name in NUMBERS and value is not None else value
                  for name, value in row.items()}
        lines.append(fields)
    return lines


def lines_without(cover):
    """The job's priced lines as they are without the card, not saved."""
    from appointments.models import AppointmentLine

    return [AppointmentLine(appointment=cover.appointment, position=position, **fields)
            for position, fields in enumerate(unpacked(cover.lines_before))]


def write(job, rows):
    """Replace the job's priced lines with rows, [(fields, covered)]. The
    owner's own lines, such as an on-site adjustment, stay after them."""
    from appointments.models import AppointmentLine
    from appointments.repricing import QUOTED_KINDS

    kept = list(job.lines.exclude(kind__in=QUOTED_KINDS).order_by("position", "id"))
    job.lines.filter(kind__in=QUOTED_KINDS).delete()
    for position, (fields, covered) in enumerate(rows):
        AppointmentLine.objects.create(appointment=job, position=position, covered=covered, **fields)
    for position, line in enumerate(kept, len(rows)):
        line.position = position
        line.save(update_fields=["position"])
    fresh(job)


def fresh(job):
    """Forget the lines read before, so the next total reads the new ones."""
    getattr(job, "_prefetched_objects_cache", {}).pop("lines", None)


# What the card covers -------------------------------------------------------------


def main_of(lines):
    from appointments.repricing import main_line

    return main_line(lines)


def matches(main, card):
    """Whether the job's main service is what the card was sold for: its
    service, class and size. A service priced the same for every size has no
    size on its line."""
    return main is not None and card.is_full_service and main.service.pk == card.service_id and (
        main.vehicle_class is not None and main.vehicle_class.pk == card.vehicle_class_id) and (
        main.size_variant is None or main.size_variant.pk == card.size_variant_id)


def condition_over(job, lines, main, card):
    """(the condition the card covers as a line's fields or None, what the
    job's higher condition costs over it)."""
    from appointments.booking import version_for

    level, over = card.condition_level or 1, main.condition_level or 0
    conditions = sum((line.amount for line in lines if line.kind == Kind.CONDITION), ZERO)
    if over <= level:
        return None, None
    version = main.pricebook_version or version_for(timezone.localdate(job.scheduled_start))
    found = version.condition_levels.filter(level=level).first() if version else None
    if conditions:
        covered = condition_line(main, found) if found is not None and found.adjustment_percent else None
        if covered is not None and covered.amount >= conditions:
            return None, None
        return covered, conditions - (covered.amount if covered is not None else ZERO)
    # A price typed for the whole job: over what the card's work costs.
    if job.quote is None or not job.quote.priced_by_hand or main.vehicle_class is None:
        return None, None
    try:
        regular = base_price(version, main.service, main.vehicle_class, main.size_variant).price
        if found is not None and found.adjustment_percent:
            regular += condition_line(priced_at(main, regular), found).amount
        own = {line.service.pk for line in lines if line.kind == Kind.ADD_ON and line.service is not None}
        included = {add_on.pk for add_on in job.quote.add_ons.all()} - own
        regular += sum((base_price(version, add_on, main.vehicle_class, main.size_variant).price
                        for add_on in card.add_ons.all() if add_on.pk in included), ZERO)
    except NotPriced:
        return None, None
    return None, max(main.amount - regular, ZERO)


def split(job, lines, card):
    """What the card covers of the job's priced lines, and what stays:
    (covered, rest, discounts), the first two as fields at their regular
    prices, and the discounts as (fields, share of it on the covered lines)."""
    from appointments.repricing import DISCOUNTS, booked_percent, discounts_given, priced_when

    main, wanted = main_of(lines), {add_on.pk for add_on in card.add_ons.all()}
    at_level, extra = condition_over(job, lines, main, card)
    covered, rest, parted = [], [], False
    for line in lines:
        if line.kind in DISCOUNTS:
            continue
        if line is main:
            if extra and not any(other.kind == Kind.CONDITION for other in lines):
                covered.append(copied(line, amount=line.amount - extra))
                rest.append(copied(line, kind=Kind.CONDITION, description=f"Condition level {main.condition_level} over the gift card's",
                                   amount=extra, one_person_service_hours=None))
            else:
                covered.append(copied(line))
        elif line.kind == Kind.CONDITION and extra is not None:
            if parted:
                continue  # Counted with the first: a job has one condition line.
            if at_level is None:
                rest.append(copied(line))
            else:
                hours, under = line.one_person_service_hours, at_level.one_person_service_hours
                covered.append(copied(at_level))
                rest.append(copied(line, description=f"Condition level {line.condition_level or main.condition_level} over the gift card's",
                                   amount=extra, one_person_service_hours=hours - under if hours is not None and under is not None else hours))
                parted = True
        elif line.kind == Kind.CONDITION or line.kind == Kind.ADD_ON and line.service is not None and line.service.pk in wanted:
            covered.append(copied(line))
        else:
            rest.append(copied(line))
    # Each discount's part on the covered lines comes off with it.
    units = {unit.service.pk: unit.amount for unit in priced_units(lines)}
    mine = {}
    for fields in covered:
        if fields["service"] is not None:
            mine[fields["service"].pk] = mine.get(fields["service"].pk, ZERO) + fields["amount"]
    discounts = []
    given = [line for line in lines if line.kind in DISCOUNTS]
    for one in discounts_given(given, priced_units(lines, booked_percent(job, main)), priced_when(job)):
        whole = sum((units[pk] for pk in one.services), ZERO)
        part = sum((mine.get(pk, ZERO) for pk in one.services), ZERO)
        share = to_cents(-one.line.amount * part / whole) if whole else -one.line.amount
        discounts.append((copied(one.line), share))
    return covered, rest, discounts


def shared_out(covered, before_tax):
    """The covered lines with before_tax as their price, each its share."""
    regular = sum((fields["amount"] for fields in covered), ZERO)
    if not regular:
        return [{**fields, "amount": before_tax if not number else ZERO} for number, fields in enumerate(covered)]
    rows = [{**fields, "amount": to_cents(before_tax * fields["amount"] / regular)} for fields in covered]
    # The cents rounding leaves go on the largest, the service itself.
    largest = max(rows, key=lambda fields: fields["amount"])
    largest["amount"] += before_tax - sum((fields["amount"] for fields in rows), ZERO)
    return rows


def laid(job, lines, card, before_tax):
    """[(fields, covered)]: the job's priced lines with the card paying for
    its part, from what they are without it."""
    covered, rest, discounts = split(job, lines, card)
    rows = [(fields, True) for fields in shared_out(covered, before_tax)] + [(fields, False) for fields in rest]
    for fields, share in discounts:
        if left := fields["amount"] + share:
            rows.append(({**fields, "amount": left}, False))
    return rows


# Covering a job, keeping it covered, and putting it back ----------------------


def adjusted_off(job, part, whole):
    """Take the covered lines' share off the lines that took money off the
    whole job, such as an on-site adjustment. Returns what came off, to put
    back later. Money added on site is something else, and stays owed."""
    taken = []
    for line in job.lines.filter(kind__in=[Kind.ADJUSTMENT, Kind.NO_CHARGE], amount__lt=0):
        share = to_cents(line.amount * part / whole) if whole else line.amount
        if not share:
            continue
        taken.append({"kind": line.kind, "description": line.description, "reason": line.reason, "amount": str(share)})
        if share == line.amount:
            line.delete()
        else:
            line.amount -= share
            line.save(update_fields=["amount"])
    fresh(job)
    return taken


def put_adjustments_back(job, taken):
    from appointments.models import AppointmentLine

    for row in taken:
        amount = Decimal(row["amount"])
        line = job.lines.filter(kind=row["kind"], description=row["description"], reason=row["reason"]).first()
        if line is not None:
            line.amount += amount
            line.save(update_fields=["amount"])
        else:
            last = job.lines.order_by("-position").first()
            AppointmentLine.objects.create(appointment=job, position=last.position + 1 if last else 0, kind=row["kind"],
                                           description=row["description"], reason=row["reason"], amount=amount)
    fresh(job)


def lay(cover):
    """Write the job's lines with the card paying for its part."""
    write(cover.appointment, laid(cover.appointment, lines_without(cover), cover.gift_card, cover.before_tax))


def start(job, card, *, user=None, paid_at=None, reason=""):
    """Pay for the job's covered lines with the card. The caller holds the
    transaction and the locks, and has checked the card. Returns the
    GiftCardCover."""
    from appointments.booking import keep_typed_total
    from appointments.repricing import QUOTED_KINDS, booked_lines

    lines = [line for line in booked_lines(job) if line.kind in QUOTED_KINDS]
    covered, _, discounts = split(job, lines, card)
    part = sum((fields["amount"] for fields in covered), ZERO) - sum((share for _, share in discounts), ZERO)
    whole = sum((line.amount for line in lines), ZERO)
    payment = Payment.objects.create(appointment=job, method="gift_card", amount=card.amount, paid_at=paid_at or timezone.now(),
                                     reference=card.code, gift_card=card, recorded_by=user)
    before_tax, sales_tax = figures(job, card.amount)
    typed = job.typed_total
    cover = GiftCardCover.objects.create(
        payment=payment, appointment=job, gift_card=card, before_tax=before_tax, sales_tax=sales_tax,
        lines_before=[packed(line) for line in lines], adjustments_before=adjusted_off(job, part, whole),
        typed_total_before=typed, override_reason=reason, made_by=user,
    )
    lay(cover)
    keep_typed_total(job, None)
    return cover


def repriced(job):
    """After Reprice wrote the job's priced lines as they are without the
    card: keep those, and cover them again."""
    from appointments.repricing import QUOTED_KINDS

    # Not active_cover(), which asks the lines, and they were just replaced.
    cover = GiftCardCover.objects.select_related("gift_card", "payment").filter(appointment=job, released_at__isnull=True).first()
    if cover is None:
        return
    fresh(job)
    cover.appointment = job
    cover.lines_before = [packed(line) for line in job.lines.filter(kind__in=QUOTED_KINDS).select_related(*LINKS)]
    cover.save(update_fields=["lines_before"])
    lay(cover)


def refit(job):
    """A new day or address can change the job's tax rate: the covered lines
    and their tax still come to the card's amount."""
    cover = active_cover(job)
    if cover is None or not rate_known(job):
        return
    before_tax, sales_tax = figures(job, cover.gift_card.amount)
    if (before_tax, sales_tax) == (cover.before_tax, cover.sales_tax):
        return
    cover.appointment, cover.before_tax, cover.sales_tax = job, before_tax, sales_tax
    cover.save(update_fields=["before_tax", "sales_tax"])
    lay(cover)


def release(cover, now=None):
    """Put the job's lines back to what they are without the card."""
    from appointments.booking import keep_typed_total
    from appointments.models import Appointment

    job = cover.appointment
    Appointment.objects.select_for_update().filter(pk=job.pk).first()
    write(job, [(fields, False) for fields in unpacked(cover.lines_before)])
    put_adjustments_back(job, cover.adjustments_before)
    cover.released_at = now or timezone.now()
    cover.save(update_fields=["released_at"])
    keep_typed_total(job, cover.typed_total_before)
