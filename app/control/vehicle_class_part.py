"""The year, make, model, class and size on a customer's vehicle screen
(decision 0168).

Year, make and model are the shared pick lists (vehicle_picker.py), or
typed for a vehicle not in them. Once all three are picked, the catalog's
classify() gives the class and size, and the vehicle is linked to its
catalog model. When the size depends on the vehicle, the website's question
is asked here too, and the answer sets the size. When the catalog gives no
class (the photo cards, the review queue, a year before the catalog, or a
vehicle typed because it is not in the lists), the class and size are left
to pick by hand, with a line saying why.

Only a manager can give a vehicle another class than the catalog's: it is
saved as the vehicle's own override, with a note such as "lifted". For
anyone else the catalog's class is read-only.

A vehicle whose year, make and model don't change keeps the class it has:
a catalog change reaches it only through the Differences screen. Changing
them classifies it again, and the screen shows the old class beside the new
one. Booked jobs keep their quoted prices either way.
"""

from django import forms
from django.db.models import Q

from publicapi import catalog
from staff.authorization import user_is_manager
from vehicles.classification.lookup import classify, first_catalog_year
from vehicles.models import SizeVariant, VehicleClass

from .vehicle_picker import Picker


def class_text(vehicle_class, size_variant):
    """"Large, three rows", or "No class"."""
    if vehicle_class is None:
        return "No class"
    return f"{vehicle_class}, {size_variant.label}" if size_variant else str(vehicle_class)


def same_text(one, other):
    return str(one or "").strip().casefold() == str(other or "").strip().casefold()


class VehicleClassForm(forms.Form):
    """The class and size fields the part shows; which ones depends on the
    catalog's answer and who is signed in."""

    size_answer = forms.ChoiceField(required=False)
    own_class = forms.BooleanField(required=False, label="Give it its own class")
    vehicle_class = forms.ModelChoiceField(queryset=VehicleClass.objects.none(), required=False, label="Vehicle class")
    size_variant = forms.ModelChoiceField(queryset=SizeVariant.objects.none(), required=False, label="Size")
    override_note = forms.CharField(
        required=False, max_length=500, label="Why it has its own class",
        widget=forms.Textarea(attrs={"rows": 2}), help_text="Such as lifted, or a long-bed conversion.",
    )

    def __init__(self, *args, question=None, keep_class=None, keep_size=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Retired classes and sizes are not offered, except the vehicle's own.
        self.fields["vehicle_class"].queryset = VehicleClass.objects.filter(
            Q(active=True, pending=False) | Q(pk=getattr(keep_class, "pk", None))
        ).order_by("sort_order", "name")
        self.fields["size_variant"].queryset = SizeVariant.objects.select_related("vehicle_class").filter(
            Q(active=True, vehicle_class__active=True, vehicle_class__pending=False) | Q(pk=getattr(keep_size, "pk", None))
        )
        self.fields["size_variant"].label_from_instance = lambda size: f"{size.vehicle_class}: {size.label}"
        if question is not None:
            self.fields["size_answer"].label = question.text
            self.fields["size_answer"].choices = [("", "Pick one")] + [(str(choice.size), choice.label) for choice in question.choices]


class ClassPart:
    """What the vehicle screen shows and saves for year, make, model, class
    and size. data is the posted form, or None for the first showing; initial
    holds a year, make and model to start from (Check availability's)."""

    def __init__(self, vehicle, user, data=None, initial=None, refresh=False):
        self.vehicle, self.is_manager, self.bound = vehicle, user_is_manager(user), data is not None
        values = data if self.bound else {**{"year": vehicle.year, "make": vehicle.make, "model": vehicle.model}, **(initial or {})}
        year, make, model = values.get("year"), values.get("make", ""), values.get("model", "")
        typed = self.bound and data.get("typed") == "1"
        if typed or (self.bound and refresh):
            # Drawn again after a change: a make or model the new year
            # doesn't have is dropped, as everywhere else.
            self.picker = Picker(year, make, model, typed=typed, can_type=True)
        else:
            self.picker = Picker.for_vehicle(year, make, model)
        picker = self.picker
        # What the class part was drawn for. Typed boxes don't draw it again
        # as they change, and a typed vehicle's class is picked by hand
        # whatever it says, so it is just "typed".
        self.key = "typed" if picker.typed else "|".join(("listed", str(picker.year or ""), picker.make, picker.model))
        # Whether the year, make or model differ from the saved vehicle's.
        self.changed = vehicle.pk is not None and not (
            picker.year == vehicle.year and same_text(picker.make, vehicle.make) and same_text(picker.model, vehicle.model)
        )
        self.result = self.lookup()
        self.catalog_class = self.result.vehicle_class if self.result else None
        # The catalog fills in the class of a new vehicle, one whose year,
        # make or model changed, and one with no class yet.
        self.fills = self.catalog_class is not None and (vehicle.pk is None or self.changed or vehicle.vehicle_class_id is None)
        if self.catalog_class is None:
            self.base_class = self.base_size = None
        elif self.fills:
            self.base_class, self.base_size = self.catalog_class, self.result.size_variant
        else:
            self.base_class, self.base_size = vehicle.vehicle_class, vehicle.size_variant
        # The size question, while the class is the catalog's.
        self.question = self.result.question if self.result and self.base_class == self.catalog_class else None
        # A save whose year, make and model aren't the ones the class part
        # was last drawn for (htmx didn't run): show it again to check.
        self.stale = self.bound and not refresh and data.get("shown_for") is not None and data.get("shown_for") != self.key
        # After a change of year, make or model, the class fields start again.
        reset = self.bound and (self.stale or (refresh and data.get("shown_for") not in (None, self.key)))
        self.form = VehicleClassForm(
            data if self.bound and not reset else None, initial=self.initial(), question=self.question,
            keep_class=vehicle.vehicle_class, keep_size=vehicle.size_variant,
        )
        self.reason = self.no_class_reason()

    # What the catalog says.

    def model_type(self):
        rows = catalog.models(self.picker.year, self.picker.make)["models"]
        return next((row["type"] for row in rows if row["name"] == self.picker.model), None)

    def lookup(self):
        picker = self.picker
        if picker.typed or not (picker.year and picker.make and picker.model):
            return None
        return classify(picker.year, picker.make, picker.model, vehicle_type=self.model_type())

    def no_class_reason(self):
        """One line on why the class and size are picked by hand."""
        if self.catalog_class is not None:
            return ""
        picker = self.picker
        if picker.typed:
            if picker.year and picker.year < first_catalog_year():
                return f"The catalog starts with {first_catalog_year()} models, so pick the class and size by hand."
            if picker.year or picker.make or picker.model:
                return "Not in the catalog's lists, so pick the class and size by hand."
            return "Pick the class and size by hand."
        if self.result is None:
            return "Pick the year, make and model and the catalog fills in the class, or pick it by hand."
        if self.result.in_review:
            return "This model year waits in the catalog's review queue, so pick the class and size by hand."
        return "The catalog has no class for this model (it goes to the photo cards), so pick the class and size by hand."

    # The fields.

    @property
    def manual(self):
        """The class and size are picked by hand: the catalog gives none."""
        return self.catalog_class is None

    @property
    def own_class(self):
        """A manager is giving the vehicle its own class."""
        if not self.is_manager or self.manual:
            return False
        if self.form.is_bound:
            return self.form["own_class"].value() in (True, "on", "true", "True")
        return bool(self.form.initial.get("own_class"))

    @property
    def keeps_override(self):
        """Someone who isn't a manager edits a vehicle with its own class: it stays."""
        return not self.is_manager and not self.manual and self.vehicle.class_overridden

    def initial(self):
        vehicle = self.vehicle
        initial = {"own_class": vehicle.class_overridden, "override_note": vehicle.class_override_note}
        if self.manual:
            keep = vehicle.pk is not None and not self.changed
            initial.update(vehicle_class=vehicle.vehicle_class if keep else None, size_variant=vehicle.size_variant if keep else None)
        elif vehicle.class_overridden:
            initial.update(vehicle_class=vehicle.vehicle_class, size_variant=vehicle.size_variant)
        else:
            initial.update(vehicle_class=self.base_class, size_variant=self.base_size)
        if self.question is not None and vehicle.size_variant and vehicle.size_variant.vehicle_class_id == getattr(self.catalog_class, "pk", None):
            initial["size_answer"] = str(vehicle.size_variant.value)
        return initial

    def chosen_size(self):
        """The size the answer picked so far gives, before saving."""
        value = self.form["size_answer"].value() if self.question is not None else None
        if value and str(value).isdigit():
            return self.catalog_class.size_variants.filter(value=int(value)).first() or self.base_size
        return self.base_size

    def answered_size(self, cleaned):
        """The size the answer to the question gives, or the base size."""
        answer = cleaned.get("size_answer")
        if self.question is not None and answer:
            return self.catalog_class.size_variants.filter(value=int(answer)).first()
        return self.base_size

    # Checking and saving.

    def is_valid(self):
        """Check the class fields; sets the outcome: vehicle_class,
        size_variant, and override ("set", "clear" or None) with its note."""
        form = self.form
        if self.stale:
            return False
        if not form.is_bound or not form.is_valid():
            return False
        cleaned = form.cleaned_data
        self.override, self.note = None, ""
        if self.manual:
            chosen_class, chosen_size = cleaned.get("vehicle_class"), cleaned.get("size_variant")
            if chosen_size and chosen_size.vehicle_class_id != getattr(chosen_class, "pk", None):
                form.add_error("size_variant", "Pick a size of the vehicle class above, or leave it blank.")
                return False
            self.vehicle_class, self.size_variant = chosen_class, chosen_size
            return True
        catalog_size = self.answered_size(cleaned)
        if self.keeps_override:
            self.vehicle_class, self.size_variant = self.vehicle.vehicle_class, self.vehicle.size_variant
            return True
        if self.own_class:
            chosen_class, chosen_size = cleaned.get("vehicle_class"), cleaned.get("size_variant")
            if chosen_class is None:
                form.add_error("vehicle_class", "Pick the vehicle's own class.")
                return False
            if chosen_size and chosen_size.vehicle_class_id != chosen_class.pk:
                form.add_error("size_variant", "Pick a size of the vehicle class above, or leave it blank.")
                return False
            if (chosen_class, chosen_size) != (self.catalog_class, catalog_size):
                note = cleaned.get("override_note", "").strip()
                if not note:
                    form.add_error("override_note", "Say why it has its own class, such as lifted.")
                    return False
                self.vehicle_class, self.size_variant, self.override, self.note = chosen_class, chosen_size, "set", note
                return True
        self.vehicle_class, self.size_variant = self.base_class, catalog_size
        if self.vehicle.class_overridden:
            self.override = "clear"
            if not self.fills:
                # As before: clearing the override keeps the recorded class,
                # which no longer beats the catalog.
                self.vehicle_class, self.size_variant = self.vehicle.vehicle_class, self.vehicle.size_variant
        return True

    def apply(self, vehicle):
        """Give vehicle (not saved) the checked class and size, its catalog
        model, and clear confirm_year once a year is entered."""
        vehicle.vehicle_class, vehicle.size_variant = self.vehicle_class, self.size_variant
        if self.result is not None:
            vehicle.vehicle_model = self.result.vehicle_model
        elif vehicle.pk is None or self.changed:
            vehicle.vehicle_model = None
        if vehicle.year is not None and (self.vehicle.pk is None or self.changed):
            vehicle.confirm_year = False

    # What the screen says.

    @property
    def shown(self):
        """The class and size saving gives, as the screen shows it before saving."""
        if self.manual:
            return None
        if self.keeps_override:
            return class_text(self.vehicle.vehicle_class, self.vehicle.size_variant)
        return class_text(self.base_class, self.chosen_size())

    @property
    def was(self):
        """The saved class, shown beside the catalog's new one when the year,
        make or model change it."""
        vehicle = self.vehicle
        if vehicle.pk is None or not self.fills or self.keeps_override:
            return ""
        if (vehicle.vehicle_class_id, vehicle.size_variant_id) == (getattr(self.base_class, "pk", None), getattr(self.chosen_size(), "pk", None)):
            return ""
        return class_text(vehicle.vehicle_class, vehicle.size_variant)

    @property
    def differs_from_catalog(self):
        """The saved class the vehicle keeps, when the catalog now gives another."""
        if self.manual or self.fills or self.vehicle.class_overridden:
            return False
        return self.vehicle.vehicle_class_id != self.catalog_class.pk
