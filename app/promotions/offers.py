"""Which promotions apply, and when (decision 0189).

A promotion applies by itself to every price set while it runs: percent or
dollars off, with a first and last day and at least one service. What counts
is the day the price is set, in Eastern time, never the job's own date.

Editing or ending a promotion never changes a price already given, so each
one can be read as it stood at a moment, from its change history. A price
asked for later at an earlier moment, such as an offline request's, gets the
promotions of that moment."""

from dataclasses import dataclass, field

from django.utils import timezone

from .models import Promotion


def as_it_was(promotion, moment):
    """The promotion as it stood at the moment, or None before it was added.
    A copy to price with, never to save."""
    row = promotion.history.filter(history_date__lte=moment).exclude(history_type="-").order_by("-history_date", "-history_id").first()
    if row is None:
        return None
    then = row.instance
    then.services_then = frozenset(found.service_id for found in row.services.all())
    return then


BOOKINGS, GIFT_CARDS = Promotion.AppliesTo.BOOKINGS, Promotion.AppliesTo.GIFT_CARDS


def active_at(moment=None, applies_to=BOOKINGS):
    """The promotions that apply by themselves at the moment, or now: to a
    booking, or with GIFT_CARDS to a Full service gift card sale. One for
    both is in either (decision 0199)."""
    day = timezone.localdate(moment)
    if moment is None:
        found = Promotion.objects.filter(starts_on__lte=day, ends_on__gte=day).prefetch_related("services")
    else:
        found = [then for promotion in Promotion.objects.all() if (then := as_it_was(promotion, moment)) is not None]
    return [promotion for promotion in found if promotion.applies_by_itself and promotion.runs_on(day)
            and promotion.applies_to in (applies_to, Promotion.AppliesTo.BOTH)]


def covering(promotions, services):
    """The promotions that cover any of the services."""
    picked = {service.pk for service in services}
    return [promotion for promotion in promotions if promotion.covers(picked)]


# The chip row on Price & book, the booking screen and Reprice ------------------

NONE = "none"


def key(promotions):
    """What a chip sends: the promotions' ids, "3" or "3-5", or "none"."""
    return "-".join(str(pk) for pk in sorted({promotion.pk for promotion in promotions})) or NONE


@dataclass
class Row:
    """The chips. value is the one picked; auto the one that picks itself,
    sent back with the form so a pick by hand can be told from it."""

    options: list = field(default_factory=list)
    value: str = NONE
    auto: str = NONE
    promotions: list = field(default_factory=list)

    @property
    def by_hand(self):
        return self.value != self.auto


def make_row(auto, others, sent="", sent_auto=""):
    """A Row from the promotions that apply by themselves and the others that
    would apply alone. No promotion, no chips. A pick by hand stays while it
    is still offered; otherwise the row picks itself again."""
    alone = {promotion.pk: promotion for promotion in [*auto, *others]}
    if not alone:
        return Row()
    choices = {key(auto): list(auto)} if auto else {}
    choices.update({key([promotion]): [promotion] for promotion in alone.values() if key([promotion]) not in choices})
    choices[NONE] = []
    value = sent if sent in choices and sent != sent_auto else key(auto)
    options = [(name, " + ".join({one.pk: one.name for one in picked}.values()) or "None") for name, picked in choices.items()]
    return Row(options, value, key(auto), choices[value])
