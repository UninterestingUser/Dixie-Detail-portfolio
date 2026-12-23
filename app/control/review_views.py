"""Customer matches, the differences quiet matching found
(returning-customers.md, decision 0156; the review queue before): each
difference between a website booking and the customer record it matched on
a card, booked beside on record, with its choices; and moving the whole
booking to a new customer, which asks once more. Every choice is logged
on the flag, with who and when (customers.matching.resolve)."""

from django.contrib import messages
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST, require_safe

from appointments.models import Appointment, MatchFlag
from customers import matching
from customers.models import Customer


@require_safe
def match_reviews(request):
    """Every job with a difference still open, newest first."""
    jobs = (
        Appointment.objects.annotate(open_flags=Count("match_flags", filter=Q(match_flags__resolution="")), flagged_at=Max("match_flags__created_at"))
        .filter(open_flags__gt=0).select_related("customer", "vehicle").order_by("-flagged_at")
    )
    from contacts.models import QuoMatch

    matches = list(QuoMatch.objects.filter(choice=""))
    customers = Customer.objects.in_bulk([match.customer_id for match in matches])
    return render(request, "control/match_reviews.html", {
        "jobs": jobs, "quo_matches": [(match, customers.get(match.customer_id)) for match in matches],
    })


def flag_rows(appointment):
    rows = []
    for flag in appointment.match_flags.select_related("booked_address", "booked_vehicle", "resolved_by").order_by("created_at", "id"):
        # Move to a new customer is for the whole booking, under the cards.
        actions = [action for action in matching.actions_for(flag) if action[0] != MatchFlag.Resolution.MOVE_TO_NEW_CUSTOMER]
        rows.append({
            "flag": flag,
            "record": [str(item) for item in matching.choices_of(flag)] if flag.record_choices else flag.record_value.splitlines(),
            "choices": matching.choices_of(flag) if flag.field == MatchFlag.Field.VEHICLE else [],
            "actions": actions,
            "needs_pick": any(needs_pick for _, _, needs_pick in actions),
        })
    return rows


@require_safe
def match_review(request, pk):
    appointment = get_object_or_404(Appointment.objects.select_related("customer", "vehicle", "service_address"), pk=pk)
    rows, intake = flag_rows(appointment), appointment.intake or {}
    return render(request, "control/match_review.html", {
        "appointment": appointment,
        "rows": rows,
        "open_flag": next((row["flag"] for row in rows if row["flag"].is_open), None),
        "new_name": " ".join(filter(None, [intake.get("first_name") or appointment.customer.first_name, intake.get("last_name")])),
        "intake": intake,
        "pricing": pricing_offer(appointment),
    })


def pricing_offer(appointment):
    """Once the match is settled, a pending customer pricing to apply
    (decision 0171): {old, new} totals before tax, or None."""
    from pricebook import customer_pricing

    if not appointment.customer_pricing_pending or appointment.match_flags.filter(resolution="").exists():
        return None
    prices = customer_pricing.new_price(appointment)
    if prices is None:
        return None
    return {"old": prices[0], "new": prices[1], "same": prices[0] == prices[1]}


@require_POST
def match_pricing(request, pk):
    """Apply the customer's pricing to a settled website booking, or keep
    the website price."""
    from pricebook import customer_pricing

    appointment = get_object_or_404(Appointment, pk=pk)
    if appointment.match_flags.filter(resolution="").exists():
        messages.error(request, "Settle the customer match first.")
    elif request.POST.get("choice") == "apply":
        changed = customer_pricing.apply_to_website_booking(appointment, "Customer pricing applied after the customer match")
        messages.success(request, "Customer pricing applied. Nothing was texted to the customer." if changed
                         else "The customer's pricing doesn't change this job's price.")
    else:
        appointment.customer_pricing_pending = False
        appointment.save(update_fields=["customer_pricing_pending"])
        messages.success(request, "Kept the website price.")
    return redirect("customer-match", pk=pk)


@require_POST
def match_resolve(request, pk):
    flag = get_object_or_404(MatchFlag.objects.select_related("appointment", "customer"), pk=pk)
    resolution = request.POST.get("resolution", "")
    try:
        result = matching.resolve(flag, resolution, request.user, choice=request.POST.get("choice"))
    except matching.ResolveError as error:
        messages.error(request, str(error))
    else:
        if resolution == MatchFlag.Resolution.MOVE_TO_NEW_CUSTOMER:
            messages.success(request, f"Moved the booking to a new customer, {result}.")
        else:
            messages.success(request, f"{flag.get_field_display()}: {flag.resolution_note}.")
    return redirect("customer-match", pk=flag.appointment_id)
