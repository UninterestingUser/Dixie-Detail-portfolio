"""Addresses, the location and drive-time settings, and sales tax rates.

Every signed-in user can look at the sales tax rates; only a manager
approves a rate, changes a per-state rate, changes the location settings or
approves an out-of-area address. The location settings hold the owner's
home, so only managers see them.
"""

import datetime
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe

from appointments.models import Appointment
from billing import tax_rates
from billing.models import TaxJurisdiction, TaxRate
from billing.tax import rate_on
from customers.models import Address, Customer
from geo import census, http, service_area
from geo.google import GoogleUnavailable, quota_day
from geo.models import ApiUsage, LocationSettings
from geo.verification import PLACE_FIELDS, VerificationError, address_from_place, apply_place, verify_by_hand, verify_typed
from staff.authorization import user_is_manager

from .customer_view import customer_part
from .forms import AddressForm, ApproveRateForm, LocationSettingsForm, StateRateForm
from .templatetags.control import percent


def require_manager(request, what):
    if not user_is_manager(request.user):
        raise PermissionDenied(f"Only a manager can {what}.")


def verification_text(address):
    """How the address was verified, with who set a location by hand."""
    if not address.verified:
        return "Not verified"
    if address.verification == Address.Verification.BY_HAND and address.verified_by:
        who = address.verified_by.get_full_name() or address.verified_by.get_username()
        return f"Verified (location set by hand by {who})"
    return f"Verified ({address.get_verification_display()})"


def address_summary(address, rate=None):
    """One line on how an address verified and what tax and area it gets,
    with the tax rate when it is given."""
    parts = [verification_text(address)]
    if address.county:
        parts.append(f"{address.county} County")
    if address.tax_jurisdiction:
        parts.append(f"tax: {address.tax_jurisdiction.name}" + (f" {percent(rate.combined_rate)}%" if rate else ""))
    parts.append(service_area.check(address).reason)
    return ", ".join(parts)


# Address suggestions (decision 0168): the browser asks Google's Places
# Autocomplete (New) with the control app's own browser key, and a picked
# suggestion's place ID and session token come here. The server looks the
# place up with its own key, counted against the control app's share of the
# Place Details cap, and keeps the answer in the session so saving the
# address needs no second lookup.
PICKED = "picked_places"
KEEP_PICKED = 5
SUGGESTIONS_DOWN = "Address suggestions are unavailable right now. Type the address."


def suggestions_ready():
    """Whether the address screens can offer Google's suggestions: the
    browser key and the server key are set and today's Place Details cap is
    not reached."""
    if not settings.GOOGLE_MAPS_CONTROL_KEY or not settings.GOOGLE_MAPS_SERVER_KEY:
        return False
    usage = ApiUsage.objects.filter(api=ApiUsage.Api.PLACE_DETAILS, day=quota_day()).first()
    return usage is None or usage.calls < LocationSettings.get().place_details_daily_cap


def places_context():
    """What a screen with an address needs for Google's suggestions."""
    return {"suggestions": suggestions_ready(), "places_key": settings.GOOGLE_MAPS_CONTROL_KEY}


@require_POST
def address_place(request, customer_pk=None):
    """Look up the suggestion picked on a screen with an address: its parts
    for the form, and how it verifies. Price & book and New customer have no
    customer yet (decision 0180)."""
    customer = get_object_or_404(Customer, pk=customer_pk) if customer_pk else None
    place_id = request.POST.get("place_id", "")
    try:
        picked = address_from_place(customer, place_id, request.POST.get("session_token", ""), public=False)
    except GoogleUnavailable:
        return JsonResponse({"error": SUGGESTIONS_DOWN, "down": True}, status=503)
    except VerificationError as error:
        return JsonResponse({"error": str(error)}, status=422)
    except ValueError:
        return JsonResponse({"error": "That suggestion could not be read. Type the address."}, status=400)
    kept = request.session.get(PICKED, {})
    kept.pop(place_id, None)
    kept[place_id] = {name: str(getattr(picked, name)) for name in PLACE_FIELDS}
    request.session[PICKED] = dict(list(kept.items())[-KEEP_PICKED:])
    return JsonResponse({
        **{name: getattr(picked, name) for name in ("line1", "line2", "city", "state", "zip_code")},
        "place_id": place_id,
        "summary": f"{address_summary(picked, rate_on(picked.tax_jurisdiction, timezone.localdate()) if picked.tax_jurisdiction else None)}.",
    })


def kept_place(session, place_id, **typed):
    """The kept lookup of a suggestion picked in this session, if the parts
    typed are still as it gave them, or None."""
    parts = session.get(PICKED, {}).get(place_id or "")
    if parts is None or any((value or "").strip().casefold() != parts[name].strip().casefold() for name, value in typed.items()):
        return None
    return parts


def picked_place(request, data):
    """The kept lookup of the suggestion picked on this form, if the street,
    city, state and ZIP code are still as it gave them. A unit or apartment
    may be added; any other change makes it a typed address again."""
    parts = kept_place(request.session, data.get("place_id"), **{name: data.get(name) for name in ("line1", "city", "state", "zip_code")})
    return {**parts, "line2": (data.get("line2") or "").strip()} if parts else None


def more_open(form):
    """Whether an address form's More fold starts open: it holds a problem,
    or something already filled in."""
    names = ("line2", "notes", "by_hand", "location", "hand_county", "approved_out_of_area")
    wrong = form.is_bound and form.errors and (form.non_field_errors() or any(form.errors.get(name) for name in names))
    return bool(wrong or any(form[name].value() for name in names))


def verify_form(request, form, address):
    """Verify the address of a valid AddressForm (not saved): as the picked
    suggestion, by its hand location, or as typed. The reason for its
    history; a problem goes on the form."""
    data = form.cleaned_data
    picked = None if data["by_hand"] else picked_place(request, data)
    if data["by_hand"]:
        verify_by_hand(address, *data["point"], user=request.user, county=data["hand_county"].strip())
        return "Location set by hand in the control app"
    if picked is not None:
        apply_place(address, picked, data["place_id"])
        return "Picked from Google's address suggestions in the control app"
    if form.parts_changed() or not address.verified or address.verification == Address.Verification.BY_HAND:
        try:
            outcome = verify_typed(address)
        except http.FetchError:
            form.add_error(None, "The Census geocoder could not be reached. Try again in a minute, or set the location by hand.")
        else:
            if not outcome.matched:
                form.add_error(None, f"Neither the Census geocoder nor Google found this address ({outcome.reason}). "
                                     "Check the street, city and ZIP code, or set the location by hand.")
    return "Saved in the control app"


def has_past_jobs(address):
    """Whether any job, not canceled, was done or due at the address before now."""
    return address.pk is not None and Appointment.objects.filter(service_address=address, scheduled_start__lt=timezone.now()).exclude(
        status=Appointment.Status.CANCELED
    ).exists()


def address_form(request, customer_pk=None, pk=None):
    if pk:
        address = get_object_or_404(Address.objects.select_related("customer"), pk=pk)
        customer = address.customer
    else:
        customer = get_object_or_404(Customer, pk=customer_pk)
        address = Address(customer=customer, state=service_area.home_state())
    can_approve = user_is_manager(request.user)
    form = AddressForm(request.POST or None, instance=address, can_approve=can_approve)
    if request.method == "POST" and form.is_valid():
        address = form.save(commit=False)
        reason = verify_form(request, form, address)
        if not form.errors:
            address._change_reason = reason
            address.save()
            messages.success(request, f"Saved {address}. {address_summary(address)}.")
            if address.tax_needs_check:
                messages.warning(request, f"Check the sales tax: {address.tax_note}")
            return customer_part(customer.pk, "details")
    context = {
        "form": form, "customer": customer, "address": address if address.pk else None,
        **places_context(), "more_open": more_open(form),
        "past_jobs": has_past_jobs(address),
    }
    return render(request, "control/address_form.html", context)


def month_usage(day):
    """This month's call counts per outside service, Pacific dates."""
    first = day.replace(day=1)
    totals = {row["api"]: row for row in ApiUsage.objects.filter(day__gte=first, day__lte=day).values("api").annotate(
        calls=Sum("calls"), refused=Sum("refused"), public_calls=Sum("public_calls"))}
    today = {usage.api: usage for usage in ApiUsage.objects.filter(day=day)}
    settings = LocationSettings.get()
    caps = {
        ApiUsage.Api.PLACE_DETAILS: settings.place_details_daily_cap,
        ApiUsage.Api.TEXT_SEARCH: settings.text_search_daily_cap,
        ApiUsage.Api.ROUTES: settings.routes_daily_cap,
    }
    return [
        {
            "label": label,
            "month": totals.get(api, {}).get("calls", 0),
            "refused": totals.get(api, {}).get("refused", 0),
            "today": getattr(today.get(api), "calls", 0),
            "cap": caps.get(api),
            # The website's public share, for Place Details (decision 0115).
            "public_today": getattr(today.get(api), "public_calls", 0) if api == ApiUsage.Api.PLACE_DETAILS else None,
            "public_cap": settings.place_details_public_daily_cap if api == ApiUsage.Api.PLACE_DETAILS else None,
        }
        for api, label in ApiUsage.Api.choices
    ]


def location_settings(request):
    require_manager(request, "see or change the location settings")
    settings = LocationSettings.get()
    form = LocationSettingsForm(request.POST or None, instance=settings)
    if request.method == "POST" and form.is_valid():
        settings = form.save(commit=False)
        data = form.cleaned_data
        if form.home_changed() and data["home_latitude"] is None and settings.home_line1:
            try:
                match = census.geocode(settings.home_line1, settings.home_city, settings.home_state, settings.home_zip_code)
            except http.FetchError:
                match = None
                form.add_error(None, "The Census geocoder could not be reached. Try again, or give the coordinates.")
            else:
                if match is None:
                    form.add_error(None, "The Census geocoder did not find the home base. Check it, or give the coordinates.")
                else:
                    settings.home_latitude = Decimal(str(round(match["latitude"], 6)))
                    settings.home_longitude = Decimal(str(round(match["longitude"], 6)))
        if not form.errors:
            settings._change_reason = "Changed in the control app"
            settings.save()
            messages.success(request, "Saved the location settings.")
            return redirect("location-settings")
    day = quota_day()
    context = {"form": form, "settings": settings, "usage": month_usage(day), "month": day}
    return render(request, "control/location_settings.html", context)


@require_safe
def sales_tax(request):
    today = timezone.localdate()
    jurisdictions = TaxJurisdiction.objects.order_by("state", "county", "kind", "name")
    five = {service_area.county_key(county) for county in service_area.counties()}
    rows = [{"jurisdiction": j, "rate": rate_on(j, today), "has_boundary": hasattr(j, "boundary")} for j in jurisdictions]
    pending = TaxRate.objects.filter(approved_at__isnull=True, rejected_at__isnull=True).select_related("jurisdiction")
    context = {
        "service_area_rows": [row for row in rows if row["jurisdiction"].kind != TaxJurisdiction.Kind.STATE and service_area.county_key(row["jurisdiction"].county) in five],
        "other_rows": [row for row in rows if row["jurisdiction"].kind != TaxJurisdiction.Kind.STATE and service_area.county_key(row["jurisdiction"].county) not in five],
        "state_rows": [row for row in rows if row["jurisdiction"].kind == TaxJurisdiction.Kind.STATE],
        "pending": [{"rate": rate, "current": rate_on(rate.jurisdiction, today), "form": ApproveRateForm(prefix=f"r{rate.pk}", initial={"effective_from": rate.effective_from})} for rate in pending],
        "flagged": Address.objects.filter(tax_needs_check=True, active=True).select_related("customer", "tax_jurisdiction"),
        "state_form": StateRateForm(initial={"effective_from": today}),
        "can_edit": user_is_manager(request.user),
    }
    return render(request, "control/sales_tax.html", context)


@require_POST
def rate_approve(request, pk):
    require_manager(request, "approve a sales tax rate")
    rate = get_object_or_404(TaxRate.objects.select_related("jurisdiction"), pk=pk)
    form = ApproveRateForm(request.POST, prefix=f"r{rate.pk}")
    if not form.is_valid():
        messages.error(request, "Give the date the new rate takes effect.")
        return redirect("sales-tax")
    try:
        tax_rates.approve_rate(rate, form.cleaned_data["effective_from"], request.user)
    except tax_rates.RateError as error:
        messages.error(request, str(error))
        return redirect("sales-tax")
    start = timezone.make_aware(datetime.datetime.combine(rate.effective_from, datetime.time()))
    booked = Appointment.objects.filter(
        status=Appointment.Status.BOOKED, scheduled_start__gte=start, service_address__tax_jurisdiction=rate.jurisdiction
    ).count()
    messages.success(
        request,
        f"Approved {percent(rate.combined_rate)}% for {rate.jurisdiction} from {rate.effective_from:%B %-d, %Y}."
        + (f" {booked} booked job(s) there on or after that day will be taxed at the new rate; their price before tax does not change." if booked else ""),
    )
    return redirect("sales-tax")


@require_POST
def rate_reject(request, pk):
    require_manager(request, "reject a sales tax rate")
    rate = get_object_or_404(TaxRate.objects.select_related("jurisdiction"), pk=pk)
    try:
        tax_rates.reject_rate(rate, request.user)
    except tax_rates.RateError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Rejected the new rate for {rate.jurisdiction}. The current rate stays.")
    return redirect("sales-tax")


@require_POST
def state_rate(request, pk):
    require_manager(request, "change a per-state rate")
    jurisdiction = get_object_or_404(TaxJurisdiction, pk=pk)
    form = StateRateForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Give a rate from 0 to 20 percent and the date it takes effect.")
        return redirect("sales-tax")
    try:
        rate = tax_rates.set_state_rate(jurisdiction, form.cleaned_data["percent"], form.cleaned_data["effective_from"], request.user)
    except tax_rates.RateError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"{jurisdiction} is taxed at {percent(rate.state_rate)}% from {rate.effective_from:%B %-d, %Y}.")
    return redirect("sales-tax")
