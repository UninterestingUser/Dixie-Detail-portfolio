"""The year, make and model dropdowns, the same everywhere in the control app:
Check availability, the quick price check, the Vehicle Catalog search and a
customer's vehicle. Year, then make, then model, each filtered by the one
before, from the catalog the website's booking form uses
(publicapi.catalog). A customer's vehicle that isn't in the catalog, such as
one older than the catalog's first year, can be typed instead."""

import re

from django.shortcuts import render
from django.views.decorators.http import require_safe

from publicapi import catalog


def year_number(value):
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None


class Picker:
    """The three lists and what is picked in each. A make or model that
    isn't in its list is dropped, so changing the year clears the make and
    model, and changing the make clears the model."""

    def __init__(self, year=None, make="", model="", typed=False, can_type=False):
        self.can_type, self.typed = can_type, typed and can_type
        self.year, self.make, self.model = year_number(year), str(make or "").strip(), str(model or "").strip()
        if self.typed:
            self.years = self.makes = self.models = []
            return
        self.years = catalog.years()["years"]
        if self.year not in self.years:
            self.year = None
        self.makes = catalog.makes(self.year)["makes"] if self.year else []
        # The catalog's own spelling of a make typed another way, such as "TOYOTA".
        self.make = next((make for make in self.makes if make.casefold() == self.make.casefold()), "")
        self.models = [row["name"] for row in catalog.models(self.year, self.make)["models"]] if self.make else []
        self.model = next((model for model in self.models if model.casefold() == self.model.casefold()), "")

    @classmethod
    def for_vehicle(cls, year, make, model):
        """A customer's vehicle: the lists, or the typed boxes when the vehicle
        isn't in the catalog."""
        picker = cls(year, make, model, can_type=True)
        if (year or make or model) and (picker.year, picker.make.casefold(), picker.model.casefold()) != (
            year_number(year), str(make or "").strip().casefold(), str(model or "").strip().casefold()
        ):
            return cls(year, make, model, typed=True, can_type=True)
        return picker


@require_safe
def vehicle_picker(request):
    """The three lists again after a change, or the typed boxes (htmx)."""
    params = request.GET
    picker = Picker(params.get("year"), params.get("make"), params.get("model"),
                    typed=params.get("typed") == "1", can_type=params.get("can_type") == "1")
    prefix = params.get("prefix", "")
    return render(request, "control/_vehicle_picker.html",
                  {"picker": picker, "refresh": True, "prefix": prefix if re.fullmatch(r"[a-z_-]{1,20}", prefix) else ""})
