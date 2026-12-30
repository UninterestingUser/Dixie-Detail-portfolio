"""Recording payments (payments.md, decisions 0144 and 0145).

- A job's bill is its quoted total with tax (its lines and the sales tax at
  its address on its day). Its balance is that less what its payments put
  toward it so far; tips are recorded apart, never taxed, and never count
  toward the balance. A refund doesn't reopen the balance: it is money
  given back on a paid job, booked to Discounts & Refunds.
- A payment is recorded as the method and the amount received; split()
  puts up to the balance toward the job and the rest as the tip (decision
  0170). Stripe payments split the same way when matched. Payments fill
  the balance in the order they were made: when the job's total changes,
  resplit() works their splits out again and records each change, except
  for imported, exported and gift-card payments, which never change.
- A payment is by one method; a job paid two ways (a split), or in parts
  over time (partial), has a payment for each. Paying the balance in full
  marks the job paid (Appointment.paid_at). Nothing is texted: someone
  sends the receipt (billing.receipts, decision 0190).
- Check and Trade are the owner's only (decision 0053).
- A pay link payment is recorded on its job by itself, from Stripe's
  webhook. A Tap to Pay payment is a card-present Stripe charge: it waits
  unmatched until someone confirms its job, from the job's wait ("Card by
  Tap to Pay") or the list of unmatched payments, with suggestions.
- Before the launch (PAYMENTS_LIVE off), a Stripe payment is listed but
  never goes on Alerts or sends a push, and is never matched or
  suggested to an imported job.
"""

import datetime
import secrets
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Q, Sum
from django.urls import reverse
from django.utils import timezone

from core import formats

from .methods import OWNER_ONLY_METHODS, PaymentMethod
from .models import CardWait, GiftCardSale, PayLink, Payment, PaymentSettings, Refund, SplitChange, StripeCharge

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
# How long "Card by Tap to Pay" waits for the payment (decision 0145).
CARD_WAIT = datetime.timedelta(hours=2)
# An unmatched Stripe payment this old goes on Alerts, after the launch.
UNMATCHED_FOR = datetime.timedelta(hours=24)
# A Tap to Pay payment taken just before "Card by Tap to Pay" was tapped
# still counts: the phone's clock and Stripe's differ a little.
CLOCK_SLACK = datetime.timedelta(minutes=5)
# A customer back from paying this long with no Stripe event since goes on Alerts.
STRIPE_QUIET = datetime.timedelta(minutes=30)
# Pay link codes: 8 characters with no 0, O, 1, I, L or U, so one read
# aloud or copied by hand can't be mistaken. 30**8 is about 6.6e11.
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
CODE_LENGTH = 8
# The methods the payment screen records by hand, in its order. Card and
# Cash App Pay come through Stripe: the pay link or Tap to Pay.
BY_HAND = [
    PaymentMethod.CASH, PaymentMethod.VENMO, PaymentMethod.PAYPAL, PaymentMethod.CASH_APP_DIRECT,
    PaymentMethod.BITCOIN, PaymentMethod.CHECK, PaymentMethod.TRADE,
]


class PaymentError(ValueError):
    """Something the payment screen can't do, said plainly."""


def money(amount):
    return Decimal(amount).quantize(CENT, rounding=ROUND_HALF_UP)


def dollars(amount):
    return f"${money(amount):,}"


# The bill -------------------------------------------------------------------


def tax_of(job):
    from .tax import tax_line_for_appointment

    line = tax_line_for_appointment(job)
    return money(line.sales_tax) if line else ZERO


@dataclass
class Bill:
    before_tax: Decimal
    tax: Decimal
    total: Decimal
    paid: Decimal
    tips: Decimal
    refunded: Decimal
    balance: Decimal
    # Paid toward the job past its total: only by payments that never
    # change (imported, exported or gift card) when the total fell below
    # what they paid. A manager refunds it (decision 0170).
    overpaid: Decimal = ZERO

    @property
    def is_paid(self):
        return self.balance <= 0 and (self.total > 0 or self.paid > 0)


def counted(job):
    """The job's payments that count toward it: all but a Full service gift
    card's that was refunded in full, which put the job's lines back to what
    they were (billing.covers)."""
    return job.payments.filter(cover__released_at__isnull=True)


def bill(job):
    """The job's total with tax, what its payments put toward it, its tips,
    its refunds and the balance."""
    before_tax = money(job.total_before_tax)
    tax = tax_of(job)
    totals = counted(job).aggregate(paid=Sum("amount"), tips=Sum("tip"))
    refunded = Refund.objects.filter(payment__appointment=job, payment__cover__released_at__isnull=True).aggregate(total=Sum("amount"))["total"] or ZERO
    total = before_tax + tax
    paid = totals["paid"] or ZERO
    return Bill(before_tax, tax, total, paid, totals["tips"] or ZERO, refunded, max(total - paid, ZERO), max(paid - total, ZERO))


def balance(job):
    return bill(job).balance


def owner_only_allowed(user):
    from staff.authorization import user_is_manager

    return user_is_manager(user)


def job_reference(job):
    """The job's reference: the website's, such as "B7K4M9P2", or "J-1042"."""
    return job.reference or f"J-{job.pk}"


# Recording ------------------------------------------------------------------


def split(received, owed):
    """What was received, split: up to what is owed toward the job, and the
    rest the tip (decision 0170). Returns (toward, tip)."""
    received = money(received)
    toward = min(received, max(money(owed), ZERO))
    return toward, received - toward


def record(job, method, amount=None, *, tip=ZERO, received=None, user=None, paid_at=None, reference="", goods="", notes="",
           **stripe_fields):
    """Record one payment on the job and mark it paid when the balance is
    met. Given received, it is split when the job is locked: up to the
    balance toward the job, the rest the tip. Given amount, it is toward
    the job, never more than the balance, and tip is apart. Returns the
    Payment."""
    if received is not None:
        amount, tip = money(received), ZERO
    amount, tip = money(amount or 0), money(tip or 0)
    if amount < 0 or tip < 0:
        raise PaymentError("An amount can't be negative.")
    if amount + tip <= 0:
        raise PaymentError("Enter what was received.")
    if method in OWNER_ONLY_METHODS and user is not None and not owner_only_allowed(user):
        raise PaymentError("Only the owner records a check or a trade.")
    if method == PaymentMethod.TRADE and not goods.strip():
        raise PaymentError("For a trade, say what was received.")
    with transaction.atomic():
        from appointments.models import Appointment

        Appointment.objects.select_for_update().filter(pk=job.pk).first()
        if job.status == Appointment.Status.CANCELED:
            raise PaymentError("The job is canceled.")
        owed = balance(job)
        if received is not None:
            amount, tip = split(received, owed)
        elif amount > owed:
            raise PaymentError(f"More than the {dollars(owed)} balance. Enter the rest as the tip.")
        payment = Payment.objects.create(
            appointment=job, method=method, amount=amount, tip=tip, paid_at=paid_at or timezone.now(),
            reference=reference.strip()[:200], goods_description=goods.strip(), notes=notes.strip(), recorded_by=user,
            **stripe_fields,
        )
        settle(job)
    return payment


def settle(job):
    """Mark the job paid when its balance is met; clear it when a payment
    taken off leaves a balance."""
    owed = bill(job)
    last = counted(job).order_by("-paid_at").first()
    if owed.is_paid and job.paid_at is None:
        job.paid_at = last.paid_at
        job._change_reason = "Paid in full"
        job.save(update_fields=["paid_at"])
    elif not owed.is_paid and job.paid_at is not None:
        job.paid_at = None
        job._change_reason = "A balance is owed again"
        job.save(update_fields=["paid_at"])


def never_changes(payment):
    """An imported payment, one in an export batch, or a gift-card payment
    keeps its split whatever happens to the job's total."""
    return bool(payment.import_key or payment.export_batch_id or payment.gift_card_id
                or payment.method == PaymentMethod.GIFT_CARD)


def splits(rows, total):
    """[(payment, toward, tip)] of a job's payments, in the order they were
    made, for a total: each puts up to what is still owed toward the job, and
    the rest is its tip. One that never changes keeps its split."""
    found, left = [], total
    for payment in rows:
        toward, tip = (payment.amount, payment.tip) if never_changes(payment) else split(payment.received, left)
        left -= toward
        found.append((payment, toward, tip))
    return found


def becomes_tip(job, total):
    """How much more of what was paid would be a tip if the job's total with
    tax were this: what was paid over it (decisions 0170 and 0188)."""
    rows = list(counted(job).order_by("paid_at", "pk"))
    return max(sum((tip - payment.tip for payment, _, tip in splits(rows, money(total))), ZERO), ZERO)


def resplit(job, cause, user=None):
    """Work out the split of the job's payments again, in the order they
    were made, after its total changed: each puts up to what is still owed
    toward the job, and the rest is its tip. A payment that never changes
    still counts toward the total. Each change is recorded with its cause.
    Returns the SplitChanges."""
    from appointments.models import Appointment

    from . import covers

    with transaction.atomic():
        Appointment.objects.select_for_update().filter(pk=job.pk).first()
        covers.refit(job)
        rows = list(counted(job).select_for_update(of=("self",)).order_by("paid_at", "pk"))
        if not rows:
            return []
        changes = []
        for payment, amount, tip in splits(rows, bill(job).total):
            if (amount, tip) == (payment.amount, payment.tip):
                continue
            changes.append(SplitChange(payment=payment, old_amount=payment.amount, old_tip=payment.tip,
                                       new_amount=amount, new_tip=tip, cause=cause.strip()[:300], changed_by=user))
            payment.amount, payment.tip = amount, tip
            payment.save(update_fields=["amount", "tip"])
        SplitChange.objects.bulk_create(changes)
        # Only with a payment that can change: a job paid only by payments
        # that never change, such as an imported one, is never marked paid by
        # a change to its total.
        if not all(never_changes(payment) for payment in rows):
            settle(job)
    return changes


def split_words(toward, tip, still_owed, before_tax=None, tax=None):
    """"$280.30 toward the job ($256.00 + $24.30 tax), $19.70 tip" or
    "$200.00 toward the job, $80.30 still owed"."""
    words = f"{dollars(toward)} toward the job"
    if tax and before_tax is not None:
        words += f" ({dollars(before_tax)} + {dollars(tax)} tax)"
    if tip > 0:
        words += f", {dollars(tip)} tip"
    if still_owed > 0:
        words += f", {dollars(still_owed)} still owed"
    return words


def preview(job, received):
    """What recording received now would do, in words, for the payment
    screen to show under the amount before saving."""
    owed = bill(job)
    toward, tip = split(received, owed.balance)
    before_tax = tax = None
    if toward > 0 and toward == owed.balance and owed.tax > 0 and owed.total > 0:
        # Toward the whole balance: its share of the services and the tax.
        tax = money(toward * owed.tax / owed.total)
        before_tax = toward - tax
    return split_words(toward, tip, owed.balance - toward, before_tax, tax)


# Taking the rest off the price (decision 0170) ----------------------------------


def total_at(job, before_tax):
    """The job's total with tax if its price before tax were before_tax."""
    from .tax import job_tax_line

    if job.service_address is None:
        return money(before_tax)
    line = job_tax_line(job, money(before_tax))
    return money(before_tax) + money(line.sales_tax)


def price_for_paid(job, paid):
    """The price before tax whose total with tax is exactly paid, or, when
    rounding leaves no exact price, the highest one under it (the cent left
    over becomes the tip)."""
    paid = money(paid)
    tax_now = total_at(job, paid) - paid
    guess = money(paid * paid / (paid + tax_now)) if paid > 0 else ZERO
    best = ZERO
    for step in range(-10, 11):
        price = guess + step * CENT
        if price < 0:
            continue
        total = total_at(job, price)
        if total == paid:
            return price
        if total < paid and price > best:
            best = price
    return best


def price_for_total(job, total):
    """(price, typed total to keep) for a total typed after tax (decision
    0177): the lowest price before tax whose total with tax reaches it.
    When that one lands a cent over, no price is exact: the cent comes off
    the price, and the job keeps the typed total so its tax makes up the
    cent. Otherwise there is nothing to keep, and it is None."""
    total = money(total)
    if total <= 0:
        return ZERO, None
    price = money(total * total / total_at(job, total))
    while price > 0 and total_at(job, price - CENT) >= total:
        price -= CENT
    while total_at(job, price) < total:
        price += CENT
    if total_at(job, price) > total and total_at(job, price - CENT) + CENT == total:
        return price - CENT, total
    return price, None


def take_off_offer(job):
    """What "Take ... off the price" would take, and its reason, or None
    when nothing is owed or nothing was paid."""
    from appointments.models import Appointment

    owed = bill(job)
    if job.status == Appointment.Status.CANCELED or owed.balance <= 0 or owed.paid <= 0:
        return None
    return {"amount": owed.balance, "reason": f"Customer paid {dollars(owed.paid)}; rest taken off"}


def take_off(job, reason):
    """Set an on-site adjustment so what was paid toward the job meets its
    total with tax: the balance comes to $0.00. Returns what came off."""
    from appointments import booking

    offer = take_off_offer(job)
    if offer is None:
        raise PaymentError("Nothing is owed on this job, or nothing was paid toward it.")
    if not (reason or "").strip():
        raise PaymentError("Give the reason for taking it off.")
    price = price_for_paid(job, bill(job).paid)
    try:
        booking.set_final_price(job, price, reason.strip())
    except booking.BookingError as error:
        raise PaymentError(str(error)) from None
    return offer["amount"]


def remove(payment, user):
    """Take off a payment recorded by mistake: by hand only, not yet sent to
    the books, with no refund on it. A Full service gift card's puts the
    lines it covered back to their earlier prices."""
    if payment.is_stripe:
        raise PaymentError("A Stripe payment can't be taken off. Refund it in Stripe instead.")
    if payment.export_batch_id or payment.import_key:
        raise PaymentError("This payment is already in the books.")
    if payment.refunds.exists():
        raise PaymentError("This payment has a refund.")
    from . import covers

    job, cover = payment.appointment, cover_of(payment)
    with transaction.atomic():
        if cover is not None:
            covers.release(cover)
            job = cover.appointment
            log_on(job, "Gift card taken off")
        payment.delete()
        if cover is not None:
            resplit(job, "Gift card taken off", user)
        settle(job)


def cover_of(payment):
    """The Full service gift card's cover this payment makes now, or None."""
    from .models import GiftCardCover

    return GiftCardCover.objects.select_related("appointment", "gift_card").filter(payment=payment, released_at__isnull=True).first()


def log_on(job, words):
    """An entry in the job's own log."""
    job._change_reason = words
    job.save()


# Refunds ----------------------------------------------------------------------


def tax_in(payment, amount):
    """The sales tax in a refund: the part of it toward the job (the tip
    goes back last) times the job's share of tax in its total."""
    from .tax import active_cover

    job = payment.appointment
    job_bill, cover = bill(job), active_cover(job)
    total, tax = job_bill.total, job_bill.tax
    if cover is not None:
        if cover.payment_id == payment.pk:
            return cover.sales_tax
        # The rest of the job, which the other payments pay for.
        total, tax = total - cover.gift_card.amount, tax - cover.sales_tax
    if total <= 0 or tax <= 0:
        return ZERO
    already = payment.refunds.aggregate(total=Sum("amount"))["total"] or ZERO
    toward_job = max(min(money(amount), payment.amount - already), ZERO)
    return money(toward_job * tax / total)


def refundable(payment):
    return payment.amount + payment.tip - payment.refunded


def refund_by_hand(payment, amount, reason, user, refunded_at=None):
    """A refund of a payment not made through Stripe, recorded by a
    manager with a reason. A refund of a gift-card payment goes back onto
    the card (decision 0146). A Full service card's payment has only a full
    refund, which puts the job's lines back and makes the code work again
    (decision 0199)."""
    from staff.authorization import user_is_manager

    from . import covers

    if not user_is_manager(user):
        raise PaymentError("Only a manager records a refund.")
    if payment.is_stripe:
        raise PaymentError("Refund a card payment in Stripe; it arrives here by itself.")
    amount = money(amount or 0)
    if amount <= 0:
        raise PaymentError("Enter the amount given back.")
    if amount > refundable(payment):
        raise PaymentError(f"That's more than the {dollars(refundable(payment))} left on this payment.")
    if not (reason or "").strip():
        raise PaymentError("Give the reason for the refund.")
    if payment.gift_card_id and payment.gift_card.is_voided:
        raise PaymentError("That gift card is voided, so nothing can go back onto it.")
    cover = cover_of(payment)
    if cover is not None and amount != payment.amount:
        raise PaymentError(f"A Full service card is refunded whole: {dollars(payment.amount)}.")
    with transaction.atomic():
        # Two taps on Record refund give one refund.
        payment = Payment.objects.select_for_update(of=("self",)).get(pk=payment.pk)
        if amount > refundable(payment):
            raise PaymentError("That refund is already recorded.")
        refund = Refund.objects.create(payment=payment, amount=amount, tax_refunded=tax_in(payment, amount),
                                       reason=reason.strip(), refunded_at=refunded_at or timezone.now(), recorded_by=user)
        if cover is not None:
            covers.release(cover)
            log_on(cover.appointment, "Gift card refunded")
            resplit(cover.appointment, "Gift card refunded", user)
            settle(cover.appointment)
    return refund


def refund_from_stripe(charge, refund_id, amount, refunded_at, reason):
    """A refund made in Stripe, recorded on its payment once. When the
    charge isn't on a job yet, it is kept on the charge and recorded when
    the charge is matched."""
    if Refund.objects.filter(stripe_refund_id=refund_id).exists():
        return None
    entry = {"id": refund_id, "amount": str(money(amount)), "at": refunded_at.isoformat(), "reason": reason}
    if charge.payment_id is None:
        if refund_id not in {kept["id"] for kept in charge.pending_refunds}:
            charge.pending_refunds = [*charge.pending_refunds, entry]
            charge.save(update_fields=["pending_refunds"])
        return None
    return stripe_refund_on(charge.payment, entry)


def stripe_refund_on(payment, entry):
    amount = min(money(entry["amount"]), refundable(payment))
    return Refund.objects.create(payment=payment, amount=amount, tax_refunded=tax_in(payment, amount), reason=entry["reason"],
                                 refunded_at=datetime.datetime.fromisoformat(entry["at"]), stripe_refund_id=entry["id"])


def apply_pending_refunds(charge):
    """The refunds made in Stripe before the charge was matched."""
    for entry in charge.pending_refunds:
        if not Refund.objects.filter(stripe_refund_id=entry["id"]).exists():
            stripe_refund_on(charge.payment, entry)
    if charge.pending_refunds:
        charge.pending_refunds = []
        charge.save(update_fields=["pending_refunds"])


# Stripe payments ------------------------------------------------------------------


def stripe_fields(charge):
    return {"reference": charge.charge_id, "stripe_charge_id": charge.charge_id,
            "processor_fee": charge.fee, "net_amount": charge.net}


def record_charge_on(job, charge, user=None):
    """Record a Stripe charge on the job: toward the balance, at most all of
    it, and the rest as the tip. Returns the Payment."""
    with transaction.atomic():
        charge = StripeCharge.objects.select_for_update().get(pk=charge.pk)
        if charge.payment_id:
            raise PaymentError("That payment is already on a job.")
        if charge.gift_card_id:
            raise PaymentError("That payment paid for a gift card.")
        if charge.dismissed_at:
            raise PaymentError("That payment was marked as not for a job here.")
        payment = record(job, charge.method, received=charge.amount, user=user, paid_at=charge.paid_at,
                         **stripe_fields(charge))
        if payment.tip and charge.kind != StripeCharge.Kind.CARD_PRESENT:
            payment.notes = "Paid by pay link for more than the balance when it arrived: the rest is recorded as the tip."
            payment.save(update_fields=["notes"])
        charge.payment = payment
        charge.save(update_fields=["payment"])
        CardWait.objects.filter(appointment=job, ended_at__isnull=True).update(ended_at=timezone.now())
        apply_pending_refunds(charge)
    return payment


def dismiss(charge, user, reason):
    if not charge.is_open:
        raise PaymentError("That payment is already used or set aside.")
    if not (reason or "").strip():
        raise PaymentError("Say what it was for, such as a job booked through Setmore.")
    charge.dismissed_at, charge.dismissed_by, charge.dismissed_reason = timezone.now(), user, reason.strip()[:200]
    charge.save(update_fields=["dismissed_at", "dismissed_by", "dismissed_reason"])


def may_match(job, charge):
    """Before the launch, or for a payment taken before it, an imported job
    is never matched or suggested (decision 0145)."""
    from appointments.models import Appointment

    if job.source == Appointment.Source.IMPORT and (not settings.PAYMENTS_LIVE or charge.before_launch):
        return False
    return job.status != Appointment.Status.CANCELED


def open_charges():
    """Stripe payments not on a job, not a gift card's sale and not set aside."""
    return StripeCharge.objects.filter(payment__isnull=True, gift_card__isnull=True, dismissed_at__isnull=True)


# Tap to Pay -----------------------------------------------------------------


# What is paid for is a job, or a gift card sale (decision 0199): a pay link
# and a wait for Tap to Pay belong to one of them.


def is_sale(thing):
    return isinstance(thing, GiftCardSale)


def link_field(thing):
    """{"appointment": job} or {"gift_card_sale": sale}: where a PayLink, a
    CardWait or a text keeps what it is for."""
    return {"gift_card_sale" if is_sale(thing) else "appointment": thing}


def owed_on(thing):
    """What a job, or a gift card sale, still owes. A sale is paid whole."""
    if is_sale(thing):
        return ZERO if thing.is_paid else thing.amount
    return balance(thing)


def paid_by(link):
    """The job or the gift card sale a pay link or a wait is for."""
    return link.gift_card_sale if link.gift_card_sale_id else link.appointment


def nothing_owed(thing):
    return "This gift card is already paid for." if is_sale(thing) else "Nothing is owed on this job."


def start_wait(thing, user, now=None):
    """"Card by Tap to Pay": wait up to CARD_WAIT for the payment."""
    now = now or timezone.now()
    owed = owed_on(thing)
    if owed <= 0:
        raise PaymentError(nothing_owed(thing))
    end_waits(thing, now)
    return CardWait.objects.create(**link_field(thing), started_at=now, started_by=user, balance=owed, ends_at=now + CARD_WAIT)


def end_waits(thing, now=None):
    CardWait.objects.filter(**link_field(thing), ended_at__isnull=True).update(ended_at=now or timezone.now())


def active_wait(thing, now=None):
    now = now or timezone.now()
    return CardWait.objects.filter(**link_field(thing), ended_at__isnull=True, ends_at__gt=now).first()


def offer(wait):
    """The next card-present payment of at least the wait's balance, taken after it started and within
    CARD_WAIT, not on a job and not passed: the one to offer, or None."""
    if wait is None:
        return None
    candidates = open_charges().filter(
        kind=StripeCharge.Kind.CARD_PRESENT, amount__gte=wait.balance,
        paid_at__gte=wait.started_at - CLOCK_SLACK, paid_at__lte=wait.ends_at,
    ).exclude(pk__in=wait.passed.values("pk")).order_by("paid_at")
    return next((charge for charge in candidates if wait.gift_card_sale_id or may_match(wait.appointment, charge)), None)


def offer_text(charge, thing):
    """"$215.00 at 2:14 PM: match to this job? $15.00 over the balance as a tip"."""
    if is_sale(thing):
        text = f"{dollars(charge.amount)} at {timezone.localtime(charge.paid_at):%-I:%M %p}: match to this gift card?"
        return text + (f" {dollars(charge.amount - thing.amount)} over is a tip" if charge.amount > thing.amount else "")
    owed = balance(thing)
    text = f"{dollars(charge.amount)} at {timezone.localtime(charge.paid_at):%-I:%M %p}: match to this job?"
    over = charge.amount - owed
    if over > 0:
        text += f" {dollars(over)} over the balance as a tip"
    elif over < 0:
        text += f" {dollars(-over)} short: the rest stays owed"
    return text


def pass_on(wait, charge):
    wait.passed.add(charge)


def waits_for(charge):
    """The open waits this card-present payment fits."""
    return [
        wait for wait in CardWait.objects.filter(
            ended_at__isnull=True, ends_at__gte=charge.paid_at, started_at__lte=charge.paid_at + CLOCK_SLACK,
            balance__lte=charge.amount,
        ).select_related("appointment__customer", "gift_card_sale__buyer", "started_by")
        if offer(wait) == charge
    ]


def suggestions(charge):
    """Jobs an unmatched payment may be for: the same day in Eastern time,
    owing no more than it, soonest to the payment first."""
    from appointments.models import Appointment

    day = timezone.localtime(charge.paid_at).date()
    start = timezone.make_aware(datetime.datetime.combine(day, datetime.time.min))
    jobs = Appointment.objects.filter(
        scheduled_start__gte=start, scheduled_start__lt=start + datetime.timedelta(days=1), paid_at__isnull=True,
        is_test=False,
    ).exclude(status=Appointment.Status.CANCELED).select_related("customer")
    found = []
    for job in jobs:
        owed = balance(job)
        if owed > 0 and owed <= charge.amount and may_match(job, charge):
            found.append((abs((job.scheduled_start - charge.paid_at).total_seconds()), job, owed))
    return [(job, owed) for _, job, owed in sorted(found, key=lambda row: row[0])]


def charges_to_match(now=None):
    """Unmatched Stripe payments 24 hours old, after the launch only."""
    if not settings.PAYMENTS_LIVE:
        return StripeCharge.objects.none()
    now = now or timezone.now()
    return open_charges().filter(before_launch=False, received_at__lte=now - UNMATCHED_FOR)


# Unpaid jobs ----------------------------------------------------------------


def unpaid_jobs():
    """Completed jobs with a balance, oldest first, as (job, balance). Not
    imported jobs, which the old books hold, nor test records."""
    from appointments.models import Appointment

    jobs = Appointment.objects.filter(status=Appointment.Status.COMPLETED, paid_at__isnull=True, is_test=False).exclude(
        source=Appointment.Source.IMPORT).select_related("customer").order_by("completed_at", "scheduled_start")
    return [(job, owed) for job in jobs for owed in [balance(job)] if owed > 0]


def unpaid_to_follow_up(now=None):
    """Unpaid jobs PaymentSettings.unpaid_days after they were completed: on Alerts."""
    now = now or timezone.now()
    days = PaymentSettings.get().unpaid_days
    cutoff = now - datetime.timedelta(days=days)
    return [(job, owed) for job, owed in unpaid_jobs() if (job.completed_at or job.scheduled_start) <= cutoff]


# Stripe gone quiet -----------------------------------------------------------


@dataclass
class StripeProblem:
    when: datetime.datetime
    title: str
    detail: str


def stripe_problem(now=None):
    """A StripeProblem for Alerts when a customer came back from paying more
    than STRIPE_QUIET ago and no Stripe event has arrived since, after the
    launch; None otherwise. Stripe sends the payment's event at once, so
    its webhook is likely failing (decision 0156)."""
    from .models import StripeEvent

    if not settings.PAYMENTS_LIVE:
        return None
    now = now or timezone.now()
    link = PayLink.objects.filter(returned_at__isnull=False).order_by("-returned_at").first()
    if link is None or now - link.returned_at < STRIPE_QUIET:
        return None
    if StripeEvent.objects.filter(received_at__gte=link.returned_at).exists():
        return None
    last = StripeEvent.objects.order_by("-received_at").first()
    heard = f"Last heard from Stripe {formats.short_when(last.received_at)}." if last else "Nothing has come from Stripe yet."
    return StripeProblem(link.returned_at + STRIPE_QUIET, "Stripe silent",
                         f"A customer paid {formats.short_when(link.returned_at)}, and it isn't on the job. {heard} Check the webhook in Stripe.")


def checkout_arrived(link):
    """Whether the payment made on the link's last Checkout page is on its job
    or its gift card: Stripe's webhook for it has arrived."""
    return bool(link.session_id) and StripeCharge.objects.filter(
        Q(payment__isnull=False) | Q(gift_card__isnull=False), checkout_session_id=link.session_id).exists()


def returned_from_paying(link, now=None):
    """The customer is back from Stripe's Checkout page with a balance still
    showing: the event is on its way. Recorded for stripe_problem."""
    if link.session_id and owed_on(paid_by(link)) > 0 and not checkout_arrived(link):
        PayLink.objects.filter(pk=link.pk).update(returned_at=now or timezone.now())


# The pay link and its text -------------------------------------------------------


def new_code():
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def pay_link(thing):
    """The PayLink of a job or a gift card sale, made the first time."""
    link = PayLink.objects.filter(**link_field(thing)).first()
    if link:
        return link
    for _ in range(5):
        code = new_code()
        if not PayLink.objects.filter(code=code).exists():
            return PayLink.objects.get_or_create(**link_field(thing), defaults={"code": code})[0]
    raise PaymentError("Couldn't make a pay link code. Try again.")


def pay_url(link):
    return f"{settings.PAY_LINK_BASE}/pay/{link.code}"


def text_pay_link(thing, user):
    """Text "Your total today is $X. Pay securely here: {link}" to the
    customer of a job, or the buyer of a gift card. Someone tapped it: the
    mode and consent checks apply, quiet hours don't."""
    from messaging import outbox, placeholders, templates
    from messaging.models import Message

    owed, customer = owed_on(thing), thing.buyer if is_sale(thing) else thing.customer
    if owed <= 0:
        raise PaymentError(nothing_owed(thing))
    if customer is None or not customer.mobile:
        raise PaymentError("No mobile number on record. Show the QR code instead.")
    details = {
        **placeholders.vehicle_details([] if is_sale(thing) else templates.job_vehicles(thing)),
        "price": placeholders.price(owed), "payment_link": pay_url(pay_link(thing)), "phone": templates.business_phone(),
        "customer_name": placeholders.customer_name(customer.first_name),
    }
    return outbox.queue(Message.Kind.PAYMENT_LINK, customer=customer, **link_field(thing), details=details,
                        trigger=Message.Trigger.STAFF)


def payment_screen(thing):
    return reverse("gift-card-sale" if is_sale(thing) else "appointment-payments", args=[thing.pk])


# Checkout from the pay link ---------------------------------------------------

# A Checkout session is made for an hour, and reused for the same amount
# while it has at least REUSE_MARGIN left, so opening the link twice, or a
# phone's link preview, doesn't make a new one each time.
SESSION_LIFETIME = datetime.timedelta(hours=1)
REUSE_MARGIN = datetime.timedelta(minutes=10)
# The only place the pay link ever redirects to.
STRIPE_CHECKOUT = "https://checkout.stripe.com/"


def checkout_details(link, thing, owed):
    """What Stripe's page and its Dashboard say is being paid for."""
    from messaging import placeholders, templates

    if is_sale(thing):
        return {
            "name": f"Gift card: {thing.service}" if thing.is_full_service else f"Gift card, {dollars(owed)}",
            "description": "Dixie Detail. Sales tax included.",
            "reference": f"G-{thing.pk}", "about": f"Dixie Detail gift card sale G-{thing.pk}",
            "metadata": {"pay_code": link.code, "gift_card_sale": f"G-{thing.pk}"}, "email": thing.buyer.email if thing.buyer else "",
        }
    reference = job_reference(thing)
    return {
        "name": f"{templates.service_name(thing)} on {placeholders.date(thing.scheduled_start)}",
        "description": f"Dixie Detail, job {reference}. The balance due, sales tax included.",
        "reference": reference, "about": f"Dixie Detail job {reference}",
        "metadata": {"pay_code": link.code, "job_reference": reference}, "email": thing.customer.email,
    }


def checkout_url(link, now=None):
    """The Stripe Checkout address for what is owed now: a fresh
    session, or the last one when it is for the same amount and still open.
    Raises stripe.StripeError when Stripe can't be reached."""
    from . import stripe

    now = now or timezone.now()
    with transaction.atomic():
        link = PayLink.objects.select_for_update(of=("self",)).select_related("appointment__customer", "gift_card_sale__buyer").get(pk=link.pk)
        thing = paid_by(link)
        owed = owed_on(thing)
        if (link.session_url and link.session_amount == owed and link.session_expires_at
                and link.session_expires_at - REUSE_MARGIN > now):
            return link.session_url
        about = checkout_details(link, thing, owed)
        params = {
            "mode": "payment",
            "line_items": [{
                "quantity": 1,
                "price_data": {"currency": "usd", "unit_amount": stripe.cents(owed), "product_data": {
                    "name": about["name"], "description": about["description"],
                }},
            }],
            "client_reference_id": about["reference"],
            "metadata": about["metadata"],
            "payment_intent_data": {"metadata": about["metadata"], "description": about["about"]},
            "success_url": f"{pay_url(link)}?done=1",
            "cancel_url": f"{pay_url(link)}?canceled=1",
            "expires_at": int((now + SESSION_LIFETIME).timestamp()),
        }
        if about["email"]:
            # Stripe's own email receipt goes here, if turned on in Stripe.
            params["customer_email"] = about["email"]
        session = stripe.create_checkout_session(params, idempotency_key=f"pay-{link.code}-{stripe.cents(owed)}-{int(now.timestamp()) // 60}")
        if not str(session.get("url", "")).startswith(STRIPE_CHECKOUT):
            raise stripe.StripeError(None, "Stripe gave no Checkout address")
        link.session_id, link.session_url = str(session.get("id", ""))[:100], str(session.get("url", ""))
        link.session_amount, link.session_expires_at = owed, now + SESSION_LIFETIME
        link.save(update_fields=["session_id", "session_url", "session_amount", "session_expires_at"])
        return link.session_url
