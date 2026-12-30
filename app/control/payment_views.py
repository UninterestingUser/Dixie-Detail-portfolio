"""Payments in the control app (payments.md, decisions 0144 and 0145).

- The payment screen, opened by Departed or from any job: the bill, what
  was paid, the balance, and each way to take the rest: Card by Tap to
  Pay, the pay link (texted, or as a QR code on screen), or a method
  recorded by hand. Split and partial payments are separate payments.
- A job waiting for a Tap to Pay payment checks for it every few seconds
  and offers it; nothing is matched until someone confirms.
- Unmatched Stripe payments, with suggested jobs; unpaid jobs; and the
  payment settings on Account, Payments.
- Refunds: a card refund is made in Stripe and arrives by webhook; any
  other is recorded here by a manager, with a reason.
- Recording by hand takes the method and the amount received; the split
  between the job and the tip shows as it is typed, and a payment that
  leaves a balance offers to take the rest off the price (decision 0170).
- Send receipt, on the job's Price part: by text, by email, as a QR code,
  or just to look at (decision 0190). Email opens a screen that shows it
  and sends it through Gmail (decision 0203), or, until Gmail is
  connected, the person's own mail app.
"""

import datetime
import io
import uuid
from decimal import Decimal

from django import forms
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from appointments.models import Appointment
from billing import gmail, payments, receipts
from billing.methods import OWNER_ONLY_METHODS, PaymentMethod
from billing.models import CardWait, Payment, PaymentSettings, StripeCharge, StripeEvent
from staff.authorization import user_is_manager

from . import email_links

MONEY = {"max_digits": 10, "decimal_places": 2, "min_value": Decimal("0.00")}


def screen(job):
    return payments.payment_screen(job)


def job_of(pk):
    return get_object_or_404(Appointment.objects.select_related("customer", "service_address", "vehicle"), pk=pk)


class RecordForm(forms.Form):
    method = forms.ChoiceField(label="Method")
    amount = forms.DecimalField(label="Received",
                                widget=forms.NumberInput(attrs={"inputmode": "decimal", "step": "0.01"}), **MONEY)
    reference = forms.CharField(label="Reference", required=False, max_length=200)
    goods = forms.CharField(label="Goods", required=False, widget=forms.Textarea(attrs={"rows": 2}), help_text="What was received, and its value.")

    def __init__(self, *args, owner=False, job=None, **kwargs):
        super().__init__(*args, **kwargs)
        if job is not None:
            # The split shows under the amount as it is typed.
            self.fields["amount"].widget.attrs.update({
                "hx-get": reverse("payment-split", args=[job.pk]), "hx-trigger": "input changed delay:300ms",
                "hx-target": "#payment-split", "aria-describedby": "payment-split",
            })
        self.fields["method"].choices = [
            (method.value, method.label) for method in payments.BY_HAND if owner or method not in OWNER_ONLY_METHODS
        ]


# The method chips (decision 0179), to show only: what is stored, and what a
# payment is called once recorded, stay as they are. Gift card has a form of
# its own, for the code, under the same chips.
METHOD_CHIPS = {
    PaymentMethod.CASH: "Cash", PaymentMethod.VENMO: "Venmo", PaymentMethod.PAYPAL: "PayPal", PaymentMethod.CASH_APP_DIRECT: "Cash App",
    PaymentMethod.GIFT_CARD: "Gift card", PaymentMethod.CHECK: "Check", PaymentMethod.TRADE: "Trade", PaymentMethod.BITCOIN: "Bitcoin",
}


def method_chips(form, picked=""):
    """The methods this person can record, with the one picked, or Cash."""
    offered = {value for value, _ in form.fields["method"].choices} | {PaymentMethod.GIFT_CARD.value}
    picked = picked or form["method"].value()
    if picked not in offered:
        picked = PaymentMethod.CASH.value
    return [{"value": method.value, "label": label, "picked": method.value == picked} for method, label in METHOD_CHIPS.items() if method.value in offered]


class TakeOffForm(forms.Form):
    reason = forms.CharField(label="Reason", max_length=500)


class RefundForm(forms.Form):
    amount = forms.DecimalField(label="Amount given back", **MONEY)
    reason = forms.CharField(label="Reason", max_length=500)


def context_for(request, job, record_form=None, method=""):
    bill = payments.bill(job)
    owner = user_is_manager(request.user)
    wait = payments.active_wait(job)
    link = getattr(job, "pay_link", None)
    rows = []
    for payment in job.payments.select_related("recorded_by", "gift_card", "cover").prefetch_related("refunds").order_by("paid_at"):
        rows.append({"payment": payment, "refunds": list(payment.refunds.order_by("refunded_at")),
                     "refundable": payments.refundable(payment), "covers": payments.cover_of(payment) is not None, "changes": list(payment.split_changes.all())})
    # Unmatched Stripe payments from the last two days, to match by hand.
    recent = timezone.now() - datetime.timedelta(days=2)
    today_open = [charge for charge in payments.open_charges().filter(paid_at__gte=recent) if payments.may_match(job, charge)]
    # Offered right after a payment that left a balance.
    take_off = payments.take_off_offer(job) if request.GET.get("take_off") else None
    form = record_form or RecordForm(owner=owner, job=job, initial={"amount": bill.balance})
    return {
        "appointment": job, "bill": bill, "rows": rows, "owner": owner, "is_manager": owner,
        "record_form": form, "methods": method_chips(form, method), "split_words": payments.preview(job, typed_amount(form["amount"].value())) if bill.balance > 0 else "",
        "take_off": take_off, "take_off_form": TakeOffForm(initial={"reason": take_off["reason"]}) if take_off else None,
        "wait": wait, "offer": payments.offer(wait), "offer_text": offer_text(wait, job), "pay_link": link, "pay_url": payments.pay_url(link) if link else "",
        "refund_form": RefundForm(), "open_charges": today_open, "payments_live": settings.PAYMENTS_LIVE,
    }


def offer_text(wait, job):
    found = payments.offer(wait)
    return payments.offer_text(found, job) if found else ""


@require_safe
def appointment_payments(request, pk):
    job = job_of(pk)
    return render(request, "control/payments.html", context_for(request, job))


@require_POST
def payment_record(request, pk):
    job = job_of(pk)
    owner = user_is_manager(request.user)
    form = RecordForm(request.POST, owner=owner, job=job)
    if form.is_valid():
        data = form.cleaned_data
        if data["method"] in OWNER_ONLY_METHODS and not owner:
            raise PermissionDenied
        try:
            payment = payments.record(job, data["method"], received=data["amount"], user=request.user,
                                      reference=data["reference"], goods=data["goods"])
        except payments.PaymentError as error:
            form.add_error(None, str(error))
        else:
            job.refresh_from_db()
            owed = payments.balance(job)
            words = payments.split_words(payment.amount, payment.tip, owed)
            messages.success(request, f"Recorded {payments.dollars(payment.received)} by {payment.get_method_display()}: {words}."
                             + (" The job is paid in full." if job.paid_at else ""))
            if owed > 0:
                return redirect(screen(job) + "?take_off=1#take-off")
            return redirect(screen(job))
    return render(request, "control/payments.html", context_for(request, job, form), status=400)


@require_safe
def payment_split(request, pk):
    """The split of the amount typed, for the record form to show under it."""
    job = job_of(pk)
    return HttpResponse(payments.preview(job, typed_amount(request.GET.get("amount"))), content_type="text/plain; charset=utf-8")


def typed_amount(text):
    """The amount as typed, or $0.00 when it isn't one."""
    try:
        amount = Decimal(str(text or "0").strip() or "0")
    except ArithmeticError:
        return Decimal("0.00")
    return amount if amount.is_finite() and Decimal("0") <= amount < Decimal("100000000") else Decimal("0.00")


@require_POST
def payment_take_off(request, pk):
    """Take the rest off the price: an on-site adjustment so the balance is
    $0.00 with tax, for anyone who can make one."""
    job = job_of(pk)
    form = TakeOffForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Give the reason for taking it off.")
        return redirect(screen(job) + "?take_off=1#take-off")
    try:
        amount = payments.take_off(job, form.cleaned_data["reason"])
    except payments.PaymentError as error:
        messages.error(request, str(error))
        return redirect(screen(job))
    job.refresh_from_db()
    messages.success(request, f"Took {payments.dollars(amount)} off the price." + (" The job is paid in full." if job.paid_at else ""))
    return redirect(screen(job))


@require_POST
def payment_text_link(request, pk):
    job = job_of(pk)
    try:
        message = payments.text_pay_link(job, request.user)
    except payments.PaymentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Payment link queued. The job's Texts show when it goes."
                         if message else "No mobile number on record.")
    return redirect(screen(job))


def qr_screen(request, url, title, **context):
    """A link full screen as a QR code, for a customer next to you."""
    import segno

    # With a viewBox and no size of its own, so the screen can shrink it whole.
    svg = io.BytesIO()
    segno.make(url, error="m").save(svg, kind="svg", scale=10, border=4, dark="#000000", light="#ffffff", xmldecl=False,
                                     svgns=True, omitsize=True, title=title, nl=False)
    return render(request, "control/pay_qr.html", {"url": url, "svg": svg.getvalue().decode(), **context})


@require_safe
def payment_qr(request, pk):
    job = job_of(pk)
    return qr_screen(request, payments.pay_url(payments.pay_link(job)), "Payment link", balance=payments.balance(job), back=screen(job))


# Send receipt (decision 0190): on the job's Price part, for anyone who can
# record a payment.


def price_part(job):
    return reverse("appointment", args=[job.pk]) + "#price"


def receipt_choice(request, job):
    """What Send receipt offers, or None while the job has no receipt."""
    if not receipts.exists(job):
        return None
    url = receipts.receipt_url(payments.pay_link(job))
    choice = {"url": url, "refused": receipts.text_refused(job)}
    if gmail.connected():
        return {**choice, "email_url": reverse("receipt-email", args=[job.pk])}
    receipt = receipts.build(job)
    return {
        **choice,
        "email_url": email_links.compose_url(request, job.customer.email, receipts.email_subject(receipt), receipts.email_bodies(receipt, url)),
        "new_tab": not email_links.is_phone(request),
    }


@require_POST
def receipt_text(request, pk):
    job = job_of(pk)
    try:
        receipts.send_text(job)
    except payments.PaymentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Receipt queued. Texts shows when it goes.")
    return redirect(price_part(job))


class ReceiptEmailForm(forms.Form):
    to = forms.EmailField(label="To", error_messages={"required": "Enter an email address."},
                          widget=forms.EmailInput(attrs={"autocomplete": "off"}))
    # One for each time the screen opens (billing.models.ReceiptEmail).
    key = forms.UUIDField(widget=forms.HiddenInput, error_messages={"required": "Open this screen again.", "invalid": "Open this screen again."})

    def clean_to(self):
        """The address as mail needs it: a domain in other letters as ASCII."""
        name, _, domain = self.cleaned_data["to"].rpartition("@")
        try:
            return f"{name}@{domain.encode('idna').decode()}"
        except UnicodeError:
            raise forms.ValidationError("Enter a valid email address.") from None


@require_http_methods(["GET", "HEAD", "POST"])
def receipt_email(request, pk):
    """The receipt as it will be emailed, and Send."""
    job = job_of(pk)
    if not receipts.exists(job):
        raise Http404
    if not gmail.connected():
        messages.error(request, gmail.NOT_CONNECTED)
        return redirect(price_part(job))
    form = ReceiptEmailForm(request.POST or None, initial={"to": job.customer.email, "key": uuid.uuid4()})
    error, status = "", 200
    if request.method == "POST":
        status = 400
        if form.is_valid():
            try:
                sent = receipts.send_email(job, form.cleaned_data["to"], key=form.cleaned_data["key"], user=request.user)
            except gmail.GmailError as failure:
                error, status = str(failure), 502
            else:
                messages.success(request, f"Sent to {sent.to}.")
                return redirect(price_part(job))
    receipt = receipts.build(job)
    return render(request, "control/receipt_email.html", {
        "appointment": job, "form": form, "error": error, "subject": receipts.email_subject(receipt),
        "look": receipts.email_html(receipt, receipts.receipt_url(payments.pay_link(job))),
    }, status=status)


@require_safe
def receipt_qr(request, pk):
    job = job_of(pk)
    if not receipts.exists(job):
        raise Http404
    return qr_screen(request, receipts.receipt_url(payments.pay_link(job)), "Receipt", receipt=True, back=price_part(job))


@require_POST
def payment_tap_to_pay(request, pk):
    job = job_of(pk)
    if request.POST.get("stop") == "yes":
        payments.end_waits(job)
        messages.success(request, "Stopped waiting for a Tap to Pay payment.")
        return redirect(screen(job))
    try:
        wait = payments.start_wait(job, request.user)
    except payments.PaymentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Take {payments.dollars(wait.balance)} or more in Stripe's app, then confirm it here.")
    return redirect(screen(job))


@require_safe
def payment_offer(request, pk):
    """The Tap to Pay offer, for the payment screen to check every few seconds."""
    job = job_of(pk)
    wait = payments.active_wait(job)
    return render(request, "control/_payment_offer.html", {"appointment": job, "wait": wait, "offer": payments.offer(wait),
                                                           "offer_text": offer_text(wait, job)})


@require_POST
def charge_match(request, charge_pk, job_pk):
    """Confirm a Stripe payment is for this job."""
    charge = get_object_or_404(StripeCharge, pk=charge_pk)
    job = job_of(job_pk)
    if not payments.may_match(job, charge):
        messages.error(request, "That job is imported, and this payment is from before the launch.")
        return redirect(screen(job))
    try:
        payment = payments.record_charge_on(job, charge, user=request.user)
    except payments.PaymentError as error:
        messages.error(request, str(error))
        return redirect(request.POST.get("next") or screen(job))
    job.refresh_from_db()
    text = f"Matched {payments.dollars(charge.amount)} to this job"
    if payment.tip:
        text += f", {payments.dollars(payment.tip)} as the tip"
    messages.success(request, text + (". The job is paid in full." if job.paid_at else "."))
    return redirect(screen(job))


@require_POST
def wait_pass(request, wait_pk, charge_pk):
    """"Not this one": keep waiting for the next payment."""
    wait = get_object_or_404(CardWait, pk=wait_pk)
    payments.pass_on(wait, get_object_or_404(StripeCharge, pk=charge_pk))
    messages.success(request, "Still waiting for the payment.")
    return redirect(screen(payments.paid_by(wait)))


@require_POST
def payment_refund(request, payment_pk):
    payment = get_object_or_404(Payment.objects.select_related("appointment"), pk=payment_pk)
    form = RefundForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Give the amount and the reason.")
        return redirect(screen(payment.appointment))
    try:
        refund = payments.refund_by_hand(payment, form.cleaned_data["amount"], form.cleaned_data["reason"], request.user)
    except payments.PaymentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Recorded a refund of {payments.dollars(refund.amount)}.")
    return redirect(screen(payment.appointment))


@require_POST
def payment_remove(request, payment_pk):
    if not user_is_manager(request.user):
        raise PermissionDenied
    payment = get_object_or_404(Payment.objects.select_related("appointment"), pk=payment_pk)
    job = payment.appointment
    try:
        payments.remove(payment, request.user)
    except payments.PaymentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Payment taken off.")
    return redirect(screen(job))


# Lists ------------------------------------------------------------------------


def stripe_status():
    """Whether payments are live and when Stripe was last heard from, on top
    of Stripe payments and of the payment settings."""
    return {"payments_live": settings.PAYMENTS_LIVE, "last_event": StripeEvent.objects.order_by("-received_at").first()}


@require_safe
def unmatched(request):
    rows = [{"charge": charge, "suggestions": payments.suggestions(charge)}
            for charge in payments.open_charges().order_by("-paid_at")[:100]]
    return render(request, "control/unmatched_payments.html", {"rows": rows, **stripe_status()})


@require_POST
def charge_dismiss(request, charge_pk):
    charge = get_object_or_404(StripeCharge, pk=charge_pk)
    try:
        payments.dismiss(charge, request.user, request.POST.get("reason", ""))
    except payments.PaymentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Set aside: not for a job here.")
    return redirect("unmatched-payments")


@require_safe
def unpaid(request):
    rows = payments.unpaid_jobs()
    return render(request, "control/unpaid_jobs.html", {"rows": rows, "total": sum((owed for _, owed in rows), Decimal("0.00")),
                                                        "days": PaymentSettings.get().unpaid_days})


def payment_summaries():
    """One line on each list the Payments screen opens."""
    unpaid, unmatched = len(payments.unpaid_jobs()), payments.open_charges().count()
    return {
        "unpaid_summary": f"{unpaid} job{'s' if unpaid != 1 else ''}" if unpaid else "None",
        "unmatched_summary": f"{unmatched} to match" if unmatched else "None",
    }


class PaymentSettingsForm(forms.ModelForm):
    class Meta:
        model = PaymentSettings
        fields = ["unpaid_days"]
        widgets = {"unpaid_days": forms.NumberInput(attrs={"min": 1, "max": 60})}
        # Short, on the form only: the model keeps its own words.
        labels = {"unpaid_days": "Alert after"}
        help_texts = {"unpaid_days": "Days since the job was completed, with a balance."}

    def clean_unpaid_days(self):
        days = self.cleaned_data["unpaid_days"]
        if not 1 <= days <= 60:
            raise forms.ValidationError("Between 1 and 60 days.")
        return days


def payment_settings(request):
    current = PaymentSettings.get()
    is_manager = user_is_manager(request.user)
    form = PaymentSettingsForm(request.POST or None, instance=current)
    if request.method == "POST":
        if not is_manager:
            raise PermissionDenied
        if form.is_valid():
            current._change_reason = "Changed in the control app"
            form.save()
            messages.success(request, "Payment settings saved.")
            return redirect("payment-settings")
    return render(request, "control/payment_settings.html", {
        "form": form, "is_manager": is_manager, **stripe_status(), "history": current.history.select_related("history_user").order_by("-history_date")[:20],
        **payment_summaries(),
        "pay_link_base": settings.PAY_LINK_BASE,
    })
