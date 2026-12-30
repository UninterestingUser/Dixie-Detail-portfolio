"""Selling, using and voiding gift cards (decisions 0054, 0146 and 0199).

- A card is sold as a dollar balance, sales tax included and none charged
  at the sale. The buyer is an existing customer, or a name and a mobile
  number: a number already on record is that customer, quietly, and any
  other becomes a new customer, with no text consent. The recipient is
  optional, a name only, and is never texted.
- A Cash value card's amount is typed. A Full service card is sold for one
  service in one class and size, with a condition and add-ons, and its
  amount is worked out (price_work): today's price, less a promotion that
  includes gift cards, plus sales tax at the highest rate on file.
- Until it is paid, a sale is a GiftCardSale, not a gift card. pay_sale()
  makes the card and its code, in one transaction with the payment: one of
  the payment screen's methods by hand (Check for the owner only; never a
  trade or another gift card), the sale's pay link, or a Tap to Pay payment,
  which brings Stripe's fee and net. It takes at least the whole amount;
  anything over is the tip (decision 0201).
- The code reads like DD-7KQ4-M9XP: eight random characters with no 0, O,
  1, I, L or U, so it can be read aloud or copied by hand. A code is found
  however it is typed: lower case, spaces, dashes, with or without "DD".
- use() is how a card pays for a job, from any screen. A Full service card
  not used yet pays for the work it was sold for in full, whatever that costs
  now (billing.covers); otherwise a card is dollars.
- As dollars, redeeming takes up to the card's balance and up to the job's balance;
  the rest is paid another way. A card can span several jobs. A refund of
  a gift-card payment goes back onto the card.
- A void is a manager's only, with a reason. It records the balance it
  released and how that went back to the buyer, if it did, and ends the
  card; how it posts in GnuCash is settled in Phase 6.
- Outstanding, the liability, is the total balance of cards not voided.
"""

import datetime
import itertools
import re
import secrets
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from .methods import OWNER_ONLY_METHODS, PaymentMethod
from .models import GiftCard, GiftCardSale, Payment, Refund, StripeCharge
from .payments import BY_HAND, CODE_ALPHABET, ZERO, PaymentError, dollars, end_waits, money, owner_only_allowed, pay_link

PREFIX = "DD"
GROUPS = 2
GROUP_LENGTH = 4
# The smallest and largest card the sell screen takes.
SMALLEST = Decimal("5.00")
LARGEST = Decimal("2000.00")
# A gift card is sold for money: not a trade, which has no account to
# post to, and not another gift card.
SALE_METHODS = [method for method in BY_HAND if method != PaymentMethod.TRADE]
# How a voided card's balance can go back to the buyer.
GIVEN_BACK_METHODS = [PaymentMethod.CARD, *SALE_METHODS]
# How far back the sell screen lists unmatched Stripe payments.
RECENT_DAYS = 2

NOT_CODE = re.compile(r"[^0-9A-Z]")


# Codes ------------------------------------------------------------------------


def new_code():
    """"DD-7KQ4-M9XP": two groups of four random characters. 30**8 is
    about 6.6e11 codes."""
    groups = ["".join(secrets.choice(CODE_ALPHABET) for _ in range(GROUP_LENGTH)) for _ in range(GROUPS)]
    return "-".join([PREFIX, *groups])


def normalize(typed):
    """The code as stored, however it was typed, or "" when it can't be one:
    " dd 7kq4 m9xp " and "7KQ4M9XP" are both "DD-7KQ4-M9XP"."""
    text = NOT_CODE.sub("", (typed or "").upper())
    length = GROUPS * GROUP_LENGTH
    if len(text) == length + len(PREFIX) and text.startswith(PREFIX):
        text = text[len(PREFIX):]
    if len(text) != length:
        return ""
    return "-".join([PREFIX, *(text[i:i + GROUP_LENGTH] for i in range(0, length, GROUP_LENGTH))])


def find(typed):
    """The card for a typed code, or None. A wrong code says nothing about
    which cards exist."""
    code = normalize(typed)
    if not code:
        return None
    return GiftCard.objects.select_related("buyer", "recipient").filter(code=code).first()


# Selling ------------------------------------------------------------------------


def buyer_for(*, customer=None, first_name="", last_name="", mobile=""):
    """The buyer: the customer given, or the one on record with that mobile
    number, or a new customer, which takes a first name and a number. With
    less there is no record to make: (None, False), and the sale keeps what
    was typed (decision 0200). Returns (customer, made)."""
    from customers.matching import find_match
    from customers.models import Customer

    if customer is not None:
        return customer, False
    first_name, last_name = first_name.strip(), last_name.strip()
    if not mobile:
        return None, False
    found, _ = find_match(mobile, first_name=first_name, last_name=last_name)
    if found is not None:
        return found, False
    if not first_name:
        return None, False
    made = Customer.objects.create(first_name=first_name[:100], last_name=last_name[:100], mobile=mobile,
                                   source="Bought a gift card")
    return made, True


def sale_charges(now=None):
    """Unmatched Stripe payments from the last RECENT_DAYS days, newest
    first: a Tap to Pay sale picks one."""
    from .payments import open_charges

    now = now or timezone.now()
    return open_charges().filter(paid_at__gte=now - datetime.timedelta(days=RECENT_DAYS)).order_by("-paid_at")


@dataclass
class Work:
    """What a Full service card is sold for, priced (price_work)."""

    job: object
    # The price with no promotion, before tax.
    regular: Decimal
    tax: Decimal
    tax_rate: Decimal
    # The promotion chips (promotions.offers.Row).
    row: object

    @property
    def before_tax(self):
        return self.job.total_before_tax

    @property
    def total(self):
        return self.before_tax + self.tax

    @property
    def rows(self):
        """[{"name", "regular", "sale_name", "sale"}] for each service and
        add-on, the regular price and, with a promotion, its sale price, as
        the booking page shows them. sale is None without one."""
        found = [{"name": unit.service.name, "regular": unit.amount, "sale_name": "", "sale": None, "service": unit.service,
                  "condition": next((line.description for line in self.job.lines if line.kind == line_kinds().CONDITION
                                     and line.service == unit.service), "")} for unit in self.job.units]
        free = list(found)
        for line in self.job.lines:
            if line.promotion is None:
                continue
            taken = taken_from(line, free)
            free = [row for row in free if row not in taken]
            left = -line.amount
            for number, row in enumerate(taken, 1):
                off = min(row["regular"], left if line.promotion.kind == line.promotion.Kind.AMOUNT_OFF or number == len(taken)
                          else line.promotion.discount_on(row["regular"]))
                left -= off
                if off:
                    row["sale_name"], row["sale"] = line.promotion.name, row["regular"] - off
        return found


def line_kinds():
    from pricebook.models import PricedLine

    return PricedLine.Kind


def taken_from(line, rows):
    """The rows a promotion's line came off: the most of them that give
    exactly its amount."""
    covered = [row for row in rows if line.promotion.covers([row["service"].pk])]
    for size in range(len(covered), 0, -1):
        for chosen in itertools.combinations(covered, size):
            if line.promotion.discount_on(sum((row["regular"] for row in chosen), ZERO)) == -line.amount:
                return list(chosen)
    return covered


def price_work(service, vehicle_class, size_variant=None, condition_level=None, add_ons=(), sent="", sent_auto=""):
    """The work's price today, with the promotion chip sent or the promotion
    that picks itself, among those that include gift cards, and the sales tax
    at the highest rate on file. Never a customer's own pricing. Raises
    PricingError, as for work with no set price."""
    from pricebook.pricing import price_job, promotion_row
    from promotions import offers

    from .tax import highest_rate, tax_at

    add_ons = list(add_ons)
    running = offers.covering(offers.active_at(applies_to=offers.GIFT_CARDS), [service, *add_ons])

    def priced(promotions):
        return price_job(service, vehicle_class, size_variant=size_variant, condition_level=condition_level, add_ons=add_ons,
                         promotions=promotions)

    plain = priced([])
    row = promotion_row(plain.units, [], running, sent, sent_auto)
    job = priced(row.promotions) if row.promotions else plain
    rate = highest_rate()
    if rate is None:
        raise PaymentError("No sales tax rate is on file for the service area.")
    return Work(job, plain.total_before_tax, tax_at(rate, job.total_before_tax), rate.combined_rate, row)


def start_sale(*, buyer=None, typed_buyer=("", "", ""), amount=None, work=None, vehicle_words="", user=None, recipient_name="", notes="",
               channel="", channel_other=""):
    """A sale to be paid for: Cash value with an amount, or Full service with
    priced work. The price stays the one it is made at. Without a customer,
    typed_buyer is what is known: (first name, last name, number)."""
    if (amount is None) == (work is None):
        raise PaymentError("Pick the type of sale.")
    if work is None:
        amount = money(amount)
        if amount < SMALLEST or amount > LARGEST:
            raise PaymentError(f"A gift card is from {dollars(SMALLEST)} to {dollars(LARGEST)}.")
        fields = {"amount": amount}
    else:
        job = work.job
        if work.total <= 0:
            raise PaymentError("This work comes to nothing, so there is no card to sell.")
        fields = {
            "amount": work.total, "kind": GiftCard.Kind.FULL_SERVICE, "service": job.service, "vehicle_class": job.vehicle_class,
            "size_variant": job.size_variant, "condition_level": job.condition_level, "vehicle_words": vehicle_words.strip()[:200],
            "price_lines": [{"kind": line.kind, "description": line.description, "amount": str(line.amount)} for line in job.lines],
            "before_tax": work.before_tax, "sales_tax": work.tax, "tax_rate": work.tax_rate,
        }
    fields.update(channel=channel, channel_other=channel_other.strip()[:100] if channel == GiftCard.Channel.OTHER else "")
    if buyer is None:
        first_name, last_name, phone = typed_buyer
        fields.update(buyer_first_name=first_name.strip()[:100], buyer_last_name=last_name.strip()[:100], buyer_phone=phone)
    with transaction.atomic():
        sale = GiftCardSale.objects.create(buyer=buyer, recipient_name=recipient_name.strip()[:150], notes=notes.strip(),
                                           created_by=user, **fields)
        if work is not None:
            sale.add_ons.set(work.job.add_ons)
            sale.promotions.set({line.promotion for line in work.job.lines if line.promotion is not None})
        # Its pay link shows on the payment screen, to send by hand.
        pay_link(sale)
    return sale


def pay_sale(sale, *, method=None, charge=None, received=None, user=None, reference="", paid_at=None):
    """Take a sale's whole amount, by a method recorded by hand or a Stripe
    payment (charge), and make the gift card and its code, in one
    transaction. received is what was given by hand, the amount by default;
    anything over the amount, by hand or by card, is the tip. Returns the
    GiftCard."""
    if (method is None) == (charge is None):
        raise PaymentError("Say how the buyer paid.")
    if method is not None:
        if method not in SALE_METHODS:
            raise PaymentError("Gift cards are sold for money, not by trade or another card.")
        if method in OWNER_ONLY_METHODS and user is not None and not owner_only_allowed(user):
            raise PaymentError("Only the owner takes a check.")
    with transaction.atomic():
        sale = GiftCardSale.objects.select_for_update(of=("self",)).select_related("buyer").filter(pk=sale.pk).first()
        if sale is None:
            raise PaymentError("That sale was deleted.")
        if sale.is_paid:
            raise PaymentError("This gift card is already paid for.")
        if charge is not None:
            charge = StripeCharge.objects.select_for_update().get(pk=charge.pk)
            if not charge.is_open:
                raise PaymentError("That Stripe payment is already used or set aside.")
            paid = charge.amount
            fields = {"sale_method": charge.method, "sale_reference": charge.charge_id, "sold_at": paid_at or charge.paid_at,
                      "processor_fee": charge.fee, "net_amount": charge.net}
        else:
            paid = money(received) if received is not None else sale.amount
            fields = {"sale_method": method, "sale_reference": reference.strip()[:200], "sold_at": paid_at or timezone.now()}
        if paid < sale.amount:
            raise PaymentError(f"{dollars(paid)} is less than the card's {dollars(sale.amount)}. A gift card is paid for all at once.")
        fields["sale_tip"] = paid - sale.amount
        for _ in range(5):
            code = new_code()
            if not GiftCard.objects.filter(code=code).exists():
                break
        else:
            raise PaymentError("Couldn't make a gift card code. Try again.")
        card = GiftCard(code=code, amount=sale.amount, buyer=sale.buyer, recipient_name=sale.recipient_name,
                        sold_by=user or sale.created_by, notes=sale.notes, **fields,
                        **{name: getattr(sale, name) for name in GiftCard.WORK_FIELDS})
        card._change_reason = "Sold"
        card.save()
        card.add_ons.set(sale.add_ons.all())
        card.promotions.set(sale.promotions.all())
        sale.gift_card = card
        sale.save(update_fields=["gift_card"])
        if charge is not None:
            charge.gift_card = card
            charge.save(update_fields=["gift_card"])
        end_waits(sale)
    return card


@transaction.atomic
def sell(*, amount, buyer, method=None, charge=None, user=None, recipient_name="", reference="", notes="", sold_at=None):
    """Sell a Cash value card already paid for, at once. Returns the GiftCard."""
    sale = start_sale(buyer=buyer, amount=amount or 0, user=user, recipient_name=recipient_name, notes=notes)
    return pay_sale(sale, method=method, charge=charge, user=user, reference=reference, paid_at=sold_at)


def received_words(sale, received):
    """"$50.00 for the card, $10.00 tip", as an amount is typed."""
    if received < sale.amount:
        return f"{dollars(sale.amount - received)} short of the card's {dollars(sale.amount)}"
    tip = received - sale.amount
    return f"{dollars(sale.amount)} for the card" + (f", {dollars(tip)} tip" if tip else "")


def unpaid_sales():
    """The sales nobody has paid for yet, newest first."""
    return GiftCardSale.objects.filter(gift_card__isnull=True).select_related("buyer", "service", "vehicle_class", "size_variant")


def delete_sale(sale):
    """Delete an unpaid sale, and with it its pay link and its wait. A
    payment made on Stripe's page meanwhile is listed unmatched."""
    from messaging import outbox

    with transaction.atomic():
        sale = GiftCardSale.objects.select_for_update().filter(pk=sale.pk).first()
        if sale is None:
            return
        if sale.is_paid:
            raise PaymentError("This gift card is already paid for.")
        outbox.stop_for_sale(sale, "The gift card sale was deleted.")
        sale.delete()


# Using one on a job ---------------------------------------------------------------


# How a Full service card that doesn't match a job is used: as dollars, or
# "Cover it anyway".
DOLLARS, ANYWAY = "dollars", "anyway"


class DoesNotMatch(PaymentError):
    """A Full service card whose work isn't the job's, and nobody has said
    how to use it."""


def is_whole(card):
    """Whether a Full service card can still pay for its work: nothing on
    it was ever used, or all of it was put back."""
    return card.is_full_service and not card.is_voided and card.balance == card.amount


@dataclass
class Fit:
    """What a Full service card covers beside what a job is, for a screen to
    show before the card is used."""

    matches: bool
    # The job's service, vehicle type, condition and add-ons, in words.
    service: str
    vehicle_type: str
    condition_level: int
    add_ons: list
    # The card's add-ons the job doesn't have.
    not_on_job: list


def fit(job, card):
    from appointments.repricing import booked_lines

    from . import covers

    lines = booked_lines(job)
    main = covers.main_of(lines)
    added = [line for line in lines if line.kind == line.Kind.ADD_ON]
    has = {line.service_id for line in added}
    vehicle = ""
    if main is not None:
        vehicle = ", ".join(part for part in (main.vehicle_class_name, main.size_variant_label) if part)
    return Fit(covers.matches(main, card), main.description if main else "", vehicle, main.condition_level if main else None,
               [line.description for line in added], [add_on.name for add_on in card.add_ons.all() if add_on.pk not in has])


def use(job, code, *, how="", amount=None, user=None, reason="", paid_at=None):
    """Pay for a job with a gift card, by its code or the GiftCard: check it,
    price what it covers and record the payment, all in one transaction. It
    depends on no screen, so online booking can call it (decision 0199).

    A whole Full service card that matches the job pays for its work in
    full. One that doesn't match raises DoesNotMatch until how says DOLLARS,
    or ANYWAY from a manager with a reason. Every other card is dollars, up
    to amount. Raises PaymentError, and changes nothing. Returns the Payment."""
    card = code if isinstance(code, GiftCard) else find(code)
    if card is None:
        raise PaymentError("No gift card has that code. Check it letter by letter.")
    with transaction.atomic():
        card = GiftCard.objects.select_for_update().get(pk=card.pk)
        if not is_whole(card):
            return redeem(job, card, amount, user=user, paid_at=paid_at)
        from appointments.models import Appointment

        job = Appointment.objects.select_for_update(of=("self",)).select_related("service_address", "quote", "customer").get(pk=job.pk)
        matching = fit(job, card).matches
        if not matching and how == DOLLARS:
            return redeem(job, card, amount, user=user, paid_at=paid_at)
        if not matching:
            if how != ANYWAY:
                raise DoesNotMatch("This card was sold for other work. Pick how to use it.")
            check_anyway(user, reason)
        return cover(job, card, user=user, reason="" if matching else reason.strip()[:300], paid_at=paid_at)


def preview(job, card):
    """(what the job still owes once the card covers it, "") or (None, why it
    can't): use() tried and undone, so nothing is saved."""
    from . import payments

    try:
        with transaction.atomic():
            locked = type(job).objects.select_for_update(of=("self",)).select_related("service_address", "quote", "customer").get(pk=job.pk)
            cover(locked, card)
            left = payments.balance(locked)
            transaction.set_rollback(True)
    except PaymentError as error:
        return None, str(error)
    return left, ""


def check_anyway(user, reason):
    from staff.authorization import user_is_manager

    if user is None or not user_is_manager(user):
        raise PaymentError("Only a manager covers other work with this card.")
    if not (reason or "").strip():
        raise PaymentError("Give the reason for covering it anyway.")


def cover(job, card, *, user=None, reason="", paid_at=None):
    """The card pays for the job's covered lines. Only from use(), which
    holds the locks."""
    from appointments import repricing
    from appointments.models import Appointment

    from . import covers, payments

    if job.status == Appointment.Status.CANCELED:
        raise PaymentError("The job is canceled.")
    if payments.balance(job) <= 0:
        raise PaymentError("Nothing is owed on this job.")
    if covers.active_cover(job) is not None:
        raise PaymentError("A gift card already covers this job.")
    if covers.main_of(repricing.booked_lines(job)) is None:
        raise PaymentError("This job has no service for the card to cover. Use its dollar value.")
    if not covers.rate_known(job):
        raise PaymentError("This job's address has no sales tax rate on file. Verify the address first.")
    before = payments.money(job.total_before_tax)
    made = covers.start(job, card, user=user, paid_at=paid_at, reason=reason)
    earlier = [payment for payment in payments.counted(job).order_by("paid_at", "pk") if payment.pk != made.payment_id]
    total = payments.bill(job).total
    left = total - sum((toward for _, toward, _ in payments.splits(earlier, total)), ZERO)
    if left < card.amount:
        raise PaymentError(f"After the earlier payments, {dollars(max(left, ZERO))} is left to pay, less than the card's {dollars(card.amount)}. "
                           "Nothing was changed.")
    words = "Gift card covers it anyway" if reason else "Gift card covers it"
    job._change_reason = repricing.said([words], (before, None), (payments.money(job.total_before_tax), None), reason)
    job.save()
    payments.resplit(job, words, user)
    payments.settle(job)
    return made.payment


# As dollars ---------------------------------------------------------------------


def redeem(job, card, amount=None, *, user=None, paid_at=None):
    """Pay up to the card's balance and the job's balance with the card, or
    amount when less. The rest of the bill is paid another way. Returns the
    Payment."""
    from . import payments

    with transaction.atomic():
        card = GiftCard.objects.select_for_update().get(pk=card.pk)
        if card.is_voided:
            raise PaymentError(f"Gift card {card.code} is voided. Nothing on it can be used.")
        left = card.balance
        if left <= 0:
            raise PaymentError(f"Gift card {card.code} is used up. Take the rest another way.")
        owed = payments.balance(job)
        if owed <= 0:
            raise PaymentError("Nothing is owed on this job.")
        most = min(left, owed)
        amount = most if amount in (None, "") else money(amount)
        if amount <= 0:
            raise PaymentError("Enter the amount to take from the card.")
        if amount > most:
            raise PaymentError(f"The most the card can pay here is {dollars(most)}.")
        return payments.record(job, PaymentMethod.GIFT_CARD, amount, user=user, paid_at=paid_at, reference=card.code,
                               gift_card=card)


# Voiding ------------------------------------------------------------------------


def void(card, user, reason, *, given_back_method="", given_back_reference="", now=None):
    """End a card, by a manager with a reason, recording the balance it
    released and how that went back to the buyer, if it did."""
    from staff.authorization import user_is_manager

    if not user_is_manager(user):
        raise PaymentError("Only a manager voids a gift card.")
    if not (reason or "").strip():
        raise PaymentError("Give the reason for the void.")
    if given_back_method and given_back_method not in GIVEN_BACK_METHODS:
        raise PaymentError("Pick how the balance went back, or say it wasn't given back.")
    with transaction.atomic():
        card = GiftCard.objects.select_for_update().get(pk=card.pk)
        if card.is_voided:
            raise PaymentError(f"Gift card {card.code} is already voided.")
        left = card.balance
        if left <= 0:
            raise PaymentError(f"Gift card {card.code} is used up: there is nothing to void.")
        card.voided_at, card.voided_by, card.void_reason = now or timezone.now(), user, reason.strip()
        card.void_balance = left
        card.void_given_back_method = given_back_method or ""
        card.void_given_back_reference = (given_back_reference or "").strip()[:200] if given_back_method else ""
        card._change_reason = "Voided"
        card.save()
    return card


# History and totals -------------------------------------------------------------


@dataclass
class Entry:
    """One line of a card's history, oldest first, with the balance after it."""
    at: object
    kind: str
    text: str
    change: Decimal
    after: Decimal
    payment: object = None


def history(card):
    """The sale, each use, each refund back onto the card and the void."""
    sold = f"Sold for {dollars(card.amount)} by {card.get_sale_method_display()}"
    if card.sale_tip:
        sold += f", with a {dollars(card.sale_tip)} tip"
    events = [(card.sold_at, 0, "sold", sold, card.amount, None)]
    for payment in card.payments.select_related("appointment__customer").order_by("paid_at"):
        job = payment.appointment
        events.append((payment.paid_at, 1, "used", f"Used on {job.customer}'s job, {timezone.localtime(job.scheduled_start):%b %-d, %Y}",
                       -payment.amount, payment))
        for refund in payment.refunds.order_by("refunded_at"):
            events.append((refund.refunded_at, 2, "refund", f"Refund put back on the card: {refund.reason}", refund.amount, payment))
    if card.voided_at:
        events.append((card.voided_at, 3, "void", f"Voided: {card.void_reason}", -card.void_balance, None))
    entries, running = [], ZERO
    for at, _, kind, text, change, payment in sorted(events, key=lambda row: (row[0], row[1])):
        running += change
        entries.append(Entry(at, kind, text, change, running, payment))
    return entries


@dataclass
class Totals:
    sold: Decimal
    used: Decimal
    voided: Decimal
    outstanding: Decimal
    open_cards: int


def totals():
    """Every card's sale, use and void in dollars; outstanding, the
    liability, is what the cards not voided have left."""
    sold = GiftCard.objects.aggregate(total=Sum("amount"))["total"] or ZERO
    spent = Payment.objects.filter(gift_card__isnull=False).aggregate(total=Sum("amount"))["total"] or ZERO
    returned = Refund.objects.filter(payment__gift_card__isnull=False).aggregate(total=Sum("amount"))["total"] or ZERO
    voided = GiftCard.objects.aggregate(total=Sum("void_balance"))["total"] or ZERO
    used = spent - returned
    open_cards = sum(1 for card in GiftCard.objects.filter(voided_at__isnull=True) if card.balance > 0)
    return Totals(sold, used, voided, sold - used - voided, open_cards)


def cards(state=""):
    """Cards for the list: "open" with a balance, "used" up, "voided", or all."""
    found = GiftCard.objects.select_related("buyer", "recipient").order_by("-sold_at")
    if state == "voided":
        return list(found.filter(voided_at__isnull=False))
    found = list(found.filter(voided_at__isnull=True)) if state in ("open", "used") else list(found)
    if state == "open":
        return [card for card in found if card.balance > 0]
    if state == "used":
        return [card for card in found if card.balance <= 0]
    return found


def for_customer(customer):
    return GiftCard.objects.filter(Q(buyer=customer) | Q(recipient=customer)).order_by("-sold_at")
