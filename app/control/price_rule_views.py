"""Customer pricing rules on the customer page (decision 0171): managers
add, edit, end and delete them; everyone else sees them. Saving, editing or
ending one lists the customer's booked jobs whose price would change, to
re-quote the ones ticked. Nothing is texted to the customer."""

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from customers.models import Customer
from pricebook import customer_pricing
from pricebook.models import CustomerPriceRule
from staff.authorization import user_is_manager

from .customer_view import customer_part
from .service_names import short_name


def require_manager(request):
    if not user_is_manager(request.user):
        raise PermissionDenied("Only a manager can change a customer's pricing.")


class RuleForm(forms.ModelForm):
    class Meta:
        model = CustomerPriceRule
        fields = ["name", "kind", "value", "services", "all_vehicles", "vehicles", "starts_on", "ends_on", "note"]
        labels = {
            "name": "Name", "kind": "Kind", "value": "Value", "all_vehicles": "All of the customer's vehicles, and any added later",
            "vehicles": "Or only these vehicles", "starts_on": "Starts on", "ends_on": "Ends on",
        }
        help_texts = {
            "name": "Shown on the job's line, such as \"Grandfathered price\".",
            "value": "A percentage, or dollars.",
            "services": "A set price is for exactly one service.",
        }
        widgets = {
            "kind": forms.RadioSelect, "services": forms.CheckboxSelectMultiple, "vehicles": forms.CheckboxSelectMultiple,
            "starts_on": forms.DateInput(attrs={"type": "date"}), "ends_on": forms.DateInput(attrs={"type": "date"}),
            "note": forms.Textarea(attrs={"rows": 2}),
            "value": forms.NumberInput(attrs={"inputmode": "decimal", "step": "0.01"}),
            "all_vehicles": forms.CheckboxInput(attrs={"class": "switch", "role": "switch"}),
        }

    def __init__(self, *args, customer, **kwargs):
        super().__init__(*args, **kwargs)
        self.customer = customer
        # Chips, with no empty choice; the services say their short names.
        self.fields["kind"].choices = CustomerPriceRule.Kind.choices
        self.fields["services"].queryset = customer_pricing.priced_services()
        self.fields["services"].label_from_instance = short_name
        self.fields["vehicles"].queryset = customer.vehicles.order_by("-active", "make", "model", "year")
        self.fields["vehicles"].required = False

    def clean(self):
        cleaned = super().clean()
        kind, value = cleaned.get("kind"), cleaned.get("value")
        services = list(cleaned.get("services") or [])
        if value is not None and value < 0:
            self.add_error("value", "The value can't be negative.")
        if kind == CustomerPriceRule.Kind.PERCENT_OFF and value is not None and value > 100:
            self.add_error("value", "A percentage is at most 100.")
        if kind == CustomerPriceRule.Kind.SET_PRICE and len(services) != 1:
            self.add_error("services", "A set price is for exactly one service.")
        if not cleaned.get("all_vehicles") and not cleaned.get("vehicles"):
            self.add_error("vehicles", "Pick the vehicles, or tick all of the customer's vehicles.")
        starts, ends = cleaned.get("starts_on"), cleaned.get("ends_on")
        if starts and ends and ends < starts:
            self.add_error("ends_on", "The end can't be before the start.")
        return cleaned


def rule_rows(customer):
    """Each rule on one line, ended ones last and grayed out."""
    today = timezone.localdate()
    rows = []
    for rule in customer.price_rules.prefetch_related("services", "vehicles__vehicle_class", "vehicles__size_variant"):
        rows.append({
            "rule": rule, "text": customer_pricing.describe(rule), "dates": customer_pricing.dates_text(rule),
            "ended": customer_pricing.is_ended(rule, today), "retired": customer_pricing.retired_only(rule),
        })
    return sorted(rows, key=lambda row: row["ended"])


def rule_form(request, customer_pk, pk=None):
    customer = get_object_or_404(Customer, pk=customer_pk)
    rule = get_object_or_404(CustomerPriceRule, pk=pk, customer=customer) if pk else None
    if request.method == "POST":
        require_manager(request)
    form = RuleForm(request.POST or None, instance=rule, customer=customer)
    if request.method == "POST" and form.is_valid():
        saved = form.save(commit=False)
        saved.customer = customer
        if rule is None:
            saved.created_by = request.user
        saved._change_reason = "Changed in the control app" if rule else "Added in the control app"
        saved.save()
        form.save_m2m()
        for warning in customer_pricing.overlaps(saved):
            messages.warning(request, warning)
        messages.success(request, f"Saved {saved.name}.")
        return redirect(jobs_url(customer, saved))
    return render(request, "control/price_rule_form.html", {"form": form, "customer": customer, "rule": rule,
                                                            "is_manager": user_is_manager(request.user)})


def jobs_url(customer, rule):
    return reverse("price-rule-jobs", args=[customer.pk]) + f"?rule={rule.pk}"


@require_POST
def rule_end(request, pk):
    require_manager(request)
    rule = get_object_or_404(CustomerPriceRule, pk=pk)
    today = timezone.localdate()
    rule.ends_on = max(today, rule.starts_on) if rule.starts_on else today
    rule._change_reason = "Ended in the control app"
    rule.save(update_fields=["ends_on"])
    messages.success(request, f"Ended {rule.name}: it applies to jobs up to {rule.ends_on:%b %-d, %Y}.")
    return redirect(jobs_url(rule.customer, rule))


@require_POST
def rule_delete(request, pk):
    require_manager(request)
    rule = get_object_or_404(CustomerPriceRule, pk=pk)
    if rule.is_used:
        messages.error(request, f"{rule.name} is on a job, so it can't be deleted. End it instead.")
        return customer_part(rule.customer_id, "pricing")
    customer = rule.customer
    name = rule.name
    rule.delete()
    messages.success(request, f"Deleted {name}.")
    return redirect(reverse("price-rule-jobs", args=[customer.pk]) + "?deleted=" + name)


def rule_jobs(request, customer_pk):
    """The customer's booked jobs whose price would change, each ticked, to
    update with "Update selected"."""
    customer = get_object_or_404(Customer, pk=customer_pk)
    rule = CustomerPriceRule.objects.filter(pk=request.GET.get("rule") or 0, customer=customer).first()
    name = rule.name if rule else request.GET.get("deleted", "") or "rule removed"
    if request.method == "POST":
        require_manager(request)
        changed = customer_pricing.update_jobs(customer, request.POST.getlist("job"), request.POST.get("name") or name)
        messages.success(request, f"Updated {changed} job{'s' if changed != 1 else ''}. Nothing was texted to the customer."
                         if changed else "No jobs updated.")
        return customer_part(customer.pk, "pricing")
    affected = customer_pricing.affected_jobs(customer)
    if not affected:
        messages.info(request, "No booked job's price changes.")
        return customer_part(customer.pk, "pricing")
    return render(request, "control/price_rule_jobs.html", {"customer": customer, "affected": affected, "name": name,
                                                            "is_manager": user_is_manager(request.user)})
