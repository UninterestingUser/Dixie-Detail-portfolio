"""The price box of each add-on being added to a booked job, on Reprice and
Edit alike (decision 0188): its name and its standard price, to type over. An
add-on with no standard price for the vehicle, such as on a Full-size Van,
starts empty, with a time to pick."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from appointments.repricing import standard_price
from billing import payments

from .request_forms import TIME_ON_SITE_CHOICES, hours_and_minutes
from .service_names import short_name

# What an add-on adds to the job: 0:15 and up, in the on-site menu's steps.
ADD_ON_TIMES = [(15, hours_and_minutes(15)), *TIME_ON_SITE_CHOICES]


def number(text):
    """A typed amount, or None: "341", "$1,234.50"."""
    try:
        amount = Decimal((text or "").replace("$", "").replace(",", "").strip())
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount < 0 or amount >= 1_000_000:
        return None
    return payments.money(amount)


@dataclass
class Box:
    pk: int
    name: str
    price: str
    # The standard price the box was filled with, "" without one.
    standard: str
    minutes: str = ""

    @property
    def times(self):
        """The time menu's choices, only without a standard price."""
        return [] if self.standard else ADD_ON_TIMES


class AddOnBoxes:
    """The boxes for the add-ons being added, read from what was sent. A
    price left as it was filled in follows the standard price, so a new
    vehicle or date fills it in again."""

    def __init__(self, data, add_ons, version, vehicle_class, size_variant):
        self.rows, self.prices, self.minutes, self.missing = [], {}, {}, []
        for add_on in add_ons:
            found = standard_price(version, add_on, vehicle_class, size_variant) if version else None
            standard = f"{found.price:.2f}" if found else ""
            sent = data.get(f"add_on_price_{add_on.pk}") if data else None
            was = data.get(f"add_on_standard_{add_on.pk}", "") if data else ""
            box = Box(add_on.pk, short_name(add_on), standard if sent is None or (was and sent == was) else sent.strip(), standard)
            self.rows.append(box)
            amount = number(box.price)
            if amount is None:
                self.missing.append(f"Enter a price for {box.name}." if not box.price else f"Enter the {box.name} price as a number.")
            elif found is None or amount != found.price:
                self.prices[add_on.pk] = amount
            if found is None:
                box.minutes = data.get(f"add_on_minutes_{add_on.pk}", "") if data else ""
                if box.minutes in {str(minutes) for minutes, _ in ADD_ON_TIMES}:
                    self.minutes[add_on.pk] = int(box.minutes)
                else:
                    self.missing.append(f"Pick a time for {box.name}.")
        # Which boxes are shown, so they are drawn again only when that
        # changes and typing in one isn't interrupted.
        self.shown = ",".join(f"{box.pk}:{box.standard}" for box in self.rows)
        self.moved = self.shown != (data.get("add_on_boxes", "") if data else "")
