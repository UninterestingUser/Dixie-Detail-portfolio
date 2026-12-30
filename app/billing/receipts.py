"""A job's receipt, which is also its invoice (payments.md, decision 0190).

One Receipt is worked out from the job as it stands now, and the page, the
email and the text all take their figures from it, so they can't disagree.
Nothing is stored: a change to the job changes its receipt.

- It exists once a payment has been recorded here. A job whose only
  payments were imported has none: its books and receipts are elsewhere.
- It leaves out what a customer's link shouldn't show: the street address,
  the phone and email, payment references, a gift card's code, and the
  reason for an adjustment, a gift or a refund.
- The email is one message in two versions, HTML and plain text, sent
  through Gmail (billing.gmail, decision 0203). Until Gmail is connected,
  the plain text alone opens in Gmail or the mail app, for a person to send.
- Nobody gets one by itself. Someone sends it, from the job's Price part.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formataddr
from functools import lru_cache

import yaml
from django.conf import settings
from django.db import transaction
from django.template.loader import render_to_string

from core import formats

from . import gmail, payments
from .methods import PaymentMethod
from .models import ReceiptEmail, Refund
from .tax import tax_line_for_appointment

THANKS = "Thank you for choosing Dixie Detail."


def amount_words(amount):
    """"$1,234.50", or "-$5.00" for what comes off."""
    return f"{'-' if amount < 0 else ''}${abs(amount):,.2f}"


def percent_words(rate):
    """9.750 as "9.75", 7.000 as "7"."""
    text = f"{rate:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


@lru_cache
def business():
    """The business's name, mailing address, phone and website, from
    data/business.yaml."""
    facts = yaml.safe_load((settings.DATA_DIR / "business.yaml").read_text())
    return {"name": facts["trading_name"], "mailing": facts["mailing_address"], "phone": facts["phone"]["number"], "email": facts["email"],
            "website": facts["website"], "website_name": facts["website"].removeprefix("https://").removesuffix("/")}


def exists(job):
    """Whether the job has a receipt: a payment recorded here, not imported."""
    return payments.counted(job).filter(import_key__isnull=True).exists()


def receipt_url(link):
    return f"{settings.PAY_LINK_BASE}/receipt/{link.code}"


@dataclass(frozen=True)
class Row:
    label: str
    amount: Decimal
    # A few more words under the label.
    note: str = ""

    @property
    def words(self):
        return amount_words(self.amount)


@dataclass(frozen=True)
class Receipt:
    number: str
    date: str
    customer: str
    place: str
    vehicle: str
    lines: list
    subtotal: Row
    tax: Row | None
    total: Row
    payments: list
    tip: Row | None
    refunds: list
    balance: Row
    canceled: bool
    business: dict = field(default_factory=business)

    @property
    def title(self):
        """The page's title, which browsers offer as the PDF's file name."""
        return f"Dixie-Detail-Invoice-{self.number}"

    @property
    def is_paid(self):
        return not self.canceled and self.balance.amount <= 0

    @property
    def closing(self):
        """The last line: "Paid in full", or what is still owed."""
        if self.canceled:
            return "Canceled. Nothing is owed."
        return "Paid in full" if self.is_paid else f"{self.balance.label}: {self.balance.words}"


def line_label(line):
    """What a line is called: a discount by its name, and an adjustment or a
    gift never by its reason."""
    if line.kind == line.Kind.ADJUSTMENT:
        return "Adjustment"
    if line.kind == line.Kind.NO_CHARGE:
        return "No charge"
    return plain(line.description) or line.get_kind_display()


def plain(text):
    return " ".join(str(text or "").split())


def method_label(payment):
    """The method in the customer's words, with Stripe's card label: "Card,
    Visa ending 4242", "Cash App"."""
    from messaging import placeholders

    words = placeholders.method([method for method in (payment.method, payment.split_method) if method])
    words = words[:1].upper() + words[1:]
    charge = getattr(payment, "stripe_charge", None)
    card = charge.card_label if charge else ""
    return f"{words}, {card}" if card and payment.method == PaymentMethod.CARD else words


def build(job):
    """The job's Receipt as it stands now."""
    from appointments.models import Appointment

    bill = payments.bill(job)
    tax = tax_line_for_appointment(job)
    canceled = job.status == Appointment.Status.CANCELED
    made = list(payments.counted(job).select_related("stripe_charge").order_by("paid_at", "pk"))
    address, vehicle = job.service_address, job.vehicle
    where = tax.jurisdiction.name if tax and tax.jurisdiction else ""
    return Receipt(
        number=payments.job_reference(job),
        date=formats.full_date(job.scheduled_start),
        customer=plain(job.customer) or plain(job.customer.company),
        place=", ".join(part for part in (plain(address.city), plain(address.state)) if part) if address else "",
        vehicle=" ".join(plain(part) for part in (vehicle.year, vehicle.make, vehicle.model) if part) if vehicle else "",
        lines=[Row(line_label(line), line.amount) for line in job.lines.all()],
        subtotal=Row("Subtotal", bill.before_tax),
        tax=Row(f"Sales tax ({where + ', ' if where else ''}{percent_words(tax.rate)}%)", bill.tax) if tax else None,
        total=Row("Total", bill.total),
        payments=[
            Row(f"{formats.full_date(payment.paid_at)}, {method_label(payment)}", payment.amount,
                f"{amount_words(payment.received)} with the tip" if payment.tip > 0 else "")
            for payment in made
        ],
        tip=Row("Tip", bill.tips) if bill.tips > 0 else None,
        refunds=[
            Row(f"Refunded {formats.full_date(refund.refunded_at)}", -refund.amount)
            for refund in Refund.objects.filter(payment__appointment=job, payment__cover__released_at__isnull=True).order_by("refunded_at", "pk")
        ],
        # Nothing is owed on a canceled job, whatever was left to pay.
        balance=Row("Balance due", payments.ZERO if canceled else bill.balance),
        canceled=canceled,
    )


@dataclass(frozen=True)
class GiftCardReceipt:
    """What a gift card's buyer sees at its pay link once it is paid. The
    code isn't here: the page has no field for it."""

    bought: list
    amount: str
    date: str
    # What was paid over the card's amount, or empty.
    tip: str = ""
    business: dict = field(default_factory=business)


def gift_card(sale):
    bought = ["Cash value gift card"]
    if sale.is_full_service:
        bought = [f"{sale.service} gift card", *(plain(add_on) for add_on in sale.add_ons.all()), sale.vehicle_type]
    return GiftCardReceipt(bought, amount_words(sale.amount), formats.full_date(sale.gift_card.sold_at),
                           amount_words(sale.gift_card.sale_tip) if sale.gift_card.sale_tip else "")


# The email -------------------------------------------------------------------


def email_subject(receipt):
    return f"Receipt from {receipt.business['name']}, invoice {receipt.number}"


def email_body(receipt, url, *, lines=True, payments=True, names=True):
    """The email in plain text: a thank you, one "Label: value" a line in
    the same order every time, then the link and the business."""
    rows = [("Invoice", receipt.number), ("Date", receipt.date)]
    if names:
        rows += [("Customer", receipt.customer), ("Vehicle", receipt.vehicle), ("Location", receipt.place)]
    if lines:
        rows += [(row.label, row.words) for row in receipt.lines]
    rows += [(row.label, row.words) for row in (receipt.subtotal, receipt.tax, receipt.total) if row]
    if payments:
        rows += [(f"Paid {row.label}", row.words) for row in receipt.payments]
    rows += [(row.label, row.words) for row in (receipt.tip, *(receipt.refunds if payments else ()), receipt.balance) if row]
    said = [f"{label}: {value}" for label, value in rows if value]
    facts = receipt.business
    return "\n".join([THANKS, "", *said, "", f"Receipt: {url}", "", facts["name"], facts["mailing"], facts["phone"]])


def email_bodies(receipt, url):
    """The email's body, then shorter ones for a link that comes out too
    long: without the service lines, and past that, for a job with a great
    many payments or very long names, without those. The totals and the
    receipt's link are in every one."""
    yield email_body(receipt, url)
    yield email_body(receipt, url, lines=False)
    yield email_body(receipt, url, lines=False, payments=False)
    yield email_body(receipt, url, lines=False, payments=False, names=False)


def email_html(receipt, url):
    """The HTML version: the page's rows, in the page's order."""
    return render_to_string("billing/receipt_email.html", {
        "receipt": receipt, "url": url, "subject": email_subject(receipt), "thanks": THANKS,
        "services": [row for row in (*receipt.lines, receipt.subtotal, receipt.tax) if row],
        "paid": [row for row in (*receipt.payments, receipt.tip, *receipt.refunds) if row],
    })


def email_message(receipt, url, to):
    """Both versions as one message, from the business's address, which is
    an alias of the Google account that sends it."""
    message = EmailMessage(policy=SMTP)
    message["From"] = formataddr((receipt.business["name"], receipt.business["email"]))
    message["To"] = to
    message["Subject"] = email_subject(receipt)
    message.set_content(email_body(receipt, url))
    message.add_alternative(email_html(receipt, url), subtype="html")
    return message


def send_email(job, to, *, key, user=None):
    """Email the job's receipt as it stands now, and keep who it went to.
    The record is made first and undone if Gmail doesn't take the email, so
    the same key sent twice, even at once, sends one. Raises GmailError."""
    with transaction.atomic():
        record, made = ReceiptEmail.objects.get_or_create(key=key, defaults={"appointment": job, "to": to, "sent_by": user})
        if made:
            record.gmail_id = gmail.send(email_message(build(job), receipt_url(payments.pay_link(job)), to))
            record.save(update_fields=["gmail_id"])
    return record


# The text --------------------------------------------------------------------


def text_refused(thing):
    """Why a text can't go to a job's customer or a gift card's buyer, in a
    few words, or ""."""
    from customers.models import Consent
    from messaging.models import OptOut

    customer = thing.buyer if payments.is_sale(thing) else thing.customer
    if customer is None or not customer.mobile:
        return "No mobile number"
    stopped = OptOut.objects.filter(phone=customer.mobile, active=True).first()
    if stopped:
        return f"Replied {stopped.keyword}"
    return "" if customer.has_consent(Consent.Kind.APPOINTMENT) else "No text consent"


def text_details(job):
    """What the receipt text may use: {price} is everything received, tips
    included, and {date} the day of the last payment."""
    from messaging import placeholders, templates

    made = list(payments.counted(job).order_by("paid_at", "pk"))
    return {
        **placeholders.vehicle_details(templates.job_vehicles(job)),
        "price": placeholders.price(sum((payment.received for payment in made), payments.ZERO)),
        "method": placeholders.method([payment.method for payment in made]), "date": placeholders.date(made[-1].paid_at),
        "service": templates.service_name(job), "tip": placeholders.tip(sum((payment.tip for payment in made), payments.ZERO)),
        "phone": templates.business_phone(), "customer_name": placeholders.customer_name(job.customer.first_name),
        "receipt": receipt_url(payments.pay_link(job)),
    }


def send_text(job):
    """Text the receipt. Someone tapped it: it goes at once, and again each
    time it is tapped."""
    from messaging import outbox
    from messaging.models import Message

    if not exists(job):
        raise payments.PaymentError("No payment is recorded on this job.")
    refused = text_refused(job)
    if refused:
        raise payments.PaymentError(f"{refused}, so no receipt was texted.")
    return outbox.queue(Message.Kind.RECEIPT, customer=job.customer, appointment=job, details=text_details(job),
                        trigger=Message.Trigger.STAFF)


def text_unwanted(message, job):
    """Why a queued receipt text shouldn't go, for the outbox: its page is
    gone, or it is one from when receipts went by themselves, which has no
    link."""
    if "/receipt/" not in message.body:
        return "Receipts are sent by hand now. Use Send receipt."
    if not exists(job):
        return "No payment is recorded on this job."
    return None
