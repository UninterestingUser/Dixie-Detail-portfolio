"""Deleting test records (public-api.md): the customers marked test, made by
api_smoke_test or from a number in TEST_PHONE_NUMBERS, with their
appointments, quote requests with their photos and quotes, offline
requests, second vehicle requests, the quotes their jobs and requests were
priced from or that are for one of their addresses, vehicles, addresses and
consents; their texts, queued and sent;
the pushes about them; the payments on their jobs with refunds and Stripe
charges; the gift cards they bought, with the Stripe charge a card was sold
by; the gift card sales they never paid for, with their pay links; and the
change history of each. Real records are never touched: only a
record marked test, or one belonging to a test customer, is deleted. A
gift card a test customer bought that paid for a real customer's job is
kept, and so is its buyer. A test customer something else still refers to
is kept whole, with their vehicles and addresses, and the report says what
(decision 0187)."""

from dataclasses import dataclass, field
from functools import partial

from django.db import transaction
from django.db.models import ProtectedError, Q, RestrictedError
from django.urls import reverse

from appointments import booking
from appointments.models import Appointment
from customers.models import Address, Customer
from billing.models import GiftCard, GiftCardSale, Payment, Refund, StripeCharge
from messaging.models import Message
from notifications.models import Log, Pending
from vehicles.models import Vehicle

from . import photos
from pricebook.models import Quote

from .models import QuotePhoto, QuoteRequest, SecondVehicleRequest, TimeRequest


@dataclass
class Deleted:
    customers: int = 0
    appointments: int = 0
    quote_requests: int = 0
    photos: int = 0
    time_requests: int = 0
    second_vehicle_requests: int = 0
    quotes: int = 0
    texts: int = 0
    pushes: int = 0
    payments: int = 0
    refunds: int = 0
    stripe_charges: int = 0
    gift_cards: int = 0
    gift_card_sales: int = 0
    kept: list = field(default_factory=list)

    def __str__(self):
        text = (
            f"Deleted {self.customers} test customer(s), {self.appointments} appointment(s), "
            f"{self.quote_requests} quote request(s) with {self.photos} photo(s), {self.time_requests} offline request(s) "
            f"and {self.second_vehicle_requests} second vehicle request(s), with {self.quotes} quote(s); "
            f"{self.texts} text(s) and {self.pushes} push notification(s); {self.payments} payment(s) with "
            f"{self.refunds} refund(s) and {self.stripe_charges} Stripe charge(s); {self.gift_cards} gift card(s) "
            f"and {self.gift_card_sales} unpaid gift card sale(s)"
        )
        return text + "".join(f"\nKept: {reason}" for reason in self.kept)


def priced_from(customer_ids, appointments, requests, offline, second):
    """The quotes the test customers' jobs and requests were priced from,
    and every quote for one of their addresses: pricing a request again makes
    a new quote, and the request keeps only the newest."""
    ids = set(Appointment.history.filter(customer_id__in=customer_ids, quote__isnull=False).values_list("quote_id", flat=True))
    ids |= set(requests.filter(quote__isnull=False).values_list("quote_id", flat=True))
    ids |= set(offline.filter(quote__isnull=False).values_list("quote_id", flat=True))
    ids |= set(second.values_list("web_quote__quote_id", flat=True))
    return set(Quote.objects.filter(Q(pk__in=ids) | Q(service_address__customer_id__in=customer_ids)).values_list("pk", flat=True))


def pushes(appointment_ids, customer_ids):
    """Pushes queued or logged about test records: each marked "(test)" by
    notify.send, and any opening a test job's or customer's screen."""
    about = Q(title__endswith="(test)")
    for pk in appointment_ids:
        about |= Q(url__startswith=reverse("appointment", args=[pk]))
    for pk in customer_ids:
        about |= Q(url__startswith=reverse("customer", args=[pk]))
    return Pending.objects.filter(about), Log.objects.filter(about)


def money(ids, appointments):
    """The payments on the test customers' jobs with their refunds, the
    gift cards they bought, and the Stripe charges behind either. A card
    that paid for a job of a real customer is kept."""
    payments = Payment.objects.filter(appointment__in=appointments)
    used_elsewhere = Payment.objects.filter(gift_card__buyer_id__in=ids).exclude(appointment__customer_id__in=ids)
    cards = GiftCard.objects.filter(buyer_id__in=ids).exclude(pk__in=used_elsewhere.values("gift_card_id"))
    charges = StripeCharge.objects.filter(Q(payment__in=payments) | Q(gift_card__in=cards))
    return payments, Refund.objects.filter(payment__in=payments), charges, cards


def delete_customer(customer):
    """Delete a customer with their vehicles, addresses and change history.
    When something still refers to any of it, keep all of it and return what
    does, by its kind and number only."""
    pk, blockers = customer.pk, set()
    with transaction.atomic():
        for records in (Vehicle.objects.filter(customer_id=pk), Address.objects.filter(customer_id=pk), Customer.objects.filter(pk=pk)):
            try:
                records.delete()
            except ProtectedError as error:
                found = error.protected_objects
            except RestrictedError as error:
                found = error.restricted_objects
            else:
                continue
            # A vehicle or address of their own that couldn't go isn't the reason.
            blockers |= {(record._meta.verbose_name, record.pk) for record in found if not isinstance(record, (Vehicle, Address))}
        if blockers:
            transaction.set_rollback(True)
        else:
            Vehicle.history.filter(customer_id=pk).delete()
            Address.history.filter(customer_id=pk).delete()
            Customer.history.filter(id=pk).delete()
    return [f"{name} {number}" for name, number in sorted(blockers)]


@transaction.atomic
def delete(customers=None, dry_run=False):
    """Delete the test customers given (every test customer by default) and
    everything of theirs. With dry_run, do the same and undo it, so the
    counts and what would be kept are what the real run gives."""
    customers = list(customers if customers is not None else Customer.objects.filter(is_test=True))
    customers = [customer for customer in customers if customer.is_test]
    ids = [customer.pk for customer in customers]
    deleted = Deleted()
    appointments = Appointment.objects.filter(customer_id__in=ids)
    requests = QuoteRequest.objects.filter(customer_id__in=ids)
    offline = TimeRequest.objects.filter(customer_id__in=ids)
    second = SecondVehicleRequest.objects.filter(customer_id__in=ids)
    quote_ids = priced_from(ids, appointments, requests, offline, second)
    texts = Message.objects.filter(Q(customer_id__in=ids) | Q(appointment__in=appointments))
    queued, logged = pushes(list(appointments.values_list("pk", flat=True)), ids)
    payments, refunds, charges, cards = money(ids, appointments)
    quotes_before = len(quote_ids)
    # Texts and pushes first: a queued one is never sent.
    deleted.texts = texts.delete()[1].get(Message._meta.label, 0)
    deleted.pushes = queued.delete()[0] + logged.delete()[0]
    # Then the money, which a job with a payment can't be removed without.
    card_ids = list(cards.values_list("pk", flat=True))
    deleted.stripe_charges = charges.delete()[1].get(StripeCharge._meta.label, 0)
    deleted.refunds = refunds.delete()[0]
    deleted.payments = payments.delete()[1].get(Payment._meta.label, 0)
    deleted.gift_card_sales = GiftCardSale.objects.filter(buyer_id__in=ids, gift_card__isnull=True).delete()[1].get(GiftCardSale._meta.label, 0)
    # Jobs next: removing one keeps any quote a request still refers to.
    for appointment in list(appointments):
        try:
            deleted.appointments += booking.remove(appointment)
        except booking.BookingError as error:
            deleted.kept.append(f"appointment {appointment.pk}: {error}")
    # Then the requests, which free their quotes; then the quotes.
    # A photo's file goes only once all of this is saved, so a crash leaves
    # every record with its file. One that can't be deleted then is logged
    # and left to clean_public_api.
    pictures = QuotePhoto.objects.filter(request__in=requests)
    for name in pictures.values_list("file_name", flat=True):
        transaction.on_commit(partial(photos.delete_file, name), robust=True)
    deleted.photos = pictures.delete()[1].get(QuotePhoto._meta.label, 0)
    deleted.quote_requests = requests.delete()[1].get(QuoteRequest._meta.label, 0)
    deleted.time_requests = offline.delete()[1].get(TimeRequest._meta.label, 0)
    deleted.second_vehicle_requests = second.delete()[1].get(SecondVehicleRequest._meta.label, 0)
    booking.delete_unused_quotes(quote_ids)
    deleted.quotes = quotes_before - Quote.objects.filter(pk__in=quote_ids).count()
    deleted.gift_cards = GiftCard.objects.filter(pk__in=card_ids).delete()[1].get(GiftCard._meta.label, 0)
    GiftCard.history.filter(id__in=card_ids).delete()
    for customer in customers:
        if customer.appointments.exists():
            deleted.kept.append(f"customer {customer.pk} still has a job")
            continue
        if customer.gift_cards_bought.exists() or customer.gift_cards_received.exists():
            deleted.kept.append(f"customer {customer.pk} bought or was given a gift card that is kept")
            continue
        if blockers := delete_customer(customer):
            deleted.kept.append(f"customer {customer.pk}: still used by {', '.join(blockers)}")
            continue
        deleted.customers += 1
    if dry_run:
        transaction.set_rollback(True)
    return deleted
