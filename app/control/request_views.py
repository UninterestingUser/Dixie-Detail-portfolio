"""Website requests in the control app (control-app.md,
handling-website-bookings.md): quote requests with their photos (decision
0099), offline "request a time" forms (decision 0100) and a second vehicle
the same day. Each is priced, booked into a time through the availability
check, or declined with a reason (publicapi.decisions). The photos are
served only here, to a signed-in user over the tailnet; no public endpoint
ever returns one."""

import datetime
from decimal import Decimal
from functools import lru_cache

import yaml
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe

from appointments import booking
from billing.tax import tax_line
from core import formats
from core.scheduling import format_minutes
from customers.models import Consent
from geo.drive import drive_time, estimate
from geo.models import LocationSettings
from pricebook.models import PricebookVersion
from pricebook.pricing import PricingError
from publicapi import decisions
from publicapi.models import QuotePhoto, QuoteRequest, SecondVehicleRequest, TimeRequest
from publicapi.photos import path_of
from scheduling import availability
from scheduling.models import CONTROL_APP
from staff.authorization import user_is_manager

from .blocked_time import rule_text
from . import request_view
from .open_days import Picked, day_batch, parse_day
from .request_forms import BookTimeForm, DeclineForm, HandPriceForm, OfflineBookForm


@lru_cache
def business_phone():
    return yaml.safe_load((settings.DATA_DIR / "business.yaml").read_text())["phone"]["number"]


def require_manager(request, what):
    if not user_is_manager(request.user):
        raise PermissionDenied(f"Only a manager can {what}.")


@require_safe
def requests(request):
    show_all = request.GET.get("show") == "all"
    quote_requests = QuoteRequest.objects.select_related("customer", "vehicle_class", "service", "service_address").prefetch_related("photos")
    time_requests = TimeRequest.objects.select_related("customer", "quote")
    second = SecondVehicleRequest.objects.select_related("customer", "vehicle")
    if not show_all:
        quote_requests = quote_requests.filter(status__in=[QuoteRequest.Status.NEW, QuoteRequest.Status.REPLIED])
        time_requests = time_requests.filter(status=TimeRequest.Status.NEW)
        second = second.filter(status=SecondVehicleRequest.Status.NEW)
    return render(request, "control/requests.html", {
        "quote_requests": quote_requests[:200], "time_requests": time_requests[:200], "second_vehicle_requests": second[:200],
        "show_all": show_all,
    })


# Shared pieces ------------------------------------------------------------------


def drive_info(address):
    """The drive from the home base to the address for a morning arrival,
    from the cache or estimated, never asking Google: the request screens
    don't spend the day's Routes calls."""
    home = LocationSettings.get().home
    if home is None or address is None or address.point is None:
        return None
    arrival = timezone.make_aware(datetime.datetime.combine(timezone.localdate() + datetime.timedelta(days=1), datetime.time(8)))
    departure = arrival - datetime.timedelta(minutes=estimate(home, address.point).minutes)
    return drive_time(home, address.point, departure, ask_google=False)


def tax_preview(address):
    """The tax line's jurisdiction and rate at the address today."""
    if address is None:
        return None
    return tax_line(address, Decimal("100.00"), timezone.localdate())


def contact_links(customer, body=""):
    """What the call and text buttons need for the customer's mobile number:
    the number, how it shows, the text to start with, and whether to offer
    a text, which needs appointment-text consent on record
    (text-messages.md). The templates make the links for the browser
    showing them (control.phone_links, decision 0149)."""
    if not customer.mobile:
        return None
    return {"phone": customer.mobile, "number": customer.mobile_display, "body": body,
            "can_text": customer.has_consent(Consent.Kind.APPOINTMENT)}


def request_page(request, item, kind, title, status, **context):
    """The screen the three kinds of request share (decision 0182)."""
    return render(request, "control/request.html", {
        "item": item, "kind": kind, "title": title, "is_manager": user_is_manager(request.user),
        "returning": bool((item.intake or {}).get("matched")), "decline_form": DeclineForm(prefix="decline"), **context,
    }, status=status)


def book_form_for(start, form_class=BookTimeForm, data=None):
    initial = {}
    if start is not None:
        local = timezone.localtime(start)
        initial = {"date": local.date(), "time": local.time().replace(second=0, microsecond=0)}
    return form_class(data, prefix="book", initial=initial)


# The rules a time breaks once another job has taken it.
TAKEN = {"capacity", "gap", "closing"}


def run_booking(request, form, book):
    """Book through book(start, may_override, override_reason). Returns the
    job, or None with the rules alert or errors on the form."""
    if not form.is_valid():
        return None, None
    is_manager = user_is_manager(request.user)
    reason = form.cleaned_data.get("override_reason", "")
    try:
        appointment, member = book(form.start(), is_manager, reason)
    except booking.RulesBroken as error:
        alert = {"broken": [(start, [rule_text(r.text, is_manager) for r in reasons]) for start, reasons in error.broken], "is_manager": is_manager,
                 "taken": any(r.rule in TAKEN for _, reasons in error.broken for r in reasons)}
        if is_manager and not reason.strip():
            form.add_error("override_reason", "Give a reason, or pick another time.")
        return None, alert
    except (decisions.DecisionError, booking.BookingError, PricingError) as error:
        form.add_error(None, str(error))
        return None, None
    messages.success(request, "Booked.")
    if member is not None:
        messages.info(request, f"Assigned {member}. Change the crew on the job if needed.")
    elif appointment.status == appointment.Status.BOOKED:
        messages.info(request, "No staff assigned: pick the crew on the job.")
    if appointment.match_flags.filter(resolution="").exists():
        messages.warning(request, "The request differs from the customer's record. Check it on the job.")
    return appointment, None


def decline_view(request, item, page):
    require_manager(request, "decline a request")
    form = DeclineForm(request.POST, prefix="decline")
    if form.is_valid():
        try:
            decisions.decline(item, form.cleaned_data["reason"], request.user)
        except decisions.DecisionError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Declined. The customer wasn't told.")
    else:
        messages.error(request, "Give the reason for declining.")
    return redirect(page, pk=item.pk)


# Quote requests -----------------------------------------------------------------


def price_text(item):
    """A text to send the price yourself, until Phase 4's texts."""
    quote = item.quote
    if quote is None:
        return ""
    add_ons = [add_on.name for add_on in quote.add_ons.order_by("name")]
    what = quote.service.name + (f" with {' and '.join(add_ons)}" if add_ons else "")
    return (
        f"Dixie Detail: Thanks for your quote request {item.reference}. {what} for your "
        f"{item.vehicle_text or 'vehicle'} is ${quote.total:,.2f} with tax, about {format_minutes(quote.time_on_site_minutes)} on site. "
        f"Reply or call {business_phone()} to pick a day."
    )


def level_priced_by_hand(item):
    version = PricebookVersion.current()
    return bool(item.condition_level and version and version.condition_levels.filter(level=item.condition_level, booked_by_quote=True).exists())


def posted_time(data):
    """The time picked in the list, as the fields the request books from:
    app.js fills them in as it is sent, and this does without the script."""
    picked = Picked(data)
    if data.get("book-date") or picked.start is None:
        return data
    data = data.copy()
    data.update({"book-date": picked.day.isoformat(), "book-time": picked.time, "book-override_reason": picked.reason})
    return data


def quote_days(request, item, book_form=None, alert=None):
    """The open days of the saved quote, for its own length and the
    request's address, as Move lists a job's. After a booking that failed
    they are read again: a listed time is gone, and an Override's rules ask
    for the reason."""
    is_manager = user_is_manager(request.user)
    here = reverse("quote-request", args=[item.pk])
    errors, panel, picked, posted = [], None, Picked(request.POST), None
    if book_form is not None and book_form.is_bound:
        errors = list(book_form.non_field_errors())
        fields = book_form.cleaned_data
        if fields.get("date") and fields.get("time"):
            posted = book_form.start()
        elif not errors:
            errors = ["Pick a time first."]
        listed = "T" in picked.value
        if alert and listed:
            errors.append(f"{formats.short_when(posted)} {'was just taken' if alert['taken'] else 'is no longer open'}. Pick another time.")
        elif alert and not is_manager:
            errors += [*(reason for _, reasons in alert["broken"] for reason in reasons), "Only a manager can book off hours. Pick another time."]
        elif is_manager and fields.get("date") and not listed:
            panel = {"day": fields["date"], "time": f"{fields['time']:%H:%M}" if fields.get("time") else "",
                     "reason": fields.get("override_reason", ""), "error": bool(alert),
                     "rules": [reason for _, reasons in alert["broken"] for reason in reasons] if alert else []}
    elif is_manager and (day := parse_day(request.GET.get("override"))):
        # The Override link opened as a page of its own.
        panel = {"day": day, "time": ""}
    if panel:
        panel["key"] = panel["day"].isoformat()
    through = panel["day"] if panel else timezone.localdate(posted) if posted else None
    rows, later = day_batch(booking.job_from_quote(item.quote, item.service_address), timezone.localdate(), through=through)
    return {"rows": rows, "later": later, "days_url": here, "more_url": f"{here}?after=", "book_errors": errors, "panel": panel,
            "panel_listed": panel and any(row["key"] == panel["key"] for row in rows), "picked": "" if alert or panel else picked.value}


def quote_request_page(request, item, price_form=None, book_form=None, alert=None, status=200):
    is_manager = user_is_manager(request.user)
    quote = item.quote
    if price_form is None:
        initial = {"vehicle_class": item.vehicle_class, "service": item.service}
        if quote is not None:
            initial.update(service=quote.service, vehicle_class=quote.vehicle_class, amount=quote.total_before_tax,
                           time_on_site_minutes=quote.time_on_site_minutes, crew=[member.pk for member in item.crew.all()])
        price_form = HandPriceForm(prefix="price", initial=initial)
    add_ons = list(item.add_ons.order_by("name"))
    is_open = item.status in (QuoteRequest.Status.NEW, QuoteRequest.Status.REPLIED) and item.appointment_id is None
    can_book = is_open and quote is not None
    drive, tax = drive_info(item.service_address), tax_preview(item.service_address)
    context = quote_days(request, item, book_form, alert) if can_book else {
        # A time posted before the price comes back with that problem.
        "book_errors": list(book_form.non_field_errors()) if book_form else []}
    return request_page(
        request, item, "quote", "Quote request", status,
        facts=request_view.quote_facts(item, add_ons, level_priced_by_hand(item), drive, tax),
        level_prices=request_view.level_prices(item, add_ons) if is_open else [],
        contact=contact_links(item.customer, price_text(item)),
        quote=quote, crew=[member.name for member in item.crew.all()],
        price_form=price_form, can_price=is_open and is_manager, can_book=can_book,
        is_open=is_open, sent_at=item.created_at, **context,
    )


def quote_request_object(pk):
    return get_object_or_404(
        QuoteRequest.objects.select_related(
            "customer", "vehicle_class", "size_variant", "service", "service_address", "appointment", "vehicle", "quote"
        ), pk=pk,
    )


@require_safe
def quote_request(request, pk):
    """The request; htmx asks it for later days (after) as the list scrolls,
    and for a day's Override."""
    item = quote_request_object(pk)
    if request.headers.get("HX-Request") and item.is_quoted:
        is_manager = user_is_manager(request.user)
        day, after = parse_day(request.GET.get("override")), parse_day(request.GET.get("after"))
        if day and is_manager:
            return render(request, "control/_move_override.html", {"item": item, "panel": {"day": day, "key": day.isoformat(), "time": ""}})
        if after:
            here = reverse("quote-request", args=[pk])
            rows, later = day_batch(booking.job_from_quote(item.quote, item.service_address), after)
            return render(request, "control/_open_days.html", {
                "rows": rows, "later": later, "is_manager": is_manager, "days_url": here, "more_url": f"{here}?after="})
    return quote_request_page(request, item)


@require_POST
def quote_request_price(request, pk):
    require_manager(request, "price a quote request")
    item = quote_request_object(pk)
    form = HandPriceForm(request.POST, prefix="price")
    if form.is_valid():
        data = form.cleaned_data
        try:
            decisions.price_quote_request(
                item, data["service"], data["vehicle_class"], data["amount"], data["time_on_site_minutes"], request.user,
                crew=data["crew"],
            )
        except decisions.DecisionError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Quote saved. Contact the customer and book a date below.")
            return redirect("quote-request", pk=item.pk)
    return quote_request_page(request, item, price_form=form, status=422)


@require_POST
def quote_request_book(request, pk):
    item = quote_request_object(pk)
    form = book_form_for(None, data=posted_time(request.POST))
    appointment, alert = run_booking(
        request, form, lambda start, may, reason: decisions.book_quote_request(item, start, request.user, may, reason)
    )
    if appointment is not None:
        return redirect("appointment", pk=appointment.pk)
    return quote_request_page(request, item, book_form=form, alert=alert, status=422)


@require_POST
def quote_request_check(request, pk):
    """The rules an Override's time breaks, as it is typed (htmx)."""
    item = quote_request_object(pk)
    if not item.is_quoted:
        raise Http404("Not a quoted request.")
    is_manager = user_is_manager(request.user)
    picked = Picked(request.POST)
    job = booking.job_from_quote(item.quote, item.service_address)
    broken = availability.check(job, picked.start, channel=CONTROL_APP) if picked.start else []
    panel = {"key": picked.day.isoformat() if picked.day else "", "reason": picked.reason, "rules": [rule_text(r.text, is_manager) for r in broken]}
    return render(request, "control/_move_rules.html", {"item": item, "panel": panel, "is_manager": is_manager})


@require_POST
def quote_request_decline(request, pk):
    return decline_view(request, quote_request_object(pk), "quote-request")


@require_safe
def quote_photo(request, pk):
    """One photo, to a signed-in user only. The file name is never in the URL."""
    photo = get_object_or_404(QuotePhoto, pk=pk, request__isnull=False)
    try:
        path = path_of(photo.file_name)
    except ValueError as error:
        raise Http404("No such photo.") from error
    if not path.exists():
        raise Http404("The photo file is missing.")
    response = FileResponse(path.open("rb"), content_type="image/jpeg")
    response["Cache-Control"] = "private, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# Offline requests ---------------------------------------------------------------


def time_request_object(pk):
    return get_object_or_404(TimeRequest.objects.select_related("customer", "quote", "service_address", "appointment", "vehicle"), pk=pk)


def time_request_page(request, item, book_form=None, alert=None, status=200):
    address = item.service_address
    is_open = item.status == TimeRequest.Status.NEW
    return request_page(
        request, item, "offline", "Offline request", status,
        facts=request_view.time_facts(item, drive_info(address), tax_preview(address)),
        contact=contact_links(item.customer),
        quote=item.quote, lines=list(item.quote.lines.all()) if item.quote else [],
        book_form=book_form or book_form_for(item.preferred_start, OfflineBookForm),
        can_book=is_open and item.quote_id is not None and item.service_address_id is not None,
        alert=alert, is_open=is_open, sent_at=item.submitted_at,
    )


@require_safe
def time_request(request, pk):
    return time_request_page(request, time_request_object(pk))


@require_POST
def time_request_book(request, pk):
    item = time_request_object(pk)
    form = book_form_for(None, OfflineBookForm, data=request.POST)
    honor = form.is_valid() and form.cleaned_data.get("honor_shown")
    appointment, alert = run_booking(
        request, form,
        lambda start, may, reason: decisions.book_time_request(item, start, request.user, may, reason, honor_shown=honor),
    )
    if appointment is not None:
        return redirect("appointment", pk=appointment.pk)
    return time_request_page(request, item, book_form=form, alert=alert, status=422)


@require_POST
def time_request_decline(request, pk):
    return decline_view(request, time_request_object(pk), "time-request")


# A second vehicle the same day --------------------------------------------------


def second_vehicle_object(pk):
    return get_object_or_404(
        SecondVehicleRequest.objects.select_related(
            "customer", "service_address", "vehicle", "web_quote__quote", "same_day_appointment__vehicle", "appointment",
        ), pk=pk,
    )


def second_vehicle_page(request, item, book_form=None, alert=None, status=200):
    quote, address = item.web_quote.quote, item.service_address
    is_open = item.status == SecondVehicleRequest.Status.NEW
    return request_page(
        request, item, "second", "Booking request", status,
        facts=request_view.second_vehicle_facts(item, drive_info(address), tax_preview(address)),
        contact=contact_links(item.customer),
        quote=quote, lines=list(quote.lines.all()),
        book_form=book_form or book_form_for(item.start), can_book=is_open,
        alert=alert, is_open=is_open, sent_at=item.created_at,
    )


@require_safe
def second_vehicle_request(request, pk):
    return second_vehicle_page(request, second_vehicle_object(pk))


@require_POST
def second_vehicle_book(request, pk):
    item = second_vehicle_object(pk)
    form = book_form_for(None, data=request.POST)
    appointment, alert = run_booking(
        request, form, lambda start, may, reason: decisions.approve_second_vehicle(item, start, request.user, may, reason)
    )
    if appointment is not None:
        return redirect("appointment", pk=appointment.pk)
    return second_vehicle_page(request, item, book_form=form, alert=alert, status=422)


@require_POST
def second_vehicle_decline(request, pk):
    return decline_view(request, second_vehicle_object(pk), "second-vehicle-request")
