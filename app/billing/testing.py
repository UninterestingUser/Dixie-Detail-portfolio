"""A fake Stripe for the tests (decision 0144): answers the calls
billing.stripe makes, records them, and builds signed webhook events.
Every ID, amount and card is made up."""

import itertools
import json
import time
from unittest import mock

from django.conf import settings

from . import stripe

COUNTER = itertools.count(1)


def next_id(prefix):
    return f"{prefix}_fake{next(COUNTER):06d}"


def charge(amount_cents, *, kind="card_present", created=None, wallet="", brand="visa", last4="4242", fee_cents=None,
           settled=True, intent=None):
    """A made-up Stripe charge object."""
    details = {"type": kind}
    if kind in ("card", "card_present"):
        details[kind] = {"brand": brand, "last4": last4, **({"wallet": {"type": wallet}} if wallet else {})}
    fee = fee_cents if fee_cents is not None else round(amount_cents * 0.029) + 30
    return {
        "id": next_id("ch"), "object": "charge", "amount": amount_cents, "amount_captured": amount_cents,
        "created": int(created if created is not None else time.time()), "payment_intent": intent or next_id("pi"),
        "payment_method_details": details,
        "balance_transaction": {"id": next_id("txn"), "fee": fee, "net": amount_cents - fee} if settled else None,
    }


class FakeStripe:
    def __init__(self):
        self.calls = []
        self.intents = {}
        self.transactions = {}
        self.down = False

    def patch(self):
        return mock.patch.object(stripe, "transport", self.transport)

    def transport(self, method, path, *, params=None, idempotency_key=None):
        self.calls.append((method, path, params, idempotency_key))
        if self.down:
            raise stripe.StripeError(None, "TimeoutError")
        if method == "POST" and path == "/v1/checkout/sessions":
            session_id = next_id("cs")
            return 200, {"id": session_id, "url": f"https://checkout.stripe.com/c/pay/{session_id}", "object": "checkout.session"}
        if method == "GET" and path.startswith("/v1/payment_intents/"):
            found = self.intents.get(path.rsplit("/", 1)[-1])
            return (200, found) if found else (404, {"error": {"message": "No such payment_intent"}})
        if method == "GET" and path.startswith("/v1/balance_transactions/"):
            found = self.transactions.get(path.rsplit("/", 1)[-1])
            return (200, found) if found else (404, {"error": {"message": "No such balance transaction"}})
        return 404, {"error": {"message": "Unknown call"}}

    def sessions(self):
        return [params for method, path, params, _ in self.calls if path == "/v1/checkout/sessions"]

    def paid_intent(self, amount_cents, **charge_fields):
        """A PaymentIntent paid by a charge, as GET with expand returns it."""
        made = charge(amount_cents, kind=charge_fields.pop("kind", "card"), **charge_fields)
        self.intents[made["payment_intent"]] = {"id": made["payment_intent"], "object": "payment_intent", "latest_charge": made}
        return made


def event(kind, obj, event_id=None):
    return {"id": event_id or next_id("evt"), "object": "event", "type": kind, "data": {"object": obj}}


def post_event(client, data, secret=None, timestamp=None, header=None):
    body = json.dumps(data).encode()
    signature = header if header is not None else stripe.signed_header(body, secret or settings.STRIPE_WEBHOOK_SECRET, timestamp)
    return client.generic("POST", "/api/public/v1/webhooks/stripe", body, content_type="application/json",
                          HTTP_STRIPE_SIGNATURE=signature)
