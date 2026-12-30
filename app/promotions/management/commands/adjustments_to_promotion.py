"""Jobs priced the old way (decision 0189): before promotions applied by
themselves, a sale was given as an on-site adjustment with the sale's name as
its reason. This lists the booked and completed jobs with such an adjustment
and, with a promotion and --apply, replaces each with the promotion's line
where the total comes out the same to the cent. The rest are listed for the
owner and left alone.

  python manage.py adjustments_to_promotion "Christmas Sale 20%"
  python manage.py adjustments_to_promotion "Christmas Sale 20%" --promotion "Christmas Sale 20%"
  python manage.py adjustments_to_promotion "Christmas Sale 20%" --promotion "Christmas Sale 20%" --apply
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from appointments.models import Appointment, AppointmentLine
from appointments.repricing import DISCOUNTS, QUOTED_KINDS, booked_lines, booked_percent, discounts_given, is_typed, main_line, priced_when
from billing.tax import active_cover
from pricebook.models import PricedLine
from pricebook.pricing import Discount, best_discounts, priced_units
from promotions.models import Promotion


def promotion_amount(job, lines, promotion):
    """What the promotion takes off the job, by the engine: nothing off a
    price the owner typed, or a service with a discount already."""
    main = main_line(lines)
    if main is None or (job.quote and job.quote.priced_by_hand):
        return None
    quoted = [line for line in lines if line.kind in QUOTED_KINDS]
    units = priced_units(quoted, booked_percent(job, main))
    taken = {line.service_id for line in quoted if is_typed(line)}
    for given in discounts_given([line for line in quoted if line.kind in DISCOUNTS], units, priced_when(job)):
        taken |= given.services
    found = best_discounts([unit for unit in units if unit.service.pk not in taken], [Discount(promotion=promotion)])
    return found[0][1] if found else None


class Command(BaseCommand):
    help = "List jobs whose on-site adjustment was really a promotion, and replace each with the promotion's line where the total stays the same."

    def add_arguments(self, parser):
        parser.add_argument("reason", help="Text in the adjustment's reason, in any case.")
        parser.add_argument("--promotion", help="The promotion's name.")
        parser.add_argument("--apply", action="store_true", help="Make the changes. Without it, nothing is saved.")

    def handle(self, *args, **options):
        text = options["reason"].strip()
        if not text:
            raise CommandError("Give the text to look for in the reasons.")
        promotion = None
        if options["promotion"]:
            promotion = Promotion.objects.filter(name__iexact=options["promotion"].strip()).first()
            if promotion is None:
                raise CommandError(f"No promotion is named {options['promotion']!r}.")
            if promotion.kind not in Promotion.SALES:
                raise CommandError(f"{promotion} isn't a percent or dollar promotion.")
            if promotion.applies_to == Promotion.AppliesTo.GIFT_CARDS:
                raise CommandError(f"{promotion} is for gift cards only.")
        elif options["apply"]:
            raise CommandError("--apply needs --promotion.")
        jobs = Appointment.objects.filter(
            status__in=[Appointment.Status.BOOKED, Appointment.Status.COMPLETED],
            lines__kind=PricedLine.Kind.ADJUSTMENT, lines__reason__icontains=text,
        ).distinct().order_by("scheduled_start")
        same = others = 0
        for job in jobs:
            with transaction.atomic():
                job = Appointment.objects.select_for_update(of=("self",)).get(pk=job.pk)
                said, matches = self.one(job, text, promotion, options["apply"])
            same, others = same + matches, others + (not matches)
            day = timezone.localtime(job.scheduled_start).date()
            self.stdout.write(f"  Job {job.pk}  {day}  {job.get_status_display()}  {said}")
        if promotion is None:
            self.stdout.write(f"{others} job{'s' if others != 1 else ''}. Add --promotion to see which come out the same.")
        elif options["apply"]:
            self.stdout.write(f"{same} changed to the promotion. {others} left for you to check.")
        else:
            self.stdout.write(f"Dry run, nothing saved: {same} would change, {others} to check. Add --apply to change them.")

    def one(self, job, text, promotion, save):
        """(what to say of the job, whether the promotion gives its price)."""
        lines = booked_lines(job)
        matching = [line for line in lines if line.kind == PricedLine.Kind.ADJUSTMENT and text.casefold() in line.reason.casefold()]
        total = job.total_before_tax
        was = f"{', '.join(f'{line.amount:,.2f}' for line in matching)} of {total - sum(line.amount for line in matching):,.2f}"
        if promotion is None:
            return was, False
        if active_cover(job) is not None:
            return f"{was}: a gift card covers it", False
        if len(matching) != 1:
            return f"{was}: more than one such adjustment", False
        line = matching[0]
        amount = promotion_amount(job, lines, promotion)
        if amount is None:
            return f"{was}: the promotion doesn't cover it", False
        if -amount != line.amount:
            return f"{was}: the promotion gives {-amount:,.2f}", False
        if save:
            self.replace(job, line, promotion, amount)
            if job.total_before_tax != total:
                raise CommandError(f"Job {job.pk}: the total moved. Nothing was saved for it.")
        return f"{was}: same total", True

    @staticmethod
    def replace(job, line, promotion, amount):
        """The promotion's line where the adjustment was. The total, the tax
        and the payments stay as they are."""
        why = f"On-site adjustment changed to the promotion {promotion.name}"
        AppointmentLine.objects.create(
            appointment=job, position=line.position, kind=PricedLine.Kind.PROMOTION, description=promotion.name,
            amount=-amount, promotion=promotion,
        )
        line._change_reason = why
        line.delete()
        job._change_reason = why
        job.save()
