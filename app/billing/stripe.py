"""The Stripe API client (decision 0144): the few calls the public service
makes, and the webhook's signature check.

- https://api.stripe.com/v1, form-encoded, with the restricted key
  STRIPE_SECRET_KEY as a bearer token and a pinned Stripe-Version.
- POST /v1/checkout/sessions: a Checkout session for a job's balance, from
  its pay link (needs Checkout Sessions: Write).
- GET /v1/payment_intents/{id}, expanding latest_charge and its
  balance_transaction: the charge, the method Stripe reports, the fee and
  the net, after a Checkout session completes (PaymentIntents: Read, and
  Charges: Read for the expanded charge, Balance: Read for its balance
  transaction).
- GET /v1/balance_transactions/{id}: a card-present charge's fee and net
  (Balance: Read).

The key needs nothing else: refunds are made in Stripe's Dashboard and
arrive by webhook, and the webhook endpoint is set up in the Dashboard.

Webhooks: Stripe signs "{t}.{body}" with HMAC-SHA256 and the endpoint's
signing secret (STRIPE_WEBHOOK_SECRET, "whsec_…", used whole as the key),
sent as Stripe-Signature: t=…,v1=…. An event older than TOLERANCE is
refused, so a captured one can't be replayed later.

Nothing here logs a key, a card number or a customer's details. Tests
replace transport.
"""

import datetime
import hashlib
import hmac
import json
import time
from decimal import ROUND_HALF_UP, Decimal
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings

BASE_URL = "https://api.stripe.com"
API_VERSION = "2025-03-31.basil"
TIMEOUT = 15
TOLERANCE = 300
MAX_BODY_BYTES = 256 * 1024
CENT = Decimal("0.01")


class StripeError(Exception):
    """A call to Stripe that didn't succeed: the HTTP status (None for no
    answer) and Stripe's own short message, never the key."""

    def __init__(self, status, message=""):
        self.status, self.message = status, message
        super().__init__(f"Stripe answered {status}: {message}" if status else f"No answer from Stripe: {message}")


class SignatureError(ValueError):
    """A webhook whose signature doesn't verify, said plainly."""


def cents(amount):
    """Dollars as Stripe's whole cents, half a cent rounded up."""
    return int((Decimal(amount).quantize(CENT, rounding=ROUND_HALF_UP) * 100).to_integral_value())


def dollars(amount_in_cents):
    return (Decimal(int(amount_in_cents or 0)) / 100).quantize(CENT)


def moment(seconds):
    return datetime.datetime.fromtimestamp(int(seconds), tz=datetime.timezone.utc)


def flatten(params, prefix=""):
    """Stripe's form encoding: {"a": {"b": 1}, "c": [{"d": 2}]} is
    a[b]=1&c[0][d]=2."""
    out = []
    for key, value in params.items():
        name = f"{prefix}[{key}]" if prefix else str(key)
        if isinstance(value, dict):
            out.extend(flatten(value, name))
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                if isinstance(item, dict):
                    out.extend(flatten(item, f"{name}[{index}]"))
                else:
                    out.append((f"{name}[{index}]", item))
        elif value is not None:
            out.append((name, "true" if value is True else "false" if value is False else str(value)))
    return out


def transport(method, path, *, params=None, idempotency_key=None):
    """One HTTP call to Stripe: (status, parsed JSON). Tests replace this."""
    if not settings.STRIPE_SECRET_KEY:
        raise StripeError(None, "STRIPE_SECRET_KEY isn't set")
    encoded = urlencode(flatten(params or {}))
    url = BASE_URL + path + (f"?{encoded}" if method == "GET" and encoded else "")
    headers = {
        "Authorization": f"Bearer {settings.STRIPE_SECRET_KEY}",
        "Stripe-Version": API_VERSION,
        "Content-Type": "application/x-www-form-urlencoded",
    }
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    request = Request(url, data=encoded.encode() if method != "GET" else None, headers=headers, method=method)
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            return response.status, json.loads(response.read() or b"{}")
    except HTTPError as error:
        try:
            body = json.loads(error.read() or b"{}")
        except ValueError:
            body = {}
        return error.code, body
    except (URLError, TimeoutError, OSError) as error:
        raise StripeError(None, type(error).__name__) from None


def call(method, path, params=None, idempotency_key=None):
    status, body = transport(method, path, params=params, idempotency_key=idempotency_key)
    if status >= 400:
        raise StripeError(status, str((body.get("error") or {}).get("message", ""))[:200])
    return body


def create_checkout_session(params, idempotency_key=None):
    return call("POST", "/v1/checkout/sessions", params, idempotency_key)


def payment_intent(intent_id):
    """The PaymentIntent with its latest charge and that charge's balance
    transaction expanded."""
    return call("GET", f"/v1/payment_intents/{intent_id}", {"expand": ["latest_charge.balance_transaction"]})


def balance_transaction(transaction_id):
    return call("GET", f"/v1/balance_transactions/{transaction_id}")


# Webhooks ---------------------------------------------------------------------


def signature_parts(header):
    timestamp, signatures = None, []
    for part in (header or "").split(","):
        key, _, value = part.strip().partition("=")
        if key == "t":
            timestamp = value
        elif key == "v1":
            signatures.append(value)
    return timestamp, signatures


def sign(body, secret, timestamp):
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def verify(header, body, now=None):
    """Raise SignatureError unless body is signed by Stripe with
    STRIPE_WEBHOOK_SECRET within TOLERANCE seconds."""
    secret = settings.STRIPE_WEBHOOK_SECRET
    if not secret:
        raise SignatureError("STRIPE_WEBHOOK_SECRET isn't set")
    timestamp, signatures = signature_parts(header)
    if not timestamp or not signatures:
        raise SignatureError("no Stripe-Signature")
    try:
        age = abs((now if now is not None else time.time()) - int(timestamp))
    except ValueError:
        raise SignatureError("a bad timestamp") from None
    if age > TOLERANCE:
        raise SignatureError("too old")
    expected = sign(body, secret, timestamp)
    if not any(hmac.compare_digest(expected, signature) for signature in signatures):
        raise SignatureError("signature doesn't match")


def signed_header(body, secret=None, timestamp=None):
    """A Stripe-Signature header for body: for the tests, and for sending
    a test event by hand."""
    timestamp = int(timestamp if timestamp is not None else time.time())
    return f"t={timestamp},v1={sign(body, secret or settings.STRIPE_WEBHOOK_SECRET, timestamp)}"
