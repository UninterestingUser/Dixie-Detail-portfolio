"""Booking, changing and canceling jobs, and assigning staff to them. The
schedule's views are in schedule_views."""

import datetime

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST, require_safe

from appointments import booking, confirmation, day_of, repricing
from appointments.models import Appointment, Recorded
from billing import payments as billing_payments
from billing.tax import tax_line, tax_line_for_appointment, with_typed_cent
from calendars import sync as calendar_sync
from core.scheduling import time_on_site
from customers.models import Customer
from geo import service_area
from messaging import booking_texts, scheduled
from messaging.models import Message
from notifications import notify
from pricebook.models import PricebookVersion
from pricebook.pricing import PricingError, hand_description, reference_price
from scheduling import changes as scheduling_changes
from scheduling.models import DateException, OpenWeekday, RuleOverride, SchedulingSettings
from staff.authorization import CrewError, assign_crew, auto_assign, default_staff, staff_choices, uncovered_services, job_services, user_is_manager
from staff.models import StaffMember

from .blocked_time import rule_text
from . import job_changes, job_view
from .forms import AppointmentForm, FinalPriceForm, condition_chips
from .job_changes import JobChange, log_add_on_overrides, log_overrides, same_inputs, set_pricing_off, warn_overlaps
from .next_step import next_step
from .payment_views import receipt_choice
from .request_views import contact_links
from .service_names import short_name
from .templatetags.control import duration


def parse_date(text, default=None):
    try:
        return datetime.date.fromisoformat(text)
    except (TypeError, ValueError):
        return default or timezone.localdate()


def first_bookable_date():
    """The first date past the lead time that is open, for a new booking's
    date: a date that needs no reason, as far as the day goes."""
    settings = SchedulingSettings.get()
    day = settings.first_bookable_date(timezone.now())
    open_weekdays = set(OpenWeekday.objects.filter(is_open=True).values_list("weekday", flat=True))
    closed_dates = set(DateException.objects.filter(kind=DateException.Kind.CLOSED, date__gte=day).values_list("date", flat=True))
    for _ in range(366):
        if day.weekday() in open_weekdays and day not in closed_dates:
            return day
        day += datetime.timedelta(days=1)
    return timezone.localdate()


def initial_for_vehicle(vehicle):
    if vehicle is None:
        return {}
    return {"vehicle_class": vehicle.vehicle_class_id, "size_variant": vehicle.size_variant_id}


def checked_vehicle(customer, params):
    """The customer's own vehicle record for the year, make and model
    checked on Price & book, or None."""
    year, make, model = params.get("year", ""), params.get("make", "").strip(), params.get("model", "").strip()
    if not (year.isdigit() and make and model):
        return None
    return customer.vehicles.filter(active=True, year=int(year), make__iexact=make, model__iexact=model).order_by("pk").first()


def checked_job(params):
    """The job as checked on Price & book (decision 0180), as booking
    form values: the services, class, size, condition and crew, and the time,
    left to pick for a manager's override."""
    found = {}
    for key in ("service", "vehicle_class", "size_variant", "condition_level", "crew_size"):
        if params.get(key, "").isdigit():
            found[key] = int(params[key])
    add_ons = [int(value) for value in params.getlist("add_ons") if value.isdigit()]
    if add_ons:
        found["add_ons"] = add_ons
    if params.get("override"):
        found["time"] = None
    elif params.get("time"):
        try:
            found["time"] = datetime.time.fromisoformat(params["time"])
        except ValueError:
            pass
    return found


def appointment_new(request, customer_pk):
    customer = get_object_or_404(Customer, pk=customer_pk)
    checked = checked_vehicle(customer, request.GET)
    vehicle = (customer.vehicles.filter(pk=request.GET.get("vehicle")).first() or checked
               or customer.vehicles.filter(active=True).order_by("pk").first())
    initial = {
        "date": parse_date(request.GET.get("date"), default=first_bookable_date()),
        "time": datetime.time(8, 0),
        "vehicle": vehicle,
        # Price & book's own address of theirs, or the first.
        "address": (customer.addresses.filter(active=True, pk=request.GET["address"]).first() if request.GET.get("address", "").isdigit() else None)
        or customer.addresses.filter(active=True).first(),
        **initial_for_vehicle(vehicle),
        **checked_job(request.GET),
    }
    # A vehicle checked on Price & book that the customer doesn't have
    # on record yet, to add before booking.
    missing_vehicle = None
    if request.method == "GET" and request.GET.get("model") and checked is None and not request.GET.get("vehicle"):
        missing_vehicle = f"{request.GET.get('year', '')} {request.GET.get('make', '')} {request.GET.get('model', '')}".strip()
    form = AppointmentForm(request.POST or None, customer=customer, initial=initial, is_manager=user_is_manager(request.user))
    alert = None
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        # Time Off is copied again as the booking is sent; with Google down,
        # the check uses the last copy (decision 0057).
        calendar_sync.refresh_time_off_for_booking()
        try:
            broken = rules_broken(form)
            alert = rules_alert(request, form, broken, submitted=True)
            if alert and not alert["go_ahead"]:
                raise booking.RulesBroken(broken)
            inputs, custom = form.priced_inputs(), form.custom_amount(data)
            if data.get("repeat"):
                series = booking.book_series(
                    customer, data["vehicle"], form.start(), inputs, data["repeat"], data["visits"],
                    address=data.get("address"), notes=data["notes"],
                )
                appointments = list(series.appointments.order_by("scheduled_start"))
                messages.success(request, f"Booked {len(appointments)} visits, {series.get_frequency_display().lower()}.")
            else:
                appointments = [booking.book(customer, data["vehicle"], form.start(), inputs, address=data.get("address"), notes=data["notes"])]
                messages.success(request, "Booked.")
        except booking.RulesBroken:
            pass
        except (PricingError, booking.BookingError) as error:
            form.add_error(None, str(error))
        else:
            log_overrides(request, appointments, broken, data["override_reason"], RuleOverride.Action.BOOKED)
            log_add_on_overrides(request, appointments, form.add_on_breaks, data.get("add_on_reason", ""))
            for appointment in appointments:
                if (off := pricing_off(form)) is not None:
                    set_pricing_off(appointment, *off)
                if custom is not None:
                    booking.set_final_price(appointment, custom, data["custom_reason"])
                    if customer.price_rules.exists() and not appointment.no_customer_pricing:
                        # So a rule changed later never comes off it.
                        set_pricing_off(appointment, True, f"Custom price: {data['custom_reason'].strip()}")
                after_booking(request, appointment)
                notify.appointment_booked(appointment, actor=request.user)
            # One booking confirmation, for the first visit of a series.
            booking_texts.booking_confirmation(appointments[0], Message.Trigger.STAFF)
            return redirect("appointment", pk=appointments[0].pk)
    context = {"form": form, "customer": customer, "appointment": None, "alert": alert,
               "time_off_warning": calendar_sync.time_off_warning(), "missing_vehicle": missing_vehicle,
               "checked_query": request.GET.urlencode() if request.GET.get("vehicle_class") else "",
               "override": bool(request.GET.get("override")), "facts": booking_facts(form),
               "kept_promotion": request.POST.get("promotion", request.GET.get("promotion", "")), "kept_auto": request.POST.get("promotion_auto", "")}
    return render(request, "control/appointment_form.html", context)


# The fields inside each fold on top of the booking form.
CAR_FIELDS = ("vehicle", "vehicle_class", "size_variant")
SERVICE_FIELDS = ("service", "condition_level", "add_ons", "add_on_reason", "crew_size", "hand_price", "hand_minutes", "no_customer_pricing",
                  "no_customer_pricing_reason")


def booking_facts(form, minutes=None):
    """The vehicle and the service as the folds on top of the booking form
    say them, from what the form holds now. A fold is open while something
    in it is still to pick, or wrong."""
    def picked(name):
        value = form[name].value()
        value = getattr(value, "pk", value)
        return form.fields[name].queryset.filter(pk=value).first() if str(value or "").isdigit() else None

    vehicle, vehicle_class, size, service = (picked(name) for name in (*CAR_FIELDS, "service"))
    size = size if size is not None and vehicle_class is not None and size.vehicle_class_id == vehicle_class.pk else None
    level = str(form["condition_level"].value() or "")
    version = PricebookVersion.current()
    said = [f"Level {level}"] if level and service is not None and version is not None and version.takes_condition_level(service) else []
    chosen = {str(value) for value in form["add_ons"].value() or []}
    said += [label for value, label in form.fields["add_ons"].widget.choices if str(value) in chosen]
    crew = str(form["crew_size"].value() or "")
    said += [label for value, label in form.fields["crew_size"].choices if str(value) == crew and service is not None]
    if minutes:
        said.append(f"{duration(minutes)} on site")
    wrong = set(form.errors) if form.is_bound else set()
    return {
        "car": vehicle or "Pick the vehicle", "car_words": " · ".join(str(part) for part in (vehicle_class or "No class", getattr(size, "label", "")) if part),
        "car_open": vehicle is None or vehicle_class is None or bool(wrong & set(CAR_FIELDS)),
        "service": short_name(service) if service else "Pick the service", "service_words": " · ".join(said),
        # Open for a price to type, too.
        "service_open": service is None or bool(wrong & set(SERVICE_FIELDS)) or needs_price(form, version, service, level),
    }


def needs_price(form, version, service, level):
    """Whether the condition picked is priced by hand and has no price yet."""
    if service is None or version is None or not level.isdigit() or not version.takes_condition_level(service):
        return False
    return version.condition_levels.filter(level=level, booked_by_quote=True).exists() and not (form["hand_price"].value() and form["hand_minutes"].value())


def rules_broken(form, appointment=None):
    """[(start, [Reason])] for each start the form's choice puts outside the
    scheduling rules: each visit of a new booking, or a changed job when its
    date, time, address or services changed. A change to anything else, such
    as the notes, is not checked. May raise PricingError."""
    data = form.cleaned_data
    if appointment is not None:
        return job_changes.rules_broken(change_from(form, appointment))
    repeat = data.get("repeat")
    starts = booking.series_starts(form.start(), repeat, data["visits"]) if repeat else [form.start()]
    return booking.rules_broken(form.inputs(), starts, data.get("address"))


def rules_broken_so_far(form, appointment=None):
    """While the services aren't all chosen yet, the rules the date, time and
    address break on their own, or None without a date and time."""
    data = form.cleaned_data
    if data.get("date") is None or data.get("time") is None:
        return None
    start = form.start()
    if appointment is not None and start == appointment.scheduled_start and data.get("address") == appointment.service_address:
        return []
    return booking.rules_broken_without_services(start, data.get("address"), appointment)


def rules_alert(request, form, broken, submitted=False):
    """The alert under the date and time while the choice breaks a rule, or
    None when it fits. A manager goes ahead by giving a reason; anyone else
    picks another time. At submit, a manager without a reason gets an error
    on the reason box. The website never books outside the rules."""
    if not broken:
        return None
    is_manager = user_is_manager(request.user)
    reason = form.cleaned_data.get("override_reason", "").strip()
    if submitted and is_manager and not reason:
        form.add_error("override_reason", "Give a reason, or pick another time.")
    return {
        "broken": [(start, [rule_text(r.text, is_manager) for r in reasons]) for start, reasons in broken],
        "dated": len(broken) > 1 or bool(form.cleaned_data.get("repeat")),
        "is_manager": is_manager,
        "go_ahead": is_manager and bool(reason),
    }


def after_booking(request, appointment):
    """Assign the default staff, or else the only qualified person
    (decisions 0061 and 0107), and warn of another job overlapping this one."""
    member = auto_assign(appointment)
    if member and appointment.series_id is None:
        why = "the default staff" if member == default_staff() else "the only qualified staff member"
        messages.info(request, f"Assigned {member}, {why}. Change the crew on the job if needed.")
    warn_overlaps(request, appointment)


def edit_initial(appointment):
    start = timezone.localtime(appointment.scheduled_start)
    initial = {
        "vehicle": appointment.vehicle_id,
        "address": appointment.service_address_id,
        "date": start.date(),
        "time": start.time().replace(second=0, microsecond=0),
        "notes": appointment.notes,
        "crew_size": appointment.crew_size,
        "no_customer_pricing": appointment.no_customer_pricing,
        "no_customer_pricing_reason": appointment.no_customer_pricing_reason,
    }
    inputs = booking.inputs_from_appointment(appointment)
    if inputs:
        initial.update(
            service=inputs.service.pk,
            vehicle_class=inputs.vehicle_class.pk,
            size_variant=inputs.size_variant.pk if inputs.size_variant else None,
            condition_level=inputs.condition_level,
            add_ons=[add_on.pk for add_on in inputs.add_ons],
            hand_price=inputs.hand_amount,
            hand_minutes=inputs.hand_minutes,
        )
    return initial, inputs


def pricing_off(form):
    """(off, reason) as a manager ticked "Don't use customer pricing for this
    job", or None for anyone else, which keeps it as it is."""
    if "no_customer_pricing" not in form.fields:
        return None
    return bool(form.cleaned_data.get("no_customer_pricing")), form.cleaned_data.get("no_customer_pricing_reason", "")


def change_from(form, appointment):
    """The Edit form as a change to the job."""
    data = form.cleaned_data
    return JobChange(
        appointment, vehicle=data["vehicle"], address=data.get("address"), start=form.start(), notes=data["notes"], inputs=form.inputs(),
        reason=data["reason"], text_customer=not data.get("no_text"), override_reason=data.get("override_reason", ""),
        pricing_off=pricing_off(form), add_on_breaks=form.add_on_breaks, add_on_reason=data.get("add_on_reason", ""), measure_drive=True,
    )


def appointment_edit(request, pk):
    appointment = get_object_or_404(Appointment.objects.select_related("customer"), pk=pk)
    form = AppointmentForm(request.POST or None, customer=appointment.customer, appointment=appointment, initial=edit_initial(appointment)[0],
                           is_manager=user_is_manager(request.user))
    alert = None
    if request.method == "POST" and form.is_valid():
        change = change_from(form, appointment)
        try:
            job_changes.save(request, change, lambda done: (
                "Saved." + (" The job was re-priced." if done.changed_services else "")
                + (" The customer's change notice is queued." if done.texted else "")))
        except booking.RulesBroken:
            alert = rules_alert(request, form, change.broken, submitted=True)
        except (PricingError, booking.BookingError) as error:
            alert = rules_alert(request, form, change.broken, submitted=True)
            form.add_error("reason" if "reason" in str(error) else None, str(error))
        else:
            return redirect("appointment", pk=appointment.pk)
    context = {"form": form, "customer": appointment.customer, "appointment": appointment, "alert": alert,
               "time_off_warning": calendar_sync.time_off_warning(), "facts": booking_facts(form)}
    return render(request, "control/appointment_form.html", context)


def level_reference(form):
    """For a level priced by hand, the job at the highest level with a price
    (Level 2), shown beside the hand price for reference (decision 0103)."""
    data = form.cleaned_data
    service, vehicle_class = data.get("service"), data.get("vehicle_class")
    if service is None or vehicle_class is None:
        return None
    job = reference_price(
        service, vehicle_class, size_variant=data.get("size_variant"), add_ons=list(data.get("add_ons") or []),
        crew_size=data.get("crew_size") or service.default_crew_size, on=data.get("date"),
    )
    return {"job": job, "stay": job.time_on_site} if job else None


def level_prices(appointment, form):
    """A booked job at each condition the pricebook has a price for, above a
    custom price, from the version its service was priced from (decision 0188)."""
    data = form.cleaned_data
    service, vehicle_class = data.get("service"), data.get("vehicle_class")
    if service is None or vehicle_class is None or data.get("date") is None:
        return []
    version = form.version_for(service, data)
    names = dict(condition_chips(version)[0])
    return [{"level": names.get(level, level), "price": job.job_total, "minutes": job.minutes}
            for level, job in repricing.level_prices(appointment, form.inputs(), version, data["date"])]


def live_tax(appointment, address, amount, day):
    """The tax on a live price, with the cent of a total typed after tax
    while the job's price is still the one it was typed for."""
    return with_typed_cent(tax_line(address, amount, day), amount, appointment.typed_total if appointment else None)


@require_POST
def appointment_price(request, customer_pk=None, pk=None):
    """The live price for the booking form, from the pricing engine, as the
    owner changes the service, add-ons, condition, crew or date, and the
    rules alert below the date and time, swapped in out of band (htmx)."""
    appointment = get_object_or_404(Appointment, pk=pk) if pk else None
    customer = appointment.customer if appointment else get_object_or_404(Customer, pk=customer_pk)
    form = AppointmentForm(request.POST, customer=customer, appointment=appointment, is_manager=user_is_manager(request.user),
                           initial=edit_initial(appointment)[0] if appointment else None)
    context = {"errors": [], "job": None}
    inputs = form.inputs() if form.is_valid() else None
    address, day = form.cleaned_data.get("address"), form.cleaned_data.get("date")
    if form.is_valid() and inputs is None:
        context["errors"] = ["Not priced from the pricebook. Pick a service to price it."]
    elif form.is_valid() and appointment is None and inputs.priced_by_hand:
        context["hand"] = {
            "description": hand_description(inputs.service, inputs.condition_level, inputs.add_ons),
            "amount": inputs.hand_amount,
            "minutes": inputs.hand_minutes,
            "crew_size": inputs.crew_size,
        }
        context["before_tax"] = inputs.hand_amount
    elif form.is_valid():
        try:
            # A booked job as the save would leave it, with the lines that stay.
            inputs = form.priced_inputs()
            job = repricing.work_out(appointment, inputs, day) if appointment else inputs.priced(day)
        except PricingError as error:
            context["errors"] = [str(error)]
        else:
            context.update(job=job, stay=job.time_on_site, lines=[*job.lines, *job.kept] if appointment else job.lines,
                           before_tax=job.job_total if appointment else job.total_before_tax,
                           promotion_row=form.promotion_row, changes_price=bool(appointment and (job.words or not same_inputs(form.booked, inputs))))
            custom = None if appointment else form.custom_amount(form.cleaned_data)
            if custom is not None:
                context.update(before_tax=custom, adjustment=custom - job.total_before_tax)
    else:
        context["errors"] = [error for errors in form.errors.values() for error in errors]
    if address is not None and context.get("before_tax") is not None:
        context["tax"] = live_tax(appointment, address, context["before_tax"], day)
        context["total_with_tax"] = context["before_tax"] + context["tax"].sales_tax
    if form.by_quote and appointment is None:
        context["reference"] = level_reference(form)
    elif form.by_quote:
        context["level_prices"] = level_prices(appointment, form)
    # The availability check, as the date, time or anything else that
    # affects it changes: the full check once the job can be priced, and
    # before that the rules the date and time break on their own.
    broken = None
    if form.is_valid() and (appointment is not None or form.inputs() is not None):
        try:
            broken = rules_broken(form, appointment)
        except (PricingError, booking.BookingError):
            pass
    if broken is None:
        broken = rules_broken_so_far(form, appointment)
    if broken is not None:
        context["alert"] = rules_alert(request, form, broken)
        context["alert_known"] = True
    minutes = context["hand"]["minutes"] if context.get("hand") else context["stay"].total_minutes if context.get("stay") else None
    context.update(form=form, live_facts=booking_facts(form, minutes), boxes=form.boxes, swap_boxes=appointment is not None and form.boxes.moved)
    return render(request, "control/_live_price.html", context)


def appointment_context(appointment, user=None, **extra):
    choices = staff_choices(appointment)
    assigned = {assignment.staff_member_id: assignment for assignment in appointment.assignments.select_related("staff_member").order_by("pk")}
    payments = list(appointment.payments.order_by("paid_at"))
    total = appointment.total_before_tax
    tax = tax_line_for_appointment(appointment)
    balance = billing_payments.balance(appointment)
    is_manager = user_is_manager(user) if user is not None else False
    overrides = list(appointment.rule_overrides.select_related("made_by"))
    context = {
        "tax": tax,
        "total_with_tax": total + tax.sales_tax if tax else total,
        "area": service_area.check(appointment.service_address) if appointment.service_address else None,
        "appointment": appointment,
        "lines": list(appointment.lines.all()),
        "total": total,
        "payments": payments,
        "balance": balance,
        "paid": sum((p.amount for p in payments), 0),
        "stay": time_on_site(appointment.service_minutes, appointment.crew_size) if appointment.service_minutes is not None else None,
        "staff_choices": choices,
        "assigned": assigned,
        "crew": [assignment.staff_member for assignment in assigned.values()],
        "series_count": appointment.series.appointments.count() if appointment.series_id else 0,
        "later_visits": later_visits(appointment),
        "is_manager": is_manager,
        # What comes first on the job, as notices (decision 0179): Time Off
        # over it, and that it was booked outside the rules. The log has both.
        "clashes": [flag for flag in appointment.calendar_flags.all() if flag.kind == flag.Kind.CLASH and flag.outcome == flag.Outcome.OPEN],
        "overrides": overrides,
        "log": job_view.log(appointment, overrides, is_manager),
        "condition": job_view.condition_words(appointment),
        "step": next_step(appointment, balance),
        # A website booking's review flags, and the quote request a job was
        # booked from, with its description and photos for whoever does it.
        "open_flags": appointment.match_flags.filter(resolution="").count(),
        "resolved_flags": appointment.match_flags.exclude(resolution="").count(),
        "quote_requests": list(appointment.quote_requests.prefetch_related("photos")),
        # The Call and Text buttons.
        "contact": contact_links(appointment.customer),
        # Its texts, sent and received, newest first (decision 0133).
        "texts": list(appointment.messages.order_by("-created_at")),
        # "Request Google review": checked, locked and why (decision 0163).
        "review_box": scheduled.review_box(appointment),
    }
    # The day of the job: drive, leave time, On my way, Arrived and Departed (decision 0141).
    from .day_of_views import day_of_context

    context.update(day_of_context(appointment, user))
    context.update(extra)
    return context


@require_safe
def appointment(request, pk):
    appointment = get_object_or_404(
        Appointment.objects.select_related("customer", "vehicle__vehicle_class", "vehicle__size_variant", "service_address", "series", "quote"), pk=pk
    )
    return render(request, "control/appointment.html", appointment_context(appointment, request.user, receipt=receipt_choice(request, appointment)))


@require_POST
def appointment_status(request, pk):
    """Mark booked, which undoes Completed. Completed on the job is the only
    way to finish one, because it records the time (decision 0179), so the
    old button's "completed", from a page still open, does the same."""
    appointment = get_object_or_404(Appointment, pk=pk)
    status = request.POST.get("status", "")
    try:
        if status == Appointment.Status.COMPLETED:
            day_of.record(appointment, "departed", Recorded.JOB_SCREEN)
        elif status == Appointment.Status.BOOKED and appointment.status == Appointment.Status.COMPLETED:
            day_of.reopen(appointment, request.user)
        else:
            booking.set_status(appointment, status)
    except (booking.BookingError, day_of.DayOfError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Marked {appointment.get_status_display().lower()}.")
    return redirect("appointment", pk=pk)


def later_visits(appointment):
    """How many booked visits of the job's series come after it."""
    if appointment.series_id is None or appointment.status != Appointment.Status.BOOKED:
        return 0
    return appointment.series.appointments.filter(
        status=Appointment.Status.BOOKED, scheduled_start__gt=appointment.scheduled_start
    ).count()


@require_POST
def appointment_cancel(request, pk):
    """The Cancel job popup's buttons, managers only (decision 0095): the
    customer canceled or Dixie Detail canceled marks the job canceled;
    created by mistake removes it for good after a second confirmation
    (remove=yes). For a series visit, visits=later applies to it and the
    later visits too."""
    appointment = get_object_or_404(Appointment.objects.select_related("customer", "series"), pk=pk)
    if not user_is_manager(request.user):
        messages.error(request, "Only a manager can cancel a job.")
        return redirect("appointment", pk=pk)
    later = request.POST.get("visits") == "later"
    if request.POST.get("remove") == "yes":
        customer = appointment.customer
        try:
            count = booking.remove(appointment, later)
        except booking.BookingError as error:
            messages.error(request, str(error))
            return redirect("appointment", pk=pk)
        messages.success(request, "Removed the job for good." if count == 1 else f"Removed {count} visits for good.")
        return redirect("customer", pk=customer.pk)
    choice = request.POST.get("cancel", "")
    if choice == "mistake":
        # Without the popup's second step: ask once more on a page.
        return render(request, "control/appointment_remove.html", {"appointment": appointment, "later": later})
    befores = {job.pk: notify.snapshot(job) for job in booking.visits_from(appointment, later)}
    try:
        jobs = booking.cancel(appointment, choice, request.user, later)
    except booking.BookingError as error:
        messages.error(request, str(error))
        return redirect("appointment", pk=pk)
    for job in jobs:
        scheduling_changes.job_moved(job, request.user, canceled=True)
        notify.appointment_changed(job, befores[job.pk], actor=request.user)
    # One cancellation notice, for the visit canceled and any after it.
    booking_texts.cancellation_notice(appointment, with_later_visits=len(jobs) > 1)
    who = Appointment.CanceledBy(choice).label
    messages.success(request, f"{who}. The time is free again." if len(jobs) == 1 else f"{who}: {len(jobs)} visits canceled. Their times are free again.")
    return redirect("appointment", pk=pk)


@require_POST
def appointment_final_price(request, pk):
    appointment = get_object_or_404(Appointment, pk=pk)
    form = FinalPriceForm(request.POST)
    if form.is_valid():
        try:
            booking.set_final_price(appointment, form.cleaned_data["final_price"], form.cleaned_data["reason"])
        except booking.BookingError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Final price saved.")
            return redirect("appointment", pk=pk)
    # Reprice replaced this form on the job (decision 0177); the address stays.
    for errors in form.errors.values():
        for error in errors:
            messages.error(request, error)
    return render(request, "control/appointment.html", appointment_context(appointment, request.user, receipt=receipt_choice(request, appointment)), status=400)


@require_POST
def appointment_staff(request, pk):
    """Assign the crew. Someone not yet authorized needs a manager, a warning
    and a reason; a crew size other than the job's recalculates its time on
    site, with a warning if it now overlaps another job (decision 0061)."""
    appointment = get_object_or_404(Appointment, pk=pk)
    members = list(StaffMember.objects.filter(pk__in=request.POST.getlist("staff"), active=True))
    reason = request.POST.get("training_reason", "")
    confirmed = request.POST.get("confirm") == "yes"
    gaps = uncovered_services(members, job_services(appointment))
    if len(members) > 2:
        messages.error(request, "A crew is one or two people.")
        return redirect("appointment", pk=pk)
    if gaps and not (confirmed and reason.strip()):
        warning = {
            "members": members,
            "gaps": gaps,
            "is_manager": user_is_manager(request.user),
            "reason": reason,
            "needs_reason": confirmed and not reason.strip(),
        }
        return render(request, "control/appointment.html", appointment_context(appointment, request.user, receipt=receipt_choice(request, appointment), staff_warning=warning), status=400)
    had = set(appointment.assignments.values_list("staff_member_id", flat=True))
    try:
        assign_crew(appointment, members, training_reason=reason, by_manager=user_is_manager(request.user))
    except CrewError as error:
        messages.error(request, str(error))
        return redirect("appointment", pk=pk)
    if appointment.status == Appointment.Status.BOOKED:
        notify.assigned(appointment, [member for member in members if member.pk not in had], actor=request.user)
    if members and len(members) != appointment.crew_size:
        booking.change_crew_size(appointment, len(members))
        stay = time_on_site(appointment.service_minutes, appointment.crew_size) if appointment.service_minutes is not None else None
        if stay:
            messages.info(request, f"Crew of {len(members)}: time on site is now {stay.total_minutes // 60}:{stay.total_minutes % 60:02d}.")
        warn_overlaps(request, appointment)
    messages.success(request, "Staff saved." if members else "No one is assigned.")
    return redirect("appointment", pk=pk)


@require_POST
def appointment_confirm(request, pk):
    """Mark confirmed, managers only (decision 0112), with an optional note.
    Goes back to the screen it was pressed on: the schedule's banner, "needs
    you" or the job page."""
    appointment = get_object_or_404(Appointment.objects.select_related("customer"), pk=pk)
    if not user_is_manager(request.user):
        messages.error(request, "Only a manager can mark a job confirmed.")
    else:
        try:
            confirmation.confirm(appointment, Appointment.ConfirmedHow.MANAGER, request.user, request.POST.get("note", ""))
        except confirmation.ConfirmationError as error:
            messages.error(request, str(error))
        else:
            local = timezone.localtime(appointment.scheduled_start)
            messages.success(request, f"Confirmed: {appointment.customer}, {local:%b} {local.day}.")
    back = request.POST.get("next", "")
    if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(back)
    return redirect("appointment", pk=pk)
