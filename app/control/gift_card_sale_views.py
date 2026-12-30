"""Selling a gift card (decisions 0146 and 0199): the form, then its payment.

- The form asks for the buyer (a customer, or a name and phone number) and
  the recipient, all optional (decision 0200), the channel the sale came by, and the type of sale. Cash value takes the amount. Full
  service takes the vehicle, by its model or its type, the service, the
  condition and the add-ons with Price & book's code, and shows the price
  the server works out; it is never typed.
- Payment is laid out as a job's payment screen: Tap to Pay, the pay link
  texted or as a QR code, or a method recorded by hand, for the whole
  amount; anything over it is the tip (decision 0201). The gift card and its code are made when it is paid
  (billing.gift_cards.pay_sale), and its own screen opens then.
"""

from django import forms
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe

from billing import gift_cards, payments, receipts
from billing.methods import OWNER_ONLY_METHODS, PaymentMethod
from billing.models import GiftCard, GiftCardSale, StripeCharge
from core.fields import normalize_phone
from customers.models import Customer
from pricebook.pricing import BookedByQuote, NotPriced, PricingError
from staff.authorization import user_is_manager

from .availability_views import Search
from .forms import PhoneInput
from .payment_views import METHOD_CHIPS, MONEY, qr_screen, typed_amount

CASH, FULL = GiftCard.Kind.CASH_VALUE.value, GiftCard.Kind.FULL_SERVICE.value
VEHICLE_WAYS = [("model", "Year, make, model"), ("type", "Vehicle type")]


class SellForm(forms.Form):
    buyer = forms.ModelChoiceField(queryset=Customer.objects.all(), required=False, widget=forms.HiddenInput)
    first_name = forms.CharField(required=False, max_length=100, widget=forms.TextInput(attrs={"aria-label": "Buyer first name", "placeholder": "First"}))
    last_name = forms.CharField(required=False, max_length=100, widget=forms.TextInput(attrs={"aria-label": "Buyer last name", "placeholder": "Last"}))
    mobile = forms.CharField(label="Buyer phone number", required=False, max_length=30, widget=PhoneInput(),
                             help_text="Optional. A number on record is that customer.")
    recipient_name = forms.CharField(label="For", required=False, max_length=150, help_text="The recipient, if any. They aren't texted.")
    channel = forms.ChoiceField(label="Channel", required=False, choices=GiftCard.Channel.choices, widget=forms.RadioSelect)
    channel_other = forms.CharField(label="Where", required=False, max_length=100, help_text="Such as Facebook Messenger.")
    kind = forms.ChoiceField(label="Type of sale", choices=[(FULL, "Full service"), (CASH, "Cash value")], widget=forms.RadioSelect,
                             error_messages={"required": "Pick the type of sale."})
    amount = forms.DecimalField(label="Amount", required=False, help_text="Tax included.",
                                **{**MONEY, "min_value": gift_cards.SMALLEST, "max_value": gift_cards.LARGEST})
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def clean_mobile(self):
        return normalize_phone(self.cleaned_data["mobile"])

    def clean(self):
        data = super().clean()
        if data.get("kind") == FULL:
            # Not on the screen, and never read: the price is worked out.
            self.errors.pop("amount", None)
        if data.get("kind") == CASH and data.get("amount") is None and "amount" not in self.errors:
            self.add_error("amount", "Enter the amount.")
        return data


class WorkSearch(Search):
    """Price & book's choices for a gift card: the vehicle, the service, the
    condition and the add-ons, without an address, a crew or days, priced as
    a gift card sale (billing.gift_cards.price_work)."""

    def __init__(self, params, way):
        params = params.copy()
        params["by_class"] = "1" if way == "type" else ""
        if way == "type":
            for key in ("year", "make", "model"):
                params.pop(key, None)
        self.work = None
        super().__init__(params)
        if self.vehicle_class is not None and not self.services:
            # Every service of this class is priced by hand.
            self.custom = True

    def find_address(self):
        pass

    def price(self):
        try:
            self.work = gift_cards.price_work(self.service, self.vehicle_class, self.size_variant, self.level, self.chosen_add_ons,
                                              self.params.get("promotion", ""), self.params.get("promotion_auto", ""))
        except (BookedByQuote, NotPriced):
            self.custom = True
        except (PricingError, payments.PaymentError) as error:
            self.errors.append(str(error))
        else:
            self.job, self.promotion_row = self.work.job, self.work.row

    @property
    def vehicle_words(self):
        """"2021 Toyota Highlander", when it was given by its model."""
        return " ".join(str(part) for part in (self.year, self.make, self.model) if part) if self.model else ""


def work_context(values):
    """What the type of sale shows, from what is picked so far."""
    kind = values.get("kind", "")
    way = values.get("vehicle_by") if values.get("vehicle_by") in dict(VEHICLE_WAYS) else "model"
    return {"kind": kind, "vehicle_by": way, "vehicle_ways": VEHICLE_WAYS, "search": WorkSearch(values, way) if kind == FULL else None}


def picked_charge(values):
    """The unmatched Stripe payment the sale is for, from Stripe payments."""
    pk = values.get("charge", "")
    return next((charge for charge in gift_cards.sale_charges() if str(charge.pk) == pk), None)


def sell(request):
    if request.method == "POST" and request.POST.get("part"):
        form = SellForm(initial=request.POST.dict())
        return render(request, "control/_gift_card_work.html", {"form": form, **work_context(request.POST)})
    initial, buyer = {}, None
    charge = picked_charge(request.POST if request.method == "POST" else request.GET)
    if request.GET.get("buyer", "").isdigit():
        buyer = Customer.objects.filter(pk=request.GET["buyer"]).first()
        initial["buyer"] = buyer.pk if buyer else None
    if charge is not None:
        initial.update(kind=CASH, amount=charge.amount)
    form = SellForm(request.POST or None, initial=initial)
    context = work_context(request.POST if request.method == "POST" else initial)
    if request.method == "POST":
        if form.is_valid() and (made := start(request, form, context["search"])):
            return redirect(made)
        buyer = form.cleaned_data.get("buyer") or buyer
    return render(request, "control/gift_card_sell.html", {"form": form, "buyer": buyer, "charge": charge, **context},
                  status=400 if request.method == "POST" else 200)


def start(request, form, search):
    """The sale the form asks for, or None with the problem on the form."""
    data = form.cleaned_data
    fields = {"user": request.user, "recipient_name": data["recipient_name"], "notes": data["notes"],
              "channel": data["channel"], "channel_other": data["channel_other"]}
    if data["kind"] == FULL:
        if search.custom:
            form.add_error(None, "No set price. Use Cash value instead.")
        elif search.work is None:
            form.add_error(None, search.errors[0] if search.errors else "Pick the vehicle and service.")
        elif request.POST.get("shown_total") not in (None, "", str(search.work.total)):
            # The price moved since the screen was drawn, such as a sale ending at midnight.
            form.add_error(None, f"The price is now {payments.dollars(search.work.total)}. Check it, then take the payment.")
        if form.non_field_errors():
            return None
        fields.update(work=search.work, vehicle_words=search.vehicle_words)
    else:
        fields["amount"] = data["amount"]
    try:
        buyer, made = gift_cards.buyer_for(customer=data["buyer"], first_name=data["first_name"], last_name=data["last_name"], mobile=data["mobile"])
        sale = gift_cards.start_sale(buyer=buyer, typed_buyer=(data["first_name"], data["last_name"], data["mobile"]), **fields)
    except payments.PaymentError as error:
        form.add_error(None, str(error))
        return None
    if made:
        messages.success(request, "A new customer record was made for the buyer.")
    return payments.payment_screen(sale)


# Payment --------------------------------------------------------------------------


class RecordForm(forms.Form):
    method = forms.ChoiceField(label="Method", error_messages={"required": "Pick how the buyer paid."})
    received = forms.DecimalField(label="Received", widget=forms.NumberInput(attrs={"inputmode": "decimal", "step": "0.01"}),
                                  error_messages={"required": "Enter what you received."}, **MONEY)
    reference = forms.CharField(label="Reference", required=False, max_length=200)

    def __init__(self, *args, owner=False, sale=None, **kwargs):
        super().__init__(*args, initial={"received": sale.amount}, **kwargs)
        # What is the card's and what is the tip shows as it is typed.
        self.fields["received"].widget.attrs.update({
            "hx-get": reverse("gift-card-sale-split", args=[sale.pk]), "hx-trigger": "input changed delay:300ms",
            "hx-target": "#payment-split", "aria-describedby": "payment-split",
        })
        self.fields["method"].choices = [(method.value, method.label) for method in gift_cards.SALE_METHODS
                                         if owner or method not in OWNER_ONLY_METHODS]


def sale_of(pk):
    return get_object_or_404(GiftCardSale.objects.select_related("buyer", "service", "vehicle_class", "size_variant", "gift_card"), pk=pk)


def screen(sale):
    return payments.payment_screen(sale)


def offer_context(sale):
    wait = payments.active_wait(sale)
    found = payments.offer(wait)
    return {"sale": sale, "wait": wait, "offer": found, "offer_text": payments.offer_text(found, sale) if found else ""}


def context_for(request, sale, form=None):
    owner = user_is_manager(request.user)
    form = form or RecordForm(owner=owner, sale=sale)
    offered, picked = {value for value, _ in form.fields["method"].choices}, form["method"].value()
    picked = picked if picked in offered else PaymentMethod.CASH.value
    return {
        **offer_context(sale), "form": form, "owner": owner, "pay_url": payments.pay_url(payments.pay_link(sale)),
        "methods": [{"value": method.value, "label": label, "picked": method.value == picked} for method, label in METHOD_CHIPS.items() if method.value in offered],
        "text_refused": receipts.text_refused(sale), "split_words": gift_cards.received_words(sale, typed_amount(form["received"].value())),
        "charges": [{"charge": charge, "tip": charge.amount - sale.amount} for charge in gift_cards.sale_charges() if charge.amount >= sale.amount],
    }


def sold(request, card):
    tip = f", with a {payments.dollars(card.sale_tip)} tip" if card.sale_tip else ""
    messages.success(request, f"Sold a gift card for {payments.dollars(card.amount)}{tip}.")
    return redirect("gift-card", pk=card.pk)


@require_safe
def sale(request, pk):
    found = sale_of(pk)
    if found.is_paid:
        return redirect("gift-card", pk=found.gift_card_id)
    return render(request, "control/gift_card_sale.html", context_for(request, found))


@require_POST
def record(request, pk):
    found = sale_of(pk)
    form = RecordForm(request.POST, owner=user_is_manager(request.user), sale=found)
    if form.is_valid():
        try:
            return sold(request, gift_cards.pay_sale(found, method=form.cleaned_data["method"], received=form.cleaned_data["received"], user=request.user,
                                                       reference=form.cleaned_data["reference"]))
        except payments.PaymentError as error:
            if sale_of(pk).is_paid:
                messages.error(request, str(error))
                return redirect(screen(found))
            form.add_error(None, str(error))
    return render(request, "control/gift_card_sale.html", context_for(request, found, form), status=400)


@require_safe
def split(request, pk):
    """The card's part and the tip of the amount typed, to show under it."""
    return HttpResponse(gift_cards.received_words(sale_of(pk), typed_amount(request.GET.get("received"))), content_type="text/plain; charset=utf-8")


@require_POST
def match(request, pk, charge_pk):
    """Confirm a Stripe payment, offered or picked from the list, is this sale's."""
    found, charge = sale_of(pk), get_object_or_404(StripeCharge, pk=charge_pk)
    try:
        return sold(request, gift_cards.pay_sale(found, charge=charge, user=request.user))
    except payments.PaymentError as error:
        messages.error(request, str(error))
        return redirect(screen(found))


@require_POST
def tap_to_pay(request, pk):
    found = sale_of(pk)
    if request.POST.get("stop") == "yes":
        payments.end_waits(found)
        messages.success(request, "Stopped waiting for a Tap to Pay payment.")
        return redirect(screen(found))
    try:
        wait = payments.start_wait(found, request.user)
    except payments.PaymentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Take {payments.dollars(wait.balance)}, plus any tip, in Stripe's app, then confirm it here.")
    return redirect(screen(found))


@require_safe
def offer(request, pk):
    """The Tap to Pay offer, for the screen to check every few seconds."""
    return render(request, "control/_payment_offer.html", offer_context(sale_of(pk)))


@require_POST
def text_link(request, pk):
    found = sale_of(pk)
    refused = receipts.text_refused(found)
    try:
        if refused:
            raise payments.PaymentError(f"{refused}, so no link was texted.")
        payments.text_pay_link(found, request.user)
    except payments.PaymentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Payment link queued. Texts shows when it goes.")
    return redirect(screen(found))


@require_safe
def qr(request, pk):
    found = sale_of(pk)
    if found.is_paid:
        return redirect("gift-card", pk=found.gift_card_id)
    return qr_screen(request, payments.pay_url(payments.pay_link(found)), "Payment link", balance=found.amount, back=screen(found))


@require_POST
def delete(request, pk):
    try:
        gift_cards.delete_sale(sale_of(pk))
    except payments.PaymentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Sale deleted. Its payment link is closed.")
    return redirect("gift-cards")
