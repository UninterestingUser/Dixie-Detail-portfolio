"""Customer contacts in Quo (customer-contacts-in-quo.md, decision 0174):
a Quo contact match on Alerts, with both versions side by side and the
owner's choices; the customer's Keep out of Quo switch; and the More
screen with the sync's state. Managers only change anything. The control
app holds no Quo key: a choice is recorded here, and the calendar worker
acts on it within a minute."""

from django.conf import settings
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from contacts import status, sync
from contacts.models import QuoContact, QuoMatch
from customers.models import Customer, SecondContact
from staff.authorization import user_is_manager

from .customer_view import customer_part


def record_side(key):
    """The record's side of a match: {key, kind, name, company, numbers,
    emails, customer}, from the database as it is now."""
    kind, _, pk = key.partition(":")
    if kind == "customer":
        customer = Customer.objects.filter(pk=pk).first()
        if customer is None:
            return None
        return {"key": key, "kind": "Customer", "name": str(customer), "company": customer.company, "customer": customer,
                "numbers": [customer.mobile] if customer.mobile else [], "emails": [customer.email] if customer.email else []}
    contact = SecondContact.objects.filter(pk=pk).select_related("customer").first()
    if contact is None:
        return None
    return {"key": key, "kind": f"Second contact of {contact.customer}", "name": contact.name, "company": contact.customer.company,
            "customer": contact.customer, "numbers": [contact.phone], "emails": []}


@require_http_methods(["GET", "POST"])
def quo_match(request, pk):
    match = get_object_or_404(QuoMatch.objects.select_related("contact", "decided_by"), pk=pk)
    is_manager = user_is_manager(request.user)
    if request.method == "POST":
        if not is_manager:
            messages.error(request, "Only a manager can decide a Quo contact match.")
            return redirect("quo-match", pk=pk)
        try:
            sync.decide(match, request.POST.get("choice", ""), request.user, chosen_key=request.POST.get("key", ""))
        except sync.ChoiceError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Saved. The calendar worker acts on it within a minute.")
        return redirect("quo-match", pk=pk)
    if match.kind == QuoMatch.Kind.SHARED:
        records = [side for side in (record_side(key) for key in match.keys) if side]
    else:
        records = [side for side in [record_side(match.contact.key)] if side] if match.contact else []
    customer = Customer.objects.filter(pk=match.customer_id).first()
    return render(request, "control/quo_match.html", {
        "match": match, "records": records, "theirs": match.theirs or {}, "customer": customer,
        "choices": sync.choices_for(match), "is_manager": is_manager,
    })


@require_POST
def keep_out_of_quo(request, pk):
    """The customer's Keep out of Quo switch, managers only."""
    customer = get_object_or_404(Customer, pk=pk)
    if not user_is_manager(request.user):
        messages.error(request, "Only a manager can change \"Keep out of Quo\".")
        return customer_part(pk, "details")
    on = request.POST.get("keep_out_of_quo") == "on"
    if customer.keep_out_of_quo != on:
        customer.keep_out_of_quo = on
        customer._change_reason = "Keep out of Quo: " + ("on" if on else "off")
        customer.save(update_fields=["keep_out_of_quo"])
    messages.success(request, "Nothing about this customer is sent to Quo until you turn it off." if on
                     else "This customer's contacts go to Quo again.")
    return customer_part(pk, "details")


@require_safe
def quo_contacts(request):
    """More, Quo contacts: the setting, the last push, what waits, what
    was given up on and what was sent without something."""
    summary = status.summary()
    failed = QuoContact.objects.filter(status=QuoContact.Status.FAILED).order_by("customer_id")[:50]
    open_matches = QuoMatch.objects.filter(choice="").order_by("created_at")[:50]
    left_out = QuoContact.objects.exclude(left_out="").order_by("customer_id")[:50]
    return render(request, "control/quo_contacts.html", {
        "summary": summary, "setting": settings.QUO_CONTACTS_SYNC, "failed": failed, "open_matches": open_matches,
        "left_out": left_out, "given_up": sync.given_up().count(), "is_manager": user_is_manager(request.user),
    })


@require_POST
def quo_contacts_try_again(request):
    """Try again every contact the worker gave up on, managers only."""
    if not user_is_manager(request.user):
        messages.error(request, "Only a manager can try them again.")
        return redirect("quo-contacts")
    count = sync.try_again()
    messages.success(request, f"{count} contact{'' if count == 1 else 's'} will be tried again within a minute.")
    return redirect("quo-contacts")
