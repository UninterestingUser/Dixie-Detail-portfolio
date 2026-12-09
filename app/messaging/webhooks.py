"""Quo's webhooks, at POST /api/public/v1/webhooks/quo (public-api.md,
decision 0133). Quo's webhook version 2026-03-30, read 2026-11-25.

The signature: Quo signs each delivery the Standard Webhooks way. The
headers webhook-id, webhook-timestamp (Unix seconds) and webhook-signature
("v1,<base64>", one or more, space-separated). The signed text is
"{id}.{timestamp}.{raw body}", HMAC-SHA256 with the secret QUO_WEBHOOK_SECRET
("whsec_" and base64, decoded to its bytes). A delivery without a valid
signature, or more than 5 minutes off, is refused. Without the secret,
every delivery is refused.

Each delivery is handled once: its webhook-id is kept (WebhookDelivery), and
a repeat is answered 200 without doing anything. Quo retries anything but a
2xx for about 27 hours.

The events:

- message.delivered, message.failed, message.undelivered: the status of a
  text the app sent, found by Quo's message ID. A confirmation request that
  can't be delivered puts its job on Alerts at once (finding H1).
  Events about texts the owner sent from the Quo app are ignored.
- message.received: the customer's reply, kept as an incoming Message.
  The carrier's keywords (decision 0162) count only as the whole text, in
  any letter case, with nothing but spaces around it; anything longer is
  an ordinary text. The carrier answers each by itself, in its own
  standard wording, and each goes on Alerts.
  - STOP, STOPALL, UNSUBSCRIBE, CANCEL, END or QUIT: consent withdrawn
    (when, and the keyword) and the number opted out. The system never
    answers: nothing may follow the carrier's opt-out confirmation. On
    Alerts, since the customer may mean "cancel my appointment" (decision
    0139), CANCEL most of all.
  - START or UNSTOP: the opt-out cleared and appointment-text consent
    given again (when, and the keyword), so the system's consent matches
    what the carrier delivers. The system's own reply only while its
    switch is on (off by default).
  - HELP: the system's own reply only while its switch is on (off by
    default), and Alerts as "Customer replied HELP" (decision 0148).
  - YES, Y or CONFIRM, any case, punctuation ignored: the number's soonest
    unconfirmed job is confirmed by text reply and its booking confirmation
    queued. But when none of the number's customers has appointment-text
    consent, the app never texted them, so the YES most likely answers the
    consent question the owner texted by hand (decision 0165): no job is
    confirmed, and it goes on Alerts as "Replied YES, no text consent on
    file", with a button to record their consent.
  - Anything else, a YES with no job to confirm included: Alerts as
    "Customer replied", with a link to the conversation in the Quo app,
    and a push to whoever turned on SMS text notifications (decision
    0148). The system never answers free text.
"""

import base64
import binascii
import datetime
import hashlib
import hmac
import json
import logging
import re
import time

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from appointments.confirmation import CONFIRMING_REPLIES
from core.fields import normalize_phone

from . import booking_texts, outbox, templates
from .models import Message, OptOut, TextSchedule, WebhookDelivery

log = logging.getLogger(__name__)

TOLERANCE_SECONDS = 5 * 60
MAX_BODY_BYTES = 65_536
NOT_WORDS = re.compile(r"[^A-Z0-9 ]+")


class SignatureError(ValueError):
    pass


def secret_bytes(secret):
    if not secret:
        raise SignatureError("no webhook secret")
    try:
        return base64.b64decode(secret.removeprefix("whsec_"), validate=True)
    except (binascii.Error, ValueError) as error:
        raise SignatureError("the webhook secret isn't base64") from error


def sign(secret, webhook_id, timestamp, body):
    """The v1 signature of a delivery, as Quo sends it. Tests sign with it."""
    signed = f"{webhook_id}.{timestamp}.".encode() + body
    return "v1," + base64.b64encode(hmac.new(secret_bytes(secret), signed, hashlib.sha256).digest()).decode()


def verify(headers, body, secret=None, now=None):
    """Raise SignatureError unless the delivery is signed with the secret."""
    secret = secret if secret is not None else settings.QUO_WEBHOOK_SECRET
    webhook_id = headers.get("webhook-id", "")
    timestamp = headers.get("webhook-timestamp", "")
    given = headers.get("webhook-signature", "")
    if not (webhook_id and timestamp and given):
        raise SignatureError("unsigned")
    try:
        sent_at = int(timestamp)
    except ValueError as error:
        raise SignatureError("bad timestamp") from error
    if abs((now or time.time()) - sent_at) > TOLERANCE_SECONDS:
        raise SignatureError("timestamp too far off")
    expected = sign(secret, webhook_id, timestamp, body)
    for candidate in given.split():
        if hmac.compare_digest(candidate, expected):
            return webhook_id
    raise SignatureError("signature doesn't match")


# Words ---------------------------------------------------------------------


def words_of(text):
    """The reply in capitals with punctuation dropped: "Yes!" is "YES"."""
    return " ".join(NOT_WORDS.sub(" ", (text or "").upper()).split())


def carrier_keyword(text):
    """The carrier's keyword the whole text is, in capitals, or "": any
    letter case, spaces around it ignored, nothing else (decision 0162)."""
    word = (text or "").strip().upper()
    return word if word in templates.carrier_keywords() else ""


def keyword(text):
    """What a reply asks for: opt_out, opt_in, help, confirm, or None."""
    word = carrier_keyword(text)
    if word:
        return templates.carrier_keywords()[word]
    if words_of(text) in CONFIRMING_REPLIES:
        return "confirm"
    return None


# Handling ------------------------------------------------------------------


def handle(webhook_id, payload):
    """Handle one verified delivery, once. Returns what was done, for tests."""
    event_type = str(payload.get("type", ""))[:60]
    with transaction.atomic():
        try:
            with transaction.atomic():
                WebhookDelivery.objects.create(webhook_id=webhook_id[:100], event_type=event_type)
        except IntegrityError:
            return "repeat"
        # A failure here undoes the record too, so Quo's retry is handled.
        return dispatch(event_type, payload)


def dispatch(event_type, payload):
    data = payload.get("data") or {}
    resource = data.get("resource") or {}
    if event_type in ("message.delivered", "message.failed", "message.undelivered"):
        return delivery_update(event_type, resource)
    if event_type == "message.received":
        return received(resource, data.get("context") or {}, (data.get("links") or {}).get("quo") or "")
    return "ignored"


def delivery_update(event_type, resource):
    message = Message.objects.filter(
        direction=Message.Direction.OUTBOUND, provider_message_id=str(resource.get("id", "")),
    ).select_related("appointment").first()
    if message is None or not message.provider_message_id:
        return "not ours"
    now = timezone.now()
    if event_type == "message.delivered":
        if message.status != Message.Status.FAILED:
            message.status, message.delivered_at = Message.Status.DELIVERED, now
            message.save(update_fields=["status", "delivered_at", "updated_at"])
        return "delivered"
    code = resource.get("errorCode")
    what = "couldn't be delivered" if event_type == "message.undelivered" else "failed"
    outbox.fail(message, f"Quo says the text {what}" + (f" (error {str(code)[:40]})." if code else "."), now)
    return "failed"


def sender_digits(resource, context):
    for value in (context.get("senderIdentifier"), resource.get("from")):
        try:
            digits = normalize_phone(value)
        except ValidationError:
            continue
        if digits:
            return digits
    return ""


def customers_for(phone):
    from customers.models import Customer

    return list(Customer.objects.filter(mobile=phone).order_by("-created_at"))


def received(resource, context, link):
    from customers.models import Consent

    phone = sender_digits(resource, context)
    if not phone:
        return "no number"
    text = str(resource.get("text") or "")[:1600]
    customers = customers_for(phone)
    asked = keyword(text)
    message = Message.objects.create(
        direction=Message.Direction.INBOUND, status=Message.Status.RECEIVED, phone=phone, body=text,
        customer=customers[0] if customers else None, provider_message_id=str(resource.get("id", ""))[:100],
        quo_link=link[:500] if link.startswith("https://") else "", kind=Message.Kind.REPLY,
    )
    word = carrier_keyword(text)
    switches = TextSchedule.get()
    if asked == "opt_out":
        # Never answered: nothing may follow the carrier's opt-out confirmation.
        opt_out(phone, word, customers)
        kind, done = Message.Kind.OPT_OUT, "opted out"
    elif asked == "opt_in":
        opt_in(phone, word, customers)
        if switches.opt_in_reply_on:
            reply_to_keyword(Message.Kind.OPT_IN_REPLY, message, phone)
        kind, done = Message.Kind.OPT_IN, "opted in"
    elif asked == "help":
        if switches.help_reply_on:
            reply_to_keyword(Message.Kind.HELP_REPLY, message, phone)
        kind, done = Message.Kind.HELP, "help"
    elif asked == "confirm" and customers and not any(c.has_consent(Consent.Kind.APPOINTMENT) for c in customers):
        kind, done = Message.Kind.CONSENT_YES, "on Alerts"
    elif asked == "confirm" and confirm_by_reply(phone, message):
        kind, done = Message.Kind.CONFIRM_REPLY, "confirmed"
    else:
        kind, done = Message.Kind.REPLY, "on Alerts"
    # A YES the system acts on needs no one; anything else does. A keyword
    # goes on Alerts whatever the system did: an opt-out may mean "cancel
    # my appointment" (decision 0139), and nothing is ever canceled here; a
    # HELP may need a person (decision 0148); and someone should know a
    # customer's texts are back on (decision 0162).
    handled = timezone.now() if kind == Message.Kind.CONFIRM_REPLY else None
    Message.objects.filter(pk=message.pk).update(kind=kind, handled_at=handled)
    if kind == Message.Kind.REPLY:
        # Told only to people with SMS text notifications on (decision 0148).
        from notifications import notify

        message.kind = kind
        notify.text_received(message)
    return done


def reply_to_keyword(kind, message, phone):
    """The system's own reply to HELP or an opt-in keyword, once, at once,
    with its switch on (decision 0162). It needs no consent: it answers
    the customer's own text."""
    outbox.queue(
        kind, customer=message.customer, phone=phone, trigger=Message.Trigger.CUSTOMER,
        details={"phone": templates.business_phone()},
    )


def opt_out(phone, word, customers, now=None):
    """Withdraw every consent this number's customers have, recording when
    and the keyword, and stop texts to the number. The carrier stops
    delivering everything from the business number, so the follow-up
    consent goes too."""
    from customers.models import Consent

    now = now or timezone.now()
    OptOut.objects.update_or_create(phone=phone, defaults={"active": True, "keyword": word, "changed_at": now})
    for customer in customers:
        for kind in Consent.Kind.values:
            if customer.has_consent(kind):
                Consent.objects.create(
                    customer=customer, kind=kind, granted=False, phone=phone, source=Consent.Source.TEXT_REPLY,
                    wording=f"Replied {word}", recorded_at=now, agreed_at=now,
                )


def opt_in(phone, word, customers, now=None):
    """Clear the opt-out and record appointment-text consent as given again,
    with when and the keyword, for each of the number's customers, since
    the carrier delivers texts again from now on (decision 0162). A
    follow-up consent comes back only if a keyword withdrew it."""
    from customers.models import Consent

    now = now or timezone.now()
    OptOut.objects.filter(phone=phone).update(active=False, keyword=word, changed_at=now)
    for customer in customers:
        for kind in Consent.Kind.values:
            latest = customer.consents.filter(kind=kind).order_by("-recorded_at", "-id").first()
            # Already on, or a control-app answer entered wrongly: a
            # keyword never gives back what a mistake row took away
            # (decision 0165).
            if latest is not None and (latest.granted or latest.is_mistake):
                continue
            withdrawn_by_keyword = latest is not None and latest.source == Consent.Source.TEXT_REPLY
            if kind == Consent.Kind.APPOINTMENT or withdrawn_by_keyword:
                Consent.objects.create(
                    customer=customer, kind=kind, granted=True, phone=phone, source=Consent.Source.TEXT_REPLY,
                    wording=f"Replied {word}", recorded_at=now, agreed_at=now,
                )


def confirm_by_reply(phone, message):
    """Confirm the number's soonest unconfirmed job and queue its booking
    confirmation. False when there is no job to confirm."""
    from appointments import confirmation
    from appointments.models import Appointment

    job = confirmation.soonest_for_number(phone)
    if job is None:
        return False
    confirmation.confirm(job, Appointment.ConfirmedHow.TEXT_REPLY, note="Confirmed by text reply")
    Message.objects.filter(pk=message.pk).update(appointment=job, customer=job.customer)
    booking_texts.booking_confirmation(job, Message.Trigger.CUSTOMER)
    return True


def parse_payload(body):
    if len(body) > MAX_BODY_BYTES:
        raise ValueError("too large")
    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("not an object")
    return payload


# For the nightly cleanup: deliveries kept this long.
KEEP_DELIVERIES = datetime.timedelta(days=7)


def clean_deliveries(now=None):
    return WebhookDelivery.objects.filter(received_at__lt=(now or timezone.now()) - KEEP_DELIVERIES).delete()[0]
