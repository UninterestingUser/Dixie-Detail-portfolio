"""Stripe's webhook (decision 0144), at /api/public/v1/webhooks/stripe in
the public service. Each event is verified (billing.stripe.verify) and
handled once, by its ID (StripeEvent), in one transaction with what it
records: a repeat is answered without doing anything, and one that fails
part way is undone, answered 500 and sent again by Stripe.

- checkout.session.completed (and .async_payment_succeeded): a pay link's
  Checkout session was paid. Its PaymentIntent is read for the charge, the
  method Stripe reports, the fee and the net, and the payment is recorded
  on the job by itself; a session not from a pay link is listed unmatched.
- charge.succeeded, card-present only (Tap to Pay in Stripe's app): an
  unmatched Stripe payment, offered to a job waiting for it (decision 0145).
  Other charges come through their Checkout session.
- charge.updated: fills in a fee Stripe hadn't settled yet.
- refund.created and refund.updated, once succeeded: a refund on its
  payment. One of a gift card's Tap to Pay sale is kept on the charge and
  shown on the card, for a manager to void it (decision 0146).
"""

import logging

from django.conf import settings
from django.db import IntegrityError, transaction

from . import payments, stripe
from .methods import PaymentMethod
from .models import GiftCard, PayLink, Payment, StripeCharge, StripeEvent

log = logging.getLogger(__name__)

CHECKOUT = ("checkout.session.completed", "checkout.session.async_payment_succeeded")
CARD_PRESENT = ("card_present", "interac_present")


def handle(event):
    """Handle one verified event once. Returns what was done, in a few words."""
    event_id, kind = str(event.get("id", ""))[:100], str(event.get("type", ""))[:60]
    if not event_id.startswith("evt_"):
        raise ValueError("not an event")
    obj = (event.get("data") or {}).get("object") or {}
    try:
        with transaction.atomic():
            StripeEvent.objects.create(event_id=event_id, event_type=kind)
            return act(kind, obj)
    except IntegrityError:
        if StripeEvent.objects.filter(event_id=event_id).exists():
            return "already handled"
        raise


def act(kind, obj):
    if kind in CHECKOUT:
        return checkout_paid(obj)
    if kind == "charge.succeeded":
        return charge_succeeded(obj)
    if kind == "charge.updated":
        return charge_updated(obj)
    if kind in ("refund.created", "refund.updated"):
        return refunded(obj)
    return "ignored"


# Charges ----------------------------------------------------------------------


def method_of(charge):
    details = charge.get("payment_method_details") or {}
    if details.get("type") == "cashapp":
        return PaymentMethod.CASH_APP_PAY, ""
    card = details.get("card") or details.get("card_present") or {}
    wallet = (card.get("wallet") or {}).get("type", "")
    return PaymentMethod.CARD, {"apple_pay": "Apple Pay", "google_pay": "Google Pay", "link": "Link"}.get(wallet, wallet)


def card_label(charge):
    details = charge.get("payment_method_details") or {}
    card = details.get("card") or details.get("card_present") or {}
    if card.get("last4"):
        return f"{str(card.get('brand', 'card')).title()} ending {card['last4']}"[:40]
    return "Cash App Pay" if details.get("type") == "cashapp" else ""


def fee_and_net(charge):
    """(fee, net, balance transaction ID) from a charge, reading its balance
    transaction when only its ID is given. (None, None, id) when Stripe
    hasn't settled it yet."""
    transaction_ = charge.get("balance_transaction")
    if not transaction_:
        return None, None, ""
    if isinstance(transaction_, str):
        transaction_ = stripe.balance_transaction(transaction_)
    return stripe.dollars(transaction_.get("fee")), stripe.dollars(transaction_.get("net")), str(transaction_.get("id", ""))[:100]


def stored_charge(charge, kind, **extra):
    """The StripeCharge for a Stripe charge, made the first time."""
    found = StripeCharge.objects.filter(charge_id=charge["id"]).first()
    if found:
        return found, False
    fee, net, transaction_id = fee_and_net(charge)
    method, wallet = method_of(charge)
    return StripeCharge.objects.create(
        charge_id=str(charge["id"])[:100], payment_intent_id=str(charge.get("payment_intent") or "")[:100], kind=kind,
        amount=stripe.dollars(charge.get("amount_captured") or charge.get("amount")), fee=fee, net=net,
        balance_transaction_id=transaction_id, method=method, wallet=wallet, card_label=card_label(charge),
        paid_at=stripe.moment(charge["created"]), before_launch=not settings.PAYMENTS_LIVE, **extra,
    ), True


def checkout_paid(session):
    from messaging.models import Message

    if session.get("payment_status") != "paid" or not session.get("payment_intent"):
        return "not paid yet"
    intent = stripe.payment_intent(session["payment_intent"])
    charge = intent.get("latest_charge")
    if not isinstance(charge, dict):
        raise stripe.StripeError(None, "no charge on the PaymentIntent")
    link = PayLink.objects.filter(code=str((session.get("metadata") or {}).get("pay_code", ""))).select_related("appointment").first()
    stored, _ = stored_charge(charge, StripeCharge.Kind.LINK if link else StripeCharge.Kind.OTHER,
                              checkout_session_id=str(session.get("id", ""))[:100])
    if link is None:
        return "listed unmatched: not from a pay link"
    if stored.payment_id:
        return "already recorded"
    try:
        payments.record_charge_on(link.appointment, stored, trigger=Message.Trigger.CUSTOMER)
    except payments.PaymentError as error:
        log.warning("Pay link payment %s left unmatched: %s", stored.charge_id, error)
        return "listed unmatched"
    return "recorded on its job"


def charge_succeeded(charge):
    details = charge.get("payment_method_details") or {}
    if details.get("type") not in CARD_PRESENT:
        return "ignored: not card-present"
    stored, made = stored_charge(charge, StripeCharge.Kind.CARD_PRESENT)
    if not made:
        return "already listed"
    if settings.PAYMENTS_LIVE:
        notify_waits(stored)
    return "listed unmatched"


def notify_waits(charge):
    """A push to whoever is waiting for this Tap to Pay payment on a job:
    the customer's first name and service only on the lock screen."""
    from django.utils import timezone

    from messaging.templates import service_name
    from notifications import notify
    from notifications.models import Pending

    for wait in payments.waits_for(charge):
        if wait.started_by is None:
            continue
        users = [user for user in notify.recipients(Pending.Category.PAYMENT) if user.pk == wait.started_by_id]
        job = wait.appointment
        notify.queue(Pending.Category.PAYMENT, timezone.now(), title="Card payment to match",
                     body=", ".join(part for part in (job.customer.first_name, service_name(job)) if part),
                     url=payments.payment_screen(job), key=f"card:{charge.pk}:{job.pk}", users=users)


def charge_updated(charge):
    stored = StripeCharge.objects.filter(charge_id=str(charge.get("id", ""))).first()
    if stored is None or stored.fee is not None:
        return "nothing to update"
    fee, net, transaction_id = fee_and_net(charge)
    if fee is None:
        return "fee not settled yet"
    stored.fee, stored.net, stored.balance_transaction_id = fee, net, transaction_id
    stored.save(update_fields=["fee", "net", "balance_transaction_id"])
    if stored.payment_id:
        Payment.objects.filter(pk=stored.payment_id).update(processor_fee=fee, net_amount=net)
    if stored.gift_card_id:
        GiftCard.objects.filter(pk=stored.gift_card_id).update(processor_fee=fee, net_amount=net)
    return "fee recorded"


# Refunds --------------------------------------------------------------------


REASONS = {"duplicate": "Duplicate", "fraudulent": "Fraudulent", "requested_by_customer": "Requested by the customer"}


def refunded(refund):
    if refund.get("status") != "succeeded":
        return "not succeeded yet"
    stored = StripeCharge.objects.filter(charge_id=str(refund.get("charge", ""))).select_related("payment").first()
    if stored is None:
        return "ignored: a charge from before this system"
    reason = "Refunded in Stripe" + (f": {REASONS.get(refund.get('reason'), refund.get('reason'))}" if refund.get("reason") else "")
    done = payments.refund_from_stripe(stored, str(refund["id"])[:100], stripe.dollars(refund.get("amount")),
                                       stripe.moment(refund.get("created")), reason)
    if done:
        return "refund recorded"
    if stored.gift_card_id:
        return "refund kept on the gift card's sale"
    return "refund kept until the payment is matched" if stored.payment_id is None else "already recorded"
