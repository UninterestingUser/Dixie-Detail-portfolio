"""Selling, redeeming and voiding gift cards (decisions 0054 and 0146).

- A card is sold as a dollar balance, sales tax included and none charged
  at the sale. The buyer is an existing customer, or a name and a mobile
  number: a number already on record is that customer, quietly, and any
  other becomes a new customer, with no text consent. The recipient is
  optional, a name only, and is never texted.
- The sale is paid by one of the payment screen's methods by hand (Check
  for the owner only; never a trade or another gift card) or by a Tap to
  Pay payment picked from the unmatched Stripe payments, of exactly the
  card's amount, which brings Stripe's fee and net.
- The code reads like DD-7KQ4-M9XP: eight random characters with no 0, O,
  1, I, L or U, so it can be read aloud or copied by hand. A code is found
  however it is typed: lower case, spaces, dashes, with or without "DD".
- Redeeming takes up to the card's balance and up to the job's balance;
  the rest is paid another way. A card can span several jobs. A refund of
  a gift-card payment goes back onto the card.
- A void is a manager's only, with a reason. It records the balance it
  released and how that went back to the buyer, if it did, and ends the
  card; how it posts in GnuCash is settled in Phase 6.
- Outstanding, the liability, is the total balance of cards not voided.
"""

import datetime
import re
import secrets
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from .methods import OWNER_ONLY_METHODS, PaymentMethod
from .models import GiftCard, Payment, Refund, StripeCharge
from .payments import BY_HAND, CODE_ALPHABET, ZERO, PaymentError, dollars, money, owner_only_allowed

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
    number, or a new customer. Returns (customer, made)."""
    from customers.matching import find_match
    from customers.models import Customer

    if customer is not None:
        return customer, False
    first_name, last_name = first_name.strip(), last_name.strip()
    if not first_name or not mobile:
        raise PaymentError("Give the buyer's first name and mobile number, or pick a customer.")
    found, _ = find_match(mobile, first_name=first_name, last_name=last_name)
    if found is not None:
        return found, False
    made = Customer.objects.create(first_name=first_name[:100], last_name=last_name[:100], mobile=mobile,
                                   source="Bought a gift card")
    return made, True


def sale_charges(now=None):
    """Unmatched Stripe payments from the last RECENT_DAYS days, newest
    first: a Tap to Pay sale picks one."""
    from .payments import open_charges

    now = now or timezone.now()
    return open_charges().filter(paid_at__gte=now - datetime.timedelta(days=RECENT_DAYS)).order_by("-paid_at")


def sell(*, amount, buyer, method=None, charge=None, user=None, recipient_name="", reference="", notes="", sold_at=None):
    """Sell a card: by a method recorded by hand, or by a Stripe payment
    (charge) of exactly the amount. Returns the GiftCard."""
    amount = money(amount or 0)
    if amount < SMALLEST or amount > LARGEST:
        raise PaymentError(f"A gift card is from {dollars(SMALLEST)} to {dollars(LARGEST)}.")
    if (method is None) == (charge is None):
        raise PaymentError("Say how the buyer paid.")
    if method is not None:
        if method not in SALE_METHODS:
            raise PaymentError("A gift card is sold for money: not a trade, a card payment by hand or another gift card.")
        if method in OWNER_ONLY_METHODS and user is not None and not owner_only_allowed(user):
            raise PaymentError("Only the owner takes a check.")
    with transaction.atomic():
        fields = {}
        if charge is not None:
            charge = StripeCharge.objects.select_for_update().get(pk=charge.pk)
            if not charge.is_open:
                raise PaymentError("That Stripe payment is already on a job or a gift card, or set aside.")
            if charge.amount != amount:
                raise PaymentError(f"That Stripe payment is {dollars(charge.amount)}, and the card is {dollars(amount)}. "
                                   "A gift card takes no tip: make the card the same amount.")
            fields = {"sale_method": charge.method, "sale_reference": charge.charge_id, "sold_at": sold_at or charge.paid_at,
                      "processor_fee": charge.fee, "net_amount": charge.net}
        else:
            fields = {"sale_method": method, "sale_reference": reference.strip()[:200], "sold_at": sold_at or timezone.now()}
        for _ in range(5):
            code = new_code()
            if not GiftCard.objects.filter(code=code).exists():
                break
        else:
            raise PaymentError("Couldn't make a gift card code. Try again.")
        card = GiftCard(code=code, amount=amount, buyer=buyer, recipient_name=recipient_name.strip()[:150],
                        sold_by=user, notes=notes.strip(), **fields)
        card._change_reason = "Sold"
        card.save()
        if charge is not None:
            charge.gift_card = card
            charge.save(update_fields=["gift_card"])
    return card


# Redeeming ----------------------------------------------------------------------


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
