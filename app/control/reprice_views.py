"""Reprice (decision 0177): a job's service, condition and add-ons as chips,
then the price, before or after tax, with what it was and what it becomes
beside it. The price is worked out here on every tap; what the screen sends
back is only what was picked and typed."""

import dataclasses
from decimal import Decimal, InvalidOperation

from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from appointments import booking
from appointments.models import Appointment
from billing import payments
from pricebook.models import Service
from pricebook.pricing import PricingError, add_on_rule_text, unfit_add_ons
from staff.authorization import user_is_manager

from . import job_changes
from .appointment_views import live_job
from .availability_views import priced_services
from .blocked_time import rule_text
from .forms import condition_chips
from .job_changes import JobChange, same_inputs
from .move_views import back_to
from .service_names import in_order

REASONS = ("Condition", "Customer asked", "Discount", "Other")
# The job's change history holds this many characters of a reason.
REASON_LENGTH = 100
# The parts of the screen the taps come from (their element ids).
SERVICE, PRICE = "reprice-service", "price"
# A tap on one of these changes what the job is priced from, so the price
# goes back to the price book's.
CHOICES = (SERVICE, "reprice-options")


class OverrideForm(forms.Form):
    """The reason box of the rules alert, as on Edit."""

    override_reason = forms.CharField(required=False, max_length=500, widget=forms.Textarea(attrs={"rows": 2, "required": True}))


def number(text):
    """A typed amount, or None: "341", "$1,234.50"."""
    try:
        amount = Decimal((text or "").replace("$", "").replace(",", "").strip())
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount < 0 or amount >= 1_000_000:
        return None
    return payments.money(amount)


class Repricing:
    """The screen's state: what is picked and typed, and what it comes to.
    data is what was sent, None when the screen opens; tapped is the part
    just tapped, None when it is saved."""

    def __init__(self, job, data=None, tapped=None):
        self.job, self.data, self.tapped = job, data, tapped
        self.errors = []
        self.day = booking.local_date(job.scheduled_start)
        self.original = booking.inputs_from_appointment(job)
        if self.original is not None:
            self.original.add_on_override = True
        # Only a booked job priced from the price book changes its services.
        self.offers_services = job.status == Appointment.Status.BOOKED and self.original is not None
        self.has_tax = job.service_address_id is not None
        lines = list(job.lines.all())
        self.kept_lines = [line for line in lines if line.kind not in booking.QUOTED_KINDS]
        self.kept_amount = sum((line.amount for line in self.kept_lines), Decimal("0.00"))
        self.was_price = payments.money(job.total_before_tax)
        self.was_total = payments.bill(job).total
        self.was_minutes = job.time_on_site_minutes
        # The total typed after tax whose cent the job still holds.
        self.was_typed = job.typed_total if self.was_total != payments.total_at(job, self.was_price) else None
        self.inputs = self.original
        self.takes_level = self.is_custom = False
        self.services, self.levels, self.add_ons = [], [], []
        if self.offers_services:
            self.read_services()
        self.changed = self.offers_services and not same_inputs(self.original, self.inputs)
        self.minutes = self.was_minutes
        self.price = self.total = None
        self.typed, self.typed_total = False, None
        self.read_price()
        self.read_reason()

    def get(self, name, default=""):
        return default if self.data is None else self.data.get(name, "")

    # What is picked -----------------------------------------------------------

    def read_services(self):
        original = self.original
        version = booking.version_for(self.day)
        self.services = priced_services(original.vehicle_class, original.size_variant, version)
        if original.service not in self.services:
            self.services.append(original.service)
        self.services = in_order(self.services)
        picked = self.get("service", str(original.service.pk))
        service = next((service for service in self.services if str(service.pk) == picked), None)
        if service is None:
            self.errors.append("Pick a service.")
            service = original.service
        same_service = service == original.service
        self.takes_level = bool(version and version.takes_condition_level(service))
        level = None
        if self.takes_level:
            choices, by_quote = condition_chips(version)
            sent = self.get("condition_level", str(original.condition_level or ""))
            level = next((number for number, _ in choices if str(number) == sent), choices[0][0] if choices else None)
            self.is_custom = str(level) in by_quote
            self.levels = [{"number": number, "text": text, "picked": number == level} for number, text in choices]
        self.level = level
        fits = version.add_on_ids_for(service) if version else set()
        own = {add_on.pk for add_on in original.add_ons}
        self.add_ons = list(Service.objects.filter(pk__in=fits | (own if same_service else set()), kind=Service.Kind.ADD_ON))
        self.add_ons = in_order(self.add_ons)
        wanted = {str(pk) for pk in own} if self.data is None else set(self.data.getlist("add_ons"))
        # By name, as Edit prices them, so the job's lines come in the same order.
        add_ons = sorted((add_on for add_on in self.add_ons if str(add_on.pk) in wanted), key=str)
        self.inputs = dataclasses.replace(
            original, service=service, condition_level=level, add_ons=add_ons, hand_amount=None, hand_minutes=None,
        )
        if self.is_custom:
            self.inputs.hand_minutes = self.read_minutes()
            # Compared below, once the price is read.
            self.inputs.hand_amount = original.hand_amount or Decimal("0.00")
        unfit = unfit_add_ons(version, service, add_ons) if version else []
        if unfit and not (same_service and own == {add_on.pk for add_on in add_ons}):
            words = "; ".join(add_on_rule_text(add_on, service) for add_on in unfit)
            self.errors.append(f"{words}. Take it off, or change the job with Edit.")

    def read_minutes(self):
        sent = self.get("hand_minutes", str(self.original.hand_minutes or "")).strip()
        self.minutes_shown = sent
        minutes = int(sent) if sent.isdigit() else None
        if minutes is None or not 45 <= minutes <= 24 * 60:
            self.missing_minutes = "Enter the time on site, 45 minutes or more."
            return None
        self.missing_minutes = "Use steps of 15 minutes." if minutes % 15 else ""
        return None if minutes % 15 else minutes

    # The price ----------------------------------------------------------------

    def with_tax(self, price):
        return payments.total_at(self.job, price)

    def book_price(self):
        """The job's price with no price typed: as it is while nothing is
        picked anew, or the price book's with the lines that stay, such as
        an on-site adjustment. None for Custom, which asks for one."""
        if self.is_custom:
            return self.was_price if self.original.hand_amount is not None else None
        if not self.changed:
            return self.was_price
        try:
            job = live_job(self.inputs, self.day)
        except PricingError as error:
            self.errors.append(str(error))
            return None
        self.minutes = job.time_on_site.total_minutes
        return payments.money(job.total_before_tax + self.kept_amount)

    def read_price(self):
        """The number in the field is in the way of the switch it was shown
        with (price_in); the switch (price_is) may have been tapped since."""
        self.after_tax = self.has_tax and self.get("price_is") == "after"
        shown_after = self.has_tax and self.get("price_in") == "after"
        found = self.found = self.book_price()
        if self.is_custom:
            self.minutes = self.inputs.hand_minutes
        sent = self.get("price").strip()
        amount = number(sent)
        typed = bool(sent) and self.data.get("priced", "") != sent
        if self.tapped in CHOICES and not self.is_custom:
            typed = False
        self.priced = ""
        self.kept_total = ""
        if not typed:
            self.price = found
            if found is not None:
                exact = self.with_tax(found)
                self.typed_total = self.was_typed if not self.changed else None
                self.total = self.typed_total or exact
                self.shown = self.priced = f"{self.total if self.after_tax else found:.2f}"
            else:
                self.shown = ""
                if self.is_custom:
                    self.missing_price = "Enter the price."
        elif amount is None:
            self.shown = sent
            self.errors.append("Enter the price as a number, such as 341.00.")
        else:
            self.typed = True
            if shown_after and not self.after_tax:
                # Kept so that switching back shows the same total.
                self.kept_total = f"{amount:.2f}"
                amount = payments.price_for_total(self.job, amount)[0]
            elif self.after_tax and not shown_after:
                kept = number(self.get("kept_total"))
                amount = kept if kept is not None and payments.price_for_total(self.job, kept)[0] == amount else self.with_tax(amount)
            elif not self.after_tax:
                self.kept_total = self.get("kept_total")
            if self.after_tax:
                self.price, self.typed_total = payments.price_for_total(self.job, amount)
                self.total = self.typed_total or self.with_tax(self.price)
            else:
                self.price, self.total = amount, self.with_tax(amount)
            self.shown = f"{amount:.2f}" if self.tapped != PRICE else sent
        if self.is_custom and self.price is not None:
            self.inputs.hand_amount = self.price - self.kept_amount
            if self.inputs.hand_amount <= 0:
                self.errors.append("A custom price must be more than zero.")
            self.changed = not same_inputs(self.original, self.inputs)
        # What the save sets after any new services: a typed price that
        # isn't already the one worked out.
        self.final_price = self.price if self.typed and not self.is_custom and self.price != found else None

    missing_price = missing_minutes = minutes_shown = ""

    @property
    def is_changed(self):
        return self.changed or self.final_price is not None or (self.typed and self.typed_total != self.was_typed)

    @property
    def lines(self):
        """The lines that stay when the job is re-priced, as they were and
        will be: a typed price makes the on-site adjustment up again."""
        rows = [[line.description, line.amount, line.amount] for line in self.kept_lines if line.description != booking.ADJUSTMENT_DESCRIPTION]
        was = sum((line.amount for line in self.kept_lines if line.description == booking.ADJUSTMENT_DESCRIPTION), Decimal("0.00"))
        now = was
        if self.final_price is not None:
            now = was + self.final_price - self.found if self.found is not None else was
        if was or now:
            rows.append([booking.ADJUSTMENT_DESCRIPTION, was, now])
        return rows

    # The reason -----------------------------------------------------------------

    def read_reason(self):
        """Condition picks itself while the condition is all that changed."""
        sent, self.reason_text = self.get("reason"), self.get("reason_text").strip()
        auto = self.get("reason_auto") == "1" and sent == "Condition"
        only_condition = self.changed and self.final_price is None and self.inputs.condition_level != self.original.condition_level and (
            self.inputs.service, {a.pk for a in self.inputs.add_ons}) == (self.original.service, {a.pk for a in self.original.add_ons})
        picked = "" if auto else sent
        self.reason_auto = only_condition and not picked
        self.reason_picked = "Condition" if self.reason_auto else picked if picked in REASONS else ""
        # Shown again only when the pick changed, so typing isn't interrupted.
        self.reason_moved = self.reason_picked != sent

    @property
    def reason(self):
        return self.reason_text if self.reason_picked == "Other" else self.reason_picked

    # Saving -----------------------------------------------------------------------

    def change(self):
        return JobChange.keeping(
            self.job, inputs=self.inputs if self.offers_services else None, reason=self.reason, final_price=self.final_price, typed=self.typed,
            typed_total=self.typed_total, text_customer=bool(self.get("text_customer")), override_reason=self.get("override_reason"),
        )

    def refusals(self):
        """What stops the save, said plainly."""
        found = list(self.errors)
        if self.missing_price:
            found.append(self.missing_price)
        if self.is_custom and self.missing_minutes:
            found.append(self.missing_minutes)
        if not found and not self.is_changed:
            return ["Nothing has changed yet."]
        if not self.reason:
            found.append("Give the reason." if self.reason_picked == "Other" else "Pick a reason.")
        elif len(self.reason) > REASON_LENGTH:
            found.append(f"Keep the reason to {REASON_LENGTH} characters.")
        return found


def job_of(pk):
    return get_object_or_404(Appointment.objects.select_related("customer", "vehicle", "service_address", "quote__service"), pk=pk)


def rules_alert(request, state, submitted=False):
    """The alert when the changed job no longer fits its day, as on Edit: a
    manager gives a reason; anyone else keeps the job as it fits."""
    broken = []
    if state.changed and not state.errors and not state.missing_price and not state.missing_minutes:
        try:
            broken = job_changes.rules_broken(state.change())
        except (PricingError, booking.BookingError) as error:
            state.errors.append(str(error))
    if not broken:
        return {}
    is_manager = user_is_manager(request.user)
    form = OverrideForm({"override_reason": state.get("override_reason")})
    if submitted and is_manager and not state.get("override_reason").strip():
        form.add_error("override_reason", "Give the reason for booking off hours.")
    return {"form": form, "alert": {
        "broken": [(start, [rule_text(reason.text, is_manager) for reason in reasons]) for start, reasons in broken],
        "dated": False, "is_manager": is_manager,
    }}


def context_for(request, state, **extra):
    return {
        "appointment": state.job, "state": state, "reasons": REASONS, "reason_length": REASON_LENGTH,
        "text_customer": state.data is None or bool(state.get("text_customer")), **extra,
    }


def appointment_reprice(request, pk):
    job = job_of(pk)
    if job.status == Appointment.Status.CANCELED:
        messages.error(request, "A canceled job has no price to change.")
        return redirect("appointment", pk=pk)
    back = back_to(request, reverse("appointment", args=[pk]))
    state = Repricing(job, request.POST if request.method == "POST" else None)
    errors, alert, needs_reason = [], {}, False
    if request.method == "POST":
        errors = state.refusals()
        if not errors:
            change = state.change()
            words = f"{payments.dollars(state.total)} with tax" if state.after_tax else payments.dollars(state.price)
            try:
                job_changes.save(request, change, lambda done: f"Repriced: {words}.")
            except booking.RulesBroken:
                needs_reason = True
            except (PricingError, booking.BookingError) as error:
                errors = [str(error)]
            else:
                return redirect(back)
    failed = bool(errors or needs_reason)
    if failed:
        state = Repricing(job_of(pk), request.POST)
        alert = rules_alert(request, state, submitted=needs_reason)
    return render(request, "control/reprice.html", context_for(request, state, errors=errors, back=back, next=back, **alert), status=400 if failed else 200)


@require_POST
def appointment_reprice_price(request, pk):
    """What the job was and becomes, as each chip is tapped or a price is
    typed (htmx), with the parts that depend on it swapped out of band."""
    tapped = request.headers.get("HX-Trigger", "")
    state = Repricing(job_of(pk), request.POST, tapped=tapped)
    return render(request, "control/_reprice_now.html", context_for(
        request, state, oob=True, swap_options=tapped == SERVICE, swap_price=tapped != PRICE, swap_minutes=tapped != "hand-minutes",
        **rules_alert(request, state)))
