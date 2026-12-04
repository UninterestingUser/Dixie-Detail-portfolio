"""The Price tab (decision 0155): the quick price check, the vehicle catalog's
search and queue, gift cards and the pricebook.

The quick price check answers "how much?" on a call. It makes the same
choices as Check availability and the website, prices them with the pricing
engine from the pricebook version in effect today, as the website's quote
does, and saves nothing."""

from decimal import Decimal

from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_safe

from billing import gift_cards
from billing.tax import tax_line
from customers.models import Address
from geo import service_area
from geo.verification import VerificationError
from pricebook.pricing import BookedByQuote, PricingError, price_job

from .availability_views import CREW_CHOICES, Search, find_place
from .catalog_views import queue_count
from .vehicle_picker import Picker
from .templatetags.control import money


class PriceCheck(Search):
    """The website's choices, priced; nothing is placed or saved."""

    def when_ready(self):
        today = timezone.localdate()
        self.priced = {}
        try:
            for crew in (None, 1, 2):
                self.priced[crew] = price_job(
                    self.service, self.vehicle_class, size_variant=self.size_variant, condition_level=self.level,
                    add_ons=self.chosen_add_ons, crew_size=crew, on=today, version=self.version,
                )
        except BookedByQuote:
            self.errors.append(f"{self.service} at condition level {self.level} is priced by hand: there is no set price. "
                               "Ask for photos, or book it with your own price from the customer's page.")
            self.priced = {}
            return
        except PricingError as error:
            self.errors.append(str(error))
            self.priced = {}
            return
        self.job = self.priced[None]
        street = self.params.get("street", "").strip()
        if street:
            try:
                found = find_place(street, self.params.get("zip", "").strip(), purpose="the tax can't be worked out")
            except VerificationError as error:
                self.errors.append(str(error))
            else:
                latitude, longitude, county = found
                place = Address(line1=street, state=service_area.home_state(), county=county,
                                zip_code=self.params.get("zip", "").strip(),
                                latitude=Decimal(str(latitude)), longitude=Decimal(str(longitude)))
                self.tax = tax_line(place, self.job.total_before_tax, today)

    tax = None
    priced = None

    @property
    def one_person(self):
        return self.priced[1].time_on_site.total_minutes

    @property
    def two_people(self):
        return self.priced[2].time_on_site.total_minutes

    @property
    def total_with_tax(self):
        return self.job.total_before_tax + self.tax.sales_tax if self.tax else None


@require_safe
def price(request):
    """The Price tab."""
    check = PriceCheck(request.GET)
    context = {"search": check, "crew_choices": CREW_CHOICES}
    if request.headers.get("HX-Request"):
        return render(request, "control/_price_check.html", context)
    waiting, totals = queue_count(), gift_cards.totals()
    context.update(
        catalog_picker=Picker(),
        queue_count=waiting,
        queue_line=f"{waiting} model{'' if waiting == 1 else 's'} waiting to be classified" if waiting else "No models waiting to be classified",
        gift_line=f"{money(totals.outstanding)} outstanding",
        gift_summary=f"{totals.open_cards} card{'' if totals.open_cards == 1 else 's'} with a balance · balances and history",
    )
    return render(request, "control/price.html", context)
