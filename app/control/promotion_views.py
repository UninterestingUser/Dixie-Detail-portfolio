"""Promotions (decision 0189), under More, Pricing, for managers: the named
sales priced into every booking made while they run, every Full service
gift card sold then, or both (decision 0199). Adding, editing or
ending one never changes a booked job."""

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core import formats
from pricebook.customer_pricing import priced_services
from pricebook.models import Service
from promotions.models import Promotion
from staff.authorization import user_is_manager

from .service_names import in_order, short_name
from .templatetags.control import money

GROUPS = [("Main", Service.Kind.MAIN), ("Add-ons", Service.Kind.ADD_ON), ("Maintenance", Service.Kind.MAINTENANCE_PLAN)]


def require_manager(request):
    if not user_is_manager(request.user):
        raise PermissionDenied("Only a manager can see and change promotions.")


def sales():
    """The promotions this screen keeps: percent or dollars off with both
    dates. Vouchers, codes and the ones imported with past jobs aren't here."""
    return Promotion.objects.filter(kind__in=Promotion.SALES, starts_on__isnull=False, ends_on__isnull=False, promo_code__isnull=True)


def state(promotion, today):
    if not promotion.active or promotion.ends_on < today:
        return "ended"
    return "upcoming" if promotion.starts_on > today else "active"


class PromotionForm(forms.ModelForm):
    class Meta:
        model = Promotion
        fields = ["name", "starts_on", "ends_on", "kind", "value", "applies_to", "services"]
        labels = {"name": "Name", "starts_on": "First day", "ends_on": "Last day", "kind": "Type", "value": "Amount", "applies_to": "Applies to"}
        help_texts = {"name": "Customers see it.", "value": "Dollars come off once a job.", "services": ""}
        widgets = {
            "kind": forms.RadioSelect, "applies_to": forms.RadioSelect, "services": forms.CheckboxSelectMultiple,
            "starts_on": forms.DateInput(attrs={"type": "date"}), "ends_on": forms.DateInput(attrs={"type": "date"}),
            "value": forms.NumberInput(attrs={"inputmode": "decimal", "step": "0.01"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kind"].choices = [(Promotion.Kind.PERCENT_OFF, "Percent"), (Promotion.Kind.AMOUNT_OFF, "Dollars")]
        for name in ("starts_on", "ends_on"):
            self.fields[name].required = True
        services = priced_services()
        if self.instance.pk:
            # One off the price list since stays picked until it is taken off.
            services = (services | Service.objects.filter(pk__in=self.instance.service_ids)).distinct()
        self.fields["services"].queryset = services
        self.fields["services"].required = True
        self.fields["services"].error_messages["required"] = "Pick at least one."
        self.kinds = {service.pk: service.kind for service in services}
        self.fields["services"].widget.choices = [(service.pk, short_name(service)) for service in in_order(services)]

    @property
    def service_groups(self):
        """[(heading, chips)]: Main, Add-ons, Maintenance."""
        chips = list(self["services"])
        return [(heading, [chip for chip in chips if self.kinds[int(str(chip.data["value"]))] == kind]) for heading, kind in GROUPS]

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        taken = Promotion.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).first()
        if taken is not None:
            raise forms.ValidationError("Another promotion has that name." if taken in sales() else "A past import or code has that name.")
        return name

    def clean(self):
        cleaned = super().clean()
        value, starts, ends = cleaned.get("value"), cleaned.get("starts_on"), cleaned.get("ends_on")
        if value is not None and value <= 0:
            self.add_error("value", "Enter more than zero.")
        elif value is not None and cleaned.get("kind") == Promotion.Kind.PERCENT_OFF and value > 100:
            self.add_error("value", "A percent is at most 100.")
        if starts and ends and ends < starts:
            self.add_error("ends_on", "The last day can't be before the first.")
        return cleaned


def amount_words(promotion):
    if promotion.kind == Promotion.Kind.PERCENT_OFF:
        return f"{promotion.value.normalize():f}% off"
    return f"{money(promotion.value)} off"


def promotions(request):
    require_manager(request)
    today = timezone.localdate()
    found = {"active": [], "upcoming": [], "ended": []}
    for promotion in sales().prefetch_related("services").order_by("starts_on", "name"):
        found[state(promotion, today)].append({
            "promotion": promotion, "amount": amount_words(promotion),
            "dates": f"{formats.month_day(promotion.starts_on)} to {formats.month_day(promotion.ends_on)}",
            "services": ", ".join(short_name(service) for service in in_order(promotion.services.all())) or "No services",
        })
    found["ended"].reverse()
    return render(request, "control/promotions.html", {"groups": [("Active", found["active"]), ("Upcoming", found["upcoming"]), ("Ended", found["ended"])]})


def promotion_form(request, pk=None):
    require_manager(request)
    promotion = get_object_or_404(sales(), pk=pk) if pk else None
    today = timezone.localdate()
    dates = (promotion.starts_on, promotion.ends_on) if promotion else None
    now = state(promotion, today) if promotion else ""
    form = PromotionForm(request.POST or None, instance=promotion)
    if request.method == "POST" and form.is_valid():
        saved = form.save(commit=False)
        # One ended early runs again only when it is given new dates.
        if dates and (saved.starts_on, saved.ends_on) != dates:
            saved.active = True
        saved._change_reason = "Changed in the control app" if promotion else "Added in the control app"
        saved.save()
        form.save_m2m()
        messages.success(request, "Saved.")
        return redirect("promotions")
    return render(request, "control/promotion_form.html", {
        "form": form, "promotion": promotion, "state": now, "ended_early": now == "ended" and not promotion.active,
        "is_used": promotion.is_used if promotion else False,
    })


@require_POST
def promotion_end(request, pk):
    """It stops at once: nothing priced from now on gets it."""
    require_manager(request)
    promotion = get_object_or_404(sales(), pk=pk)
    today = timezone.localdate()
    if state(promotion, today) == "ended":
        messages.info(request, "Already ended.")
        return redirect("promotions")
    promotion.active = False
    promotion.ends_on = max(today, promotion.starts_on)
    promotion._change_reason = "Ended in the control app"
    promotion.save(update_fields=["active", "ends_on"])
    messages.success(request, "Ended.")
    return redirect("promotions")


@require_POST
def promotion_delete(request, pk):
    require_manager(request)
    promotion = get_object_or_404(sales(), pk=pk)
    if promotion.is_used:
        messages.error(request, "It has been used. End it instead.")
        return redirect("promotion", pk=pk)
    promotion.delete()
    messages.success(request, "Deleted.")
    return redirect("promotions")
