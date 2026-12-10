"""The staff page and the service page: two views of the one authorization
record (decision 0061). Only a manager changes authorizations."""

from decimal import Decimal

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST, require_safe

from geo import census, http

from pricebook.models import Service
from staff.authorization import (
    authorizable_services,
    authorized_service_ids,
    services_for_staff,
    set_authorization,
    staff_for_service,
    user_is_manager,
)
from staff.models import StaffMember


@require_safe
def staff_list(request):
    members = StaffMember.objects.order_by("-active", "name").select_related("user").prefetch_related("authorizations")
    rows = [(member, len(authorized_service_ids(member))) for member in members]
    services = list(authorizable_services())
    return render(request, "control/staff_list.html", {"rows": rows, "service_count": len(services), "services": services})


@require_safe
def staff_member(request, pk):
    member = get_object_or_404(StaffMember, pk=pk)
    context = {"member": member, "rows": services_for_staff(member), "can_edit": user_is_manager(request.user),
               "start_form": StartPointForm()}
    return render(request, "control/staff_member.html", context)


class StartPointForm(forms.Form):
    line1 = forms.CharField(label="Street", max_length=200)
    city = forms.CharField(max_length=100)
    state = forms.CharField(max_length=2, initial="TN")
    zip_code = forms.CharField(label="ZIP code", max_length=10)


@require_POST
def staff_start_point(request, pk):
    """Where this person's drives start (decision 0141), checked with the
    Census geocoder; cleared, the home base. Managers only."""
    member = get_object_or_404(StaffMember, pk=pk)
    if not user_is_manager(request.user):
        raise PermissionDenied
    if request.POST.get("clear") == "yes":
        member.starting_address, member.start_latitude, member.start_longitude = "", None, None
        member.save(update_fields=["starting_address", "start_latitude", "start_longitude"])
        messages.success(request, f"{member}'s drives start at the home base.")
        return redirect("staff-member", pk=pk)
    form = StartPointForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Give the street, city, state and ZIP code.")
        return redirect("staff-member", pk=pk)
    data = form.cleaned_data
    try:
        match = census.geocode(data["line1"], data["city"], data["state"].upper(), data["zip_code"])
    except http.FetchError:
        messages.error(request, "The Census geocoder could not be reached. Try again later.")
        return redirect("staff-member", pk=pk)
    if match is None:
        messages.error(request, "The Census geocoder did not find that address. Check it and try again.")
        return redirect("staff-member", pk=pk)
    member.starting_address = f"{data['line1']}, {data['city']}, {data['state'].upper()} {data['zip_code']}"
    member.start_latitude = Decimal(str(round(match["latitude"], 6)))
    member.start_longitude = Decimal(str(round(match["longitude"], 6)))
    member.save(update_fields=["starting_address", "start_latitude", "start_longitude"])
    messages.success(request, f"{member}'s drives start at {member.starting_address}.")
    return redirect("staff-member", pk=pk)


@require_safe
def service_list(request):
    """The old Services screen's address: the list is on the Staff screen now."""
    return redirect("staff")


@require_safe
def service(request, pk):
    service = get_object_or_404(authorizable_services(), pk=pk)
    context = {"service": service, "rows": staff_for_service(service), "can_edit": user_is_manager(request.user)}
    return render(request, "control/service.html", context)


@require_POST
def authorization_toggle(request, staff_pk, service_pk):
    """Turn one authorization on or off, from either page (htmx swaps the row)."""
    if not user_is_manager(request.user):
        raise PermissionDenied("Only a manager can change authorizations.")
    member = get_object_or_404(StaffMember, pk=staff_pk)
    service = get_object_or_404(Service, pk=service_pk)
    authorized = request.POST.get("authorized") == "on"
    error = ""
    try:
        set_authorization(member, service, authorized, user=request.user)
    except ValueError as problem:
        error = str(problem)
    authorized = member.is_manager or member.authorizations.filter(service=service).exists()
    context = {"member": member, "service": service, "authorized": authorized, "can_edit": True, "error": error}
    template = "control/_toggle_service.html" if request.POST.get("from") == "staff" else "control/_toggle_staff.html"
    return render(request, template, context)
