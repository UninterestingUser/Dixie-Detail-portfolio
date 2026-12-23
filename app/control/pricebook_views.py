"""The pricebook: prices laid out like data/price-matrix.csv, editing a draft,
and publishing it with an effective date after deciding each affected job
(pricebook-changes.md). Only a manager changes the pricebook."""

import csv
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import cache

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe

from appointments.models import RepricingDecision
from core.scheduling import format_table_hours
from pricebook.models import PricebookVersion, PublishedVersionError, Service
from pricebook.pricing import base_price
from pricebook import publishing
from pricebook.publishing import PublishError, affected_jobs, decide, publish, undecided_jobs
from staff.authorization import user_is_manager

from .forms import PublishForm
from .service_names import in_order, short_name
from .templatetags.control import dollars, percent, table_size


def require_manager(request):
    if not user_is_manager(request.user):
        raise PermissionDenied("Only a manager can change the pricebook.")


@cache
def matrix_services():
    """The services in the order of data/price-matrix.csv."""
    with (settings.DATA_DIR / "price-matrix.csv").open(newline="") as file:
        return list(dict.fromkeys(row["service"] for row in csv.DictReader(file)))


@dataclass
class RuleCell:
    """A maintenance plan's price, worked out from its rule rather than stored."""

    service: object
    vehicle_class: object
    size_variant: object
    price: Decimal
    one_person_service_hours: Decimal
    rule: object
    pk = None


def rule_cells(version, prices):
    """The cells the price matrix lists for each derived service, priced by the
    pricing engine from its base service's cells."""
    cells = []
    for rule in version.derived_price_rules.select_related("service", "base_service"):
        for price in prices:
            if price.service_id == rule.base_service_id:
                base = base_price(version, rule.service, price.vehicle_class, price.size_variant)
                cells.append(RuleCell(rule.service, price.vehicle_class, price.size_variant, base.price, base.one_person_service_hours, rule))
    return cells


def grouped_prices(version):
    """The version's prices grouped by service, each class's sizes together,
    with the maintenance plans' prices from their rules."""
    services = matrix_services()
    prices = list(version.prices.select_related("service", "vehicle_class", "size_variant__vehicle_class"))
    prices += rule_cells(version, prices)

    def place(price):
        return price.vehicle_class.sort_order, price.vehicle_class.name, getattr(price.size_variant, "value", 0)

    groups = {}
    for price in sorted(prices, key=place):
        groups.setdefault(price.service, []).append(price)
    order = {name: index for index, name in enumerate(services)}
    return sorted(groups.items(), key=lambda item: (order.get(item[0].name, len(order)), item[0].name))


@require_safe
def pricebook(request):
    current = PricebookVersion.current()
    version = current or PricebookVersion.objects.order_by("-number").first()
    if version is None:
        return render(request, "control/pricebook_empty.html")
    return redirect("pricebook-version", number=version.number)


def add_on_rules(version):
    """[(add-on, [the services it goes with])] in the version (decision 0106)."""
    found = {}
    for fit in version.add_on_fits.select_related("add_on", "service").order_by("add_on__name", "service__name"):
        found.setdefault(fit.add_on, []).append(fit.service)
    return list(found.items())


# The two chips that aren't one service.
ADD_ONS, RULES = "add-ons", "rules"


def part_id(service):
    return f"service-{service.pk}"


def version_url(number, part=""):
    """A version's address, opening on the chip that was showing (its part's id)."""
    url = reverse("pricebook-version", args=[number])
    return f"{url}#{part}" if re.fullmatch(rf"service-\d+|{ADD_ONS}|{RULES}", part) else url


def boxes(version, groups, derived, conditions, posted=None, wrong=None):
    """Give each draft cell what its boxes show: the stored value, or after a
    refused save what was typed, with what is wrong with it."""
    wrong = wrong or {}

    def shown(name, stored):
        return posted.get(name, "") if posted is not None and name in posted else stored

    for _, prices in groups:
        for cell in prices:
            if cell.pk is None:
                continue
            cell.hours_box = shown(f"hours-{cell.pk}", format_table_hours(cell.one_person_service_hours))
            cell.price_box = shown(f"price-{cell.pk}", dollars(cell.price).lstrip("$").replace(",", ""))
            cell.hours_wrong, cell.price_wrong = wrong.get(f"hours-{cell.pk}"), wrong.get(f"price-{cell.pk}")
            cell.removing = posted is not None and posted.get(f"remove-{cell.pk}") == "on"
    for rule in derived:
        rule.percent_box = shown(f"derived-{rule.pk}", percent(rule.percent))
        rule.hours_box = shown(f"derived-hours-{rule.pk}", percent(rule.hours_percent))
        rule.percent_wrong, rule.hours_wrong = wrong.get(f"derived-{rule.pk}"), wrong.get(f"derived-hours-{rule.pk}")
    for level in conditions:
        level.percent_box = shown(f"condition-{level.pk}", percent(level.adjustment_percent))
        level.percent_wrong = wrong.get(f"condition-{level.pk}")


def parts_of(groups, fits):
    """(the services with a chip of their own, in the chips' order, and the
    add-ons, each with the services it goes with)."""
    prices = dict(groups)
    fitting = dict(fits)
    main = [service for service in prices if service.kind != Service.Kind.ADD_ON]
    add_ons = in_order({*(service for service in prices if service.kind == Service.Kind.ADD_ON), *fitting})
    return (
        [{"id": part_id(service), "service": service, "prices": prices[service], "rule": getattr(prices[service][0], "rule", None),
          "wrong": is_wrong(prices[service])} for service in in_order(main)],
        [{"id": part_id(service), "service": service, "prices": prices.get(service, []), "fits": fitting.get(service, []),
          "wrong": is_wrong(prices.get(service, []))} for service in add_ons],
    )


def is_wrong(prices):
    return any(getattr(cell, "hours_wrong", None) or getattr(cell, "price_wrong", None) for cell in prices)


def version_page(request, version, posted=None, wrong=None):
    """A version's screen. Every service's table is on it, and the chips pick
    the one that shows, so a draft's one form always sends every price."""
    groups = grouped_prices(version)
    derived = list(version.derived_price_rules.select_related("service", "base_service"))
    conditions = list(version.condition_levels.all())
    boxes(version, groups, derived, conditions, posted, wrong)
    services, add_ons = parts_of(groups, add_on_rules(version))
    can_edit = user_is_manager(request.user)
    context = {
        "version": version,
        "current": PricebookVersion.current(),
        "versions": PricebookVersion.objects.order_by("-number"),
        "services": services,
        "add_ons": add_ons,
        "add_ons_wrong": any(part["wrong"] for part in add_ons),
        "first_part": services[0]["id"] if services else RULES,
        "derived": derived,
        "conditions": conditions,
        "rules_wrong": any(rule.percent_wrong or rule.hours_wrong for rule in derived) or any(level.percent_wrong for level in conditions),
        "condition_services": [row.service for row in version.condition_services.select_related("service").order_by("service__name")],
        "rules": getattr(version, "rules", None),
        "decisions": RepricingDecision.objects.filter(pricebook_version=version).select_related("appointment__customer", "decided_by").order_by("decided_at"),
        "can_edit": can_edit,
        "editing": can_edit and not version.is_published,
        "notes": posted.get("notes", version.notes) if posted is not None else version.notes,
        "wrong": list((wrong or {}).values()),
        "draft": PricebookVersion.objects.filter(status=PricebookVersion.Status.DRAFT).first(),
        # Only the newest published version's booked jobs can still be decided.
        "undecided": len(undecided_jobs(version)) if version == PricebookVersion.objects.filter(status=PricebookVersion.Status.PUBLISHED).order_by("-number").first() else 0,
    }
    return render(request, "control/pricebook_version.html", context)


@require_safe
def pricebook_version(request, number):
    return version_page(request, get_object_or_404(PricebookVersion, number=number))


@require_POST
def pricebook_new_draft(request):
    require_manager(request)
    draft = PricebookVersion.objects.filter(status=PricebookVersion.Status.DRAFT).first()
    if draft is None:
        draft = PricebookVersion.new_draft(notes=request.POST.get("notes", ""))
        messages.success(request, f"Started draft version {draft.number}.")
    return redirect(version_url(draft.number, request.POST.get("part", "")))


def decimal_from(text, field):
    try:
        value = Decimal(text.strip().lstrip("$").replace(",", ""))
    except (InvalidOperation, AttributeError):
        raise ValueError(f"{field}: enter a number.") from None
    if value < 0:
        raise ValueError(f"{field}: cannot be below zero.")
    return value


HOURS_AND_MINUTES = re.compile(r"(\d{1,3}):([0-5]\d)")
HOURS = re.compile(r"\d{1,3}\.?|\d{0,3}\.\d+")


def hours_from(text, stored, field):
    """The hours typed in a draft's box, "6:30" or "6.5". A box left as it was
    shown keeps the stored hours: 4.875 shows as "4:53" and stays 4.875."""
    text = text.strip()
    if text == format_table_hours(stored):
        return stored
    if found := HOURS_AND_MINUTES.fullmatch(text):
        hours = int(found[1]) + Decimal(int(found[2])) / 60
    elif HOURS.fullmatch(text):
        hours = Decimal(text)
    else:
        raise ValueError(f"{field}: enter hours as 6:30 or 6.5.")
    return hours.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


@require_POST
def pricebook_save_draft(request, number):
    """Save every price, service time, rule and condition percentage on the draft."""
    require_manager(request)
    version = get_object_or_404(PricebookVersion, number=number)
    if version.is_published:
        raise PermissionDenied("A published version never changes.")
    # {box name: what is wrong with it}
    wrong = {}

    def read(name, reader, *rest):
        """The value typed in a box, or None with what is wrong noted."""
        try:
            return reader(request.POST.get(name, ""), *rest)
        except ValueError as error:
            wrong[name] = str(error)

    with transaction.atomic():
        for cell in version.prices.select_related("service", "vehicle_class", "size_variant__vehicle_class"):
            if request.POST.get(f"remove-{cell.pk}") == "on":
                cell.delete()
                continue
            label = f"{short_name(cell.service)}, {' '.join(filter(None, (str(cell.vehicle_class), table_size(cell.size_variant))))}"
            price = read(f"price-{cell.pk}", decimal_from, f"{label}, price")
            hours = read(f"hours-{cell.pk}", hours_from, cell.one_person_service_hours, f"{label}, hours")
            if price is None or hours is None:
                continue
            cell.price, cell.one_person_service_hours = price.quantize(Decimal("0.01")), hours
            cell.save()
        for rule in version.derived_price_rules.select_related("service"):
            price = read(f"derived-{rule.pk}", decimal_from, f"{short_name(rule.service)}, percent of price")
            hours = rule.hours_percent
            if f"derived-hours-{rule.pk}" in request.POST:
                hours = read(f"derived-hours-{rule.pk}", decimal_from, f"{short_name(rule.service)}, percent of hours")
            if price is None or hours is None:
                continue
            rule.percent, rule.hours_percent = price, hours
            rule.save()
        for level in version.condition_levels.filter(booked_by_quote=False):
            adds = read(f"condition-{level.pk}", decimal_from, f"Condition {level.level}")
            if adds is not None:
                level.adjustment_percent = adds
                level.save()
        version.notes = request.POST.get("notes", version.notes)
        version.save()
        if wrong:
            transaction.set_rollback(True)
    if wrong:
        # The page comes back as typed, on the first part with a mistake.
        return version_page(request, PricebookVersion.objects.get(pk=version.pk), request.POST, wrong)
    messages.success(request, f"Draft version {version.number} saved.")
    return redirect(version_url(number, request.POST.get("part", "")))


@require_POST
def pricebook_discard_draft(request, number):
    require_manager(request)
    version = get_object_or_404(PricebookVersion, number=number)
    try:
        version.delete()
    except PublishedVersionError as error:
        messages.error(request, str(error))
        return redirect("pricebook-version", number=number)
    messages.success(request, f"Draft version {number} discarded.")
    return redirect("pricebook")


def choices_from(request, jobs):
    """Each affected job's choice from the form: "keep", "use_new" or a custom
    amount. "Keep all" and "Use new for all" set every job at once, and a
    series choice sets every visit left in that series."""
    everything = request.POST.get("all")
    choices = {}
    for job in jobs:
        appointment = job.appointment
        choice = everything or request.POST.get(f"series-{appointment.series_id}") or request.POST.get(f"choice-{appointment.pk}", "keep")
        if (choice == "use_new" and job.new_total is None) or not job.price_choice:
            # A job with no price to decide keeps its booked price and lines.
            choice = "keep"
        amount = None
        if choice == "custom":
            try:
                amount = decimal_from(request.POST.get(f"amount-{appointment.pk}", ""), f"{appointment}").quantize(Decimal("0.01"))
            except ValueError:
                amount = None
        choices[appointment.pk] = (choice, amount)
    return choices


def time_choices_from(request, jobs):
    """Each changed job's time choice from the form: "new" (the default) or
    "keep". "Take new time for all" sets every job at once (decision 0161)."""
    everything = request.POST.get("all_time")
    choices = {}
    for job in jobs:
        if job.time_changes:
            choice = everything or request.POST.get(f"time-{job.appointment.pk}", "new")
            choices[job.appointment.pk] = choice if choice in publishing.TIME_CHOICES else "new"
    return choices


def with_picks(jobs, post):
    """Give each job the choices its chips show: the defaults, or after a
    refused save what was picked, with an amount that is missing marked."""
    for job in jobs:
        pk = job.appointment.pk
        job.pick = post.get(f"choice-{pk}", "keep")
        job.amount_box = post.get(f"amount-{pk}", "")
        job.time_pick = post.get(f"time-{pk}", "new")
        job.amount_wrong = False
        if job.pick == "custom" and job.price_choice:
            try:
                decimal_from(job.amount_box, "")
            except ValueError:
                job.amount_wrong = True


def series_of(jobs, post):
    """[(series, its jobs, the choice picked for all of them)] for each series
    with more than one job in the list."""
    series = {}
    for job in jobs:
        if job.appointment.series_id:
            series.setdefault(job.appointment.series, []).append(job)
    return [(found, found_jobs, post.get(f"series-{found.pk}", "")) for found, found_jobs in series.items() if len(found_jobs) > 1]


def pricebook_publish(request, number):
    """Pick the effective date, see every booked job the draft would change,
    decide each, and publish."""
    require_manager(request)
    version = get_object_or_404(PricebookVersion, number=number)
    if version.is_published:
        return redirect("pricebook-version", number=number)
    form = PublishForm(request.POST or request.GET or None, initial={"effective_date": timezone.localdate()})
    jobs = affected_jobs(version, form.cleaned_data["effective_date"]) if form.is_valid() else None
    if request.method == "POST" and form.is_valid() and ({"publish", "all", "all_time"} & set(request.POST)):
        choices = choices_from(request, jobs)
        try:
            publish(version, form.cleaned_data["effective_date"], choices, user=request.user,
                    time_choices=time_choices_from(request, jobs))
        except (PublishError, ValueError) as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f"Published version {version.number}, in effect from {form.cleaned_data['effective_date']:%b %-d, %Y}.")
            return redirect("pricebook-version", number=number)
    with_picks(jobs or [], request.POST)
    context = {
        "version": version,
        "form": form,
        "jobs": jobs,
        "series": series_of(jobs or [], request.POST),
        "any_price": any(job.price_choice for job in jobs or []),
        "any_time": any(job.time_changes for job in jobs or []),
    }
    return render(request, "control/pricebook_publish.html", context)


def pricebook_booked_jobs(request, number):
    """The booked-job review of a published version: each booked job it
    prices differently that has no choice logged yet, as apply_size_classes
    leaves them (decision 0083), with its quoted price and its new one. Every
    job keeps its quoted price until the owner chooses."""
    version = get_object_or_404(PricebookVersion, number=number)
    if not version.is_published:
        return redirect("pricebook-publish", number=number)
    jobs = undecided_jobs(version)
    if request.method == "POST":
        require_manager(request)
        choices, times = choices_from(request, jobs), time_choices_from(request, jobs)
        try:
            with transaction.atomic():
                for job in jobs:
                    decide(version, job, *choices[job.appointment.pk], user=request.user,
                           time_choice=times.get(job.appointment.pk, "new"))
        except (PublishError, ValueError) as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f"Saved the choice for {len(jobs)} booked job{'s' if len(jobs) != 1 else ''}.")
            return redirect("pricebook-version", number=number)
    with_picks(jobs, request.POST)
    context = {
        "version": version,
        "jobs": jobs,
        "series": series_of(jobs, request.POST),
        "can_edit": user_is_manager(request.user),
        "any_price": any(job.price_choice for job in jobs),
        "any_time": any(job.time_changes for job in jobs),
    }
    return render(request, "control/pricebook_booked_jobs.html", context)
