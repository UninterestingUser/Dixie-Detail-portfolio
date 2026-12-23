"""Gift cards in the control app (decision 0146).

- Account, Gift cards: the total outstanding (a liability), the cards by
  state, and finding one by its code.
- Selling: the amount, the buyer (a customer, or a name and mobile number),
  an optional recipient and how the buyer paid: a method by hand or a Tap to
  Pay payment of the same amount. The card screen shows the code, the amount
  and the business's details, to show, copy or print. Nothing is texted to
  the recipient, who hasn't consented.
- Redeeming: "Gift card" on a job's payment screen takes a code, shows its
  balance and applies up to it.
- Voiding: a manager's only, with a reason.

A code is posted, never put in an address, so it stays out of the logs.
"""

from decimal import Decimal

import yaml
from django import forms
from django.conf import settings
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST, require_safe

from billing import gift_cards, payments
from billing.methods import OWNER_ONLY_METHODS, PaymentMethod
from billing.models import GiftCard, StripeCharge
from core.fields import normalize_phone
from customers.models import Customer
from staff.authorization import user_is_manager

from .forms import PhoneInput
from .payment_views import MONEY, context_for, job_of, screen

STATES = {"open": "Open", "used": "Used", "voided": "Voided", "": "All"}


def business():
    """The business's name, phone, website and mailing address, for the card."""
    facts = yaml.safe_load((settings.DATA_DIR / "business.yaml").read_text())
    return {"name": facts["trading_name"], "phone": facts["phone"]["number"], "website": facts["website"],
            "website_name": facts["website"].removeprefix("https://").removesuffix("/"), "mailing": facts["mailing_address"]}


class SellForm(forms.Form):
    amount = forms.DecimalField(label="Amount", help_text="Tax included.",
                                **{**MONEY, "min_value": gift_cards.SMALLEST, "max_value": gift_cards.LARGEST})
    buyer = forms.ModelChoiceField(queryset=Customer.objects.all(), required=False, widget=forms.HiddenInput)
    first_name = forms.CharField(label="Buyer's first name", required=False, max_length=100)
    last_name = forms.CharField(label="Buyer's last name", required=False, max_length=100)
    mobile = forms.CharField(label="Buyer's mobile", required=False, max_length=30, widget=PhoneInput(),
                             help_text="A number on record is that customer.")
    recipient_name = forms.CharField(label="Recipient", required=False, max_length=150,
                                     help_text="Optional. They aren't texted.")
    paid_by = forms.ChoiceField(label="Paid by", widget=forms.RadioSelect)
    reference = forms.CharField(label="Reference", required=False, max_length=200,
                                help_text="Check number or payment note.")
    notes = forms.CharField(label="Notes", required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, owner=False, charges=(), **kwargs):
        super().__init__(*args, **kwargs)
        choices = [(method.value, method.label) for method in gift_cards.SALE_METHODS
                   if owner or method not in OWNER_ONLY_METHODS]
        self.charges = {str(charge.pk): charge for charge in charges}
        choices += [(f"stripe:{pk}", charge_label(charge)) for pk, charge in self.charges.items()]
        self.fields["paid_by"].choices = choices

    def clean_mobile(self):
        return normalize_phone(self.cleaned_data["mobile"])

    def clean(self):
        data = super().clean()
        if not data.get("buyer") and not (data.get("first_name", "").strip() and data.get("mobile")):
            raise forms.ValidationError("Give the buyer's first name and mobile number, or start from the customer's page.")
        return data


def charge_label(charge):
    from django.utils import timezone

    when = timezone.localtime(charge.paid_at)
    label = f"Tap to Pay: {payments.dollars(charge.amount)} at {when:%-I:%M %p}, {when:%b %-d}"
    return label + (f", {charge.card_label}" if charge.card_label else "")


class VoidForm(forms.Form):
    reason = forms.CharField(label="Reason", max_length=500)
    given_back = forms.ChoiceField(label="The balance went back by", required=False)
    reference = forms.CharField(label="Reference", required=False, max_length=200,
                                help_text="Stripe refund or check number, if any.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["given_back"].choices = [("", "Not given back")] + [
            (method.value, "Card, refunded in Stripe" if method == PaymentMethod.CARD else method.label)
            for method in gift_cards.GIVEN_BACK_METHODS
        ]


# The list -----------------------------------------------------------------------


@require_safe
def gift_card_list(request):
    state = request.GET.get("state", "open")
    state = state if state in STATES else "open"
    return render(request, "control/gift_cards.html", {
        "totals": gift_cards.totals(), "cards": gift_cards.cards(state), "state": state, "states": STATES,
    })


@require_POST
def gift_card_find(request):
    card = gift_cards.find(request.POST.get("code", ""))
    if card is None:
        messages.error(request, "No gift card has that code. Check it against the card, letter by letter.")
        return redirect("gift-cards")
    return redirect("gift-card", pk=card.pk)


# Selling ------------------------------------------------------------------------


def sell(request):
    owner = user_is_manager(request.user)
    charges = list(gift_cards.sale_charges())
    initial = {}
    buyer = None
    if request.GET.get("buyer", "").isdigit():
        buyer = Customer.objects.filter(pk=request.GET["buyer"]).first()
        initial["buyer"] = buyer.pk if buyer else None
    if request.GET.get("charge", "").isdigit():
        picked = next((charge for charge in charges if charge.pk == int(request.GET["charge"])), None)
        if picked:
            initial.update(paid_by=f"stripe:{picked.pk}", amount=picked.amount)
    form = SellForm(request.POST or None, owner=owner, charges=charges, initial=initial)
    if request.method == "POST":
        if form.is_valid():
            data = form.cleaned_data
            buyer = data["buyer"]
            paid_by = data["paid_by"]
            charge = form.charges.get(paid_by.removeprefix("stripe:")) if paid_by.startswith("stripe:") else None
            try:
                with_buyer, made = gift_cards.buyer_for(customer=buyer, first_name=data["first_name"],
                                                        last_name=data["last_name"], mobile=data["mobile"])
                card = gift_cards.sell(amount=data["amount"], buyer=with_buyer, method=None if charge else paid_by,
                                       charge=charge, user=request.user, recipient_name=data["recipient_name"],
                                       reference=data["reference"], notes=data["notes"])
            except payments.PaymentError as error:
                form.add_error(None, str(error))
            else:
                note = " A new customer record was made for the buyer." if made else ""
                messages.success(request, f"Sold gift card {card.code} for {payments.dollars(card.amount)}.{note}")
                return redirect("gift-card", pk=card.pk)
        buyer = form.cleaned_data.get("buyer") or buyer
    # Closed, the fold hides nothing: it is open with a note filled in or a problem.
    more_open = any(form.errors.get(name) or form[name].value() for name in ("reference", "notes"))
    return render(request, "control/gift_card_sell.html", {"form": form, "buyer": buyer, "more_open": more_open, "owner": owner,
                                                           "has_charges": bool(charges)},
                  status=400 if request.method == "POST" else 200)


# One card -----------------------------------------------------------------------


@require_safe
def gift_card(request, pk):
    card = get_object_or_404(GiftCard.objects.select_related("buyer", "recipient", "sold_by", "voided_by"), pk=pk)
    charge = StripeCharge.objects.filter(gift_card=card).first()
    return render(request, "control/gift_card.html", {
        "card": card, "history": gift_cards.history(card), "business": business(),
        "is_manager": user_is_manager(request.user), "void_form": VoidForm(), "charge": charge,
        "stripe_refunds": [{**entry, "amount": Decimal(entry["amount"])} for entry in (charge.pending_refunds if charge else [])],
    })


@require_POST
def gift_card_void(request, pk):
    card = get_object_or_404(GiftCard, pk=pk)
    form = VoidForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Give the reason for the void.")
        return redirect("gift-card", pk=card.pk)
    try:
        card = gift_cards.void(card, request.user, form.cleaned_data["reason"],
                               given_back_method=form.cleaned_data["given_back"],
                               given_back_reference=form.cleaned_data["reference"])
    except payments.PaymentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Voided {card.code}, releasing {payments.dollars(card.void_balance)}.")
    return redirect("gift-card", pk=card.pk)


# Redeeming on a job -------------------------------------------------------------


def amounts(card, job):
    """The most the card can pay on the job, and what is left to pay another way."""
    owed = payments.balance(job)
    most = max(min(card.balance, owed), Decimal("0.00"))
    return {"gift_card_most": most, "gift_card_rest": owed - most}


@require_POST
def payment_gift_card(request, pk):
    """"Gift card" on the payment screen: look up the code and show its
    balance, then apply up to it."""
    job = job_of(pk)
    code = request.POST.get("code", "")
    card = gift_cards.find(code)
    # Check balance only looks the card up, whatever else the form holds.
    if card is None:
        context = context_for(request, job, method=PaymentMethod.GIFT_CARD.value)
        context.update(gift_card_code=code, gift_card_error="No gift card has that code. Check it against the card, letter by letter.")
        # htmx draws only an answer that is OK.
        return render(request, "control/payments.html", context, status=200 if request.headers.get("HX-Request") else 400)
    if request.POST.get("apply") == "yes" and not request.POST.get("check"):
        try:
            payment = gift_cards.redeem(job, card, request.POST.get("amount") or None, user=request.user)
        except (payments.PaymentError, ArithmeticError, ValueError) as error:
            message = str(error) if isinstance(error, payments.PaymentError) else "Enter the amount in dollars and cents."
            context = context_for(request, job, method=PaymentMethod.GIFT_CARD.value)
            context.update(gift_card=card, gift_card_code=card.code, gift_card_error=message, **amounts(card, job))
            return render(request, "control/payments.html", context, status=400)
        job.refresh_from_db()
        card.refresh_from_db()
        messages.success(request, f"Took {payments.dollars(payment.amount)} from gift card {card.code}; "
                         f"{payments.dollars(card.balance)} is left on it."
                         + (" The job is paid in full." if job.paid_at else f" {payments.dollars(payments.balance(job))} still owed: take it another way."))
        return redirect(screen(job))
    context = context_for(request, job, method=PaymentMethod.GIFT_CARD.value)
    context.update(gift_card=card, gift_card_code=card.code, **amounts(card, job))
    return render(request, "control/payments.html", context)
