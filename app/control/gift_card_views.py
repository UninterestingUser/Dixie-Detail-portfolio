"""Gift cards in the control app (decisions 0146 and 0199).

- Account, Gift cards: the total outstanding (a liability), the cards by
  state, and finding one by its code.
- Selling is in gift_card_sale_views; unpaid sales are listed here. The card
  screen shows the code, what the card is for and the business's details, to
  show, copy or print. Nothing is texted to the recipient, who hasn't
  consented.
- Using one: "Gift card" on a job's payment screen takes a code, shows its
  balance, or what a Full service card covers beside what the job is, and
  uses it.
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
from billing.methods import PaymentMethod
from billing.models import GiftCard, StripeCharge
from staff.authorization import user_is_manager

from .payment_views import context_for, job_of, screen

STATES = {"open": "Open", "used": "Used", "voided": "Voided", "": "All"}


def business():
    """The business's name, phone, website and mailing address, for the card."""
    facts = yaml.safe_load((settings.DATA_DIR / "business.yaml").read_text())
    return {"name": facts["trading_name"], "phone": facts["phone"]["number"], "website": facts["website"],
            "website_name": facts["website"].removeprefix("https://").removesuffix("/"), "mailing": facts["mailing_address"]}


class VoidForm(forms.Form):
    reason = forms.CharField(label="Reason", max_length=500)
    given_back = forms.ChoiceField(label="Given back by", required=False)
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
        "totals": gift_cards.totals(), "cards": gift_cards.cards(state), "sales": gift_cards.unpaid_sales(), "state": state, "states": STATES,
    })


@require_POST
def gift_card_find(request):
    card = gift_cards.find(request.POST.get("code", ""))
    if card is None:
        messages.error(request, "No gift card has that code. Check it letter by letter.")
        return redirect("gift-cards")
    return redirect("gift-card", pk=card.pk)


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


def card_context(request, job, card, *, how="", reason="", error=""):
    """The payment screen with the card looked up. A Full service card not
    used yet shows what it covers beside what the job is (decision 0199)."""
    context = context_for(request, job, method=PaymentMethod.GIFT_CARD.value)
    context.update(gift_card=card, gift_card_code=card.code, gift_card_error=error, how=how, gift_card_reason=reason, **amounts(card, job))
    if gift_cards.is_whole(card) and context["bill"].balance > 0:
        fit = gift_cards.fit(job, card)
        left, refused = gift_cards.preview(job, card)
        context.update(fit=fit, cover_left=left, cover_refused=refused, fit_refused=bool(fit.matches and refused))
    return context


@require_POST
def payment_gift_card(request, pk):
    """"Gift card" on the payment screen: look up the code and show its
    balance or what it covers, then use it (billing.gift_cards.use)."""
    job = job_of(pk)
    code = request.POST.get("code", "")
    card = gift_cards.find(code)
    # Check balance only looks the card up, whatever else the form holds.
    if card is None:
        context = context_for(request, job, method=PaymentMethod.GIFT_CARD.value)
        context.update(gift_card_code=code, gift_card_error="No gift card has that code. Check it letter by letter.")
        # htmx draws only an answer that is OK.
        return render(request, "control/payments.html", context, status=200 if request.headers.get("HX-Request") else 400)
    if request.POST.get("apply") == "yes" and not request.POST.get("check"):
        how, reason = request.POST.get("how", ""), request.POST.get("reason", "")
        try:
            payment = gift_cards.use(job, card, how=how, reason=reason, amount=request.POST.get("amount") or None, user=request.user)
        except (payments.PaymentError, ArithmeticError, ValueError) as error:
            message = str(error) if isinstance(error, payments.PaymentError) else "Enter the amount in dollars and cents."
            return render(request, "control/payments.html", card_context(request, job, card, how=how, reason=reason, error=message), status=400)
        job.refresh_from_db()
        card.refresh_from_db()
        messages.success(request, f"Took {payments.dollars(payment.amount)} from {card.code}. {payments.dollars(card.balance)} left."
                         + (" The job is paid in full." if job.paid_at else f" {payments.dollars(payments.balance(job))} still owed."))
        return redirect(screen(job))
    return render(request, "control/payments.html", card_context(request, job, card))
