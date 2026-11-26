"""The text templates in data/message-templates.yaml, and the details a
booking text gives (text-messages.md)."""

import string
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache

import yaml
from django.conf import settings
from django.utils import timezone

PREFIX = "Dixie Detail:"
STOP_LINE = "Reply STOP to opt out."
# Carriers split a text longer than this into parts; every template stays
# within two parts with typical details.
LONGEST = 320


class TemplateError(ValueError):
    """A template is missing, unwritten, or uses a placeholder it may not."""


@dataclass(frozen=True)
class Template:
    key: str
    text: str
    consent: str
    waits_for_quiet_hours: bool

    @property
    def needs_consent(self):
        return self.consent != "none"

    def placeholders(self):
        return {name for _, name, _, _ in string.Formatter().parse(self.text) if name}

    def render(self, **details):
        missing = self.placeholders() - details.keys()
        if missing:
            raise TemplateError(f"{self.key} needs {', '.join(sorted(missing))}")
        return " ".join(self.text.format(**details).split())


def load(path=None):
    return yaml.safe_load((path or settings.DATA_DIR / "message-templates.yaml").read_text())


@lru_cache
def all_templates():
    """{key: Template} for every template with its wording written."""
    found = {}
    for entry in load()["templates"]:
        if entry.get("text"):
            found[entry["key"]] = Template(
                entry["key"], entry["text"], entry["consent"], entry["quiet_hours"] == "wait",
            )
    return found


def get(key):
    try:
        return all_templates()[key]
    except KeyError:
        raise TemplateError(f"No wording for the {key} text yet") from None


@lru_cache
def quo_words():
    """(opt-out words, opt-in words) Quo acts on by itself."""
    replies = load()["quo_automatic_replies"]
    return frozenset(replies["opt_out_words"]), frozenset(replies["opt_in_words"])


@lru_cache
def business_phone():
    """The business number as data/business.yaml writes it, "(423) 380-9120"."""
    return yaml.safe_load((settings.DATA_DIR / "business.yaml").read_text())["phone"]["number"]


def money(amount):
    return f"${Decimal(amount):,.2f}"


def service_name(appointment):
    """The job's main service: the quote's, or its first service line's."""
    if appointment.quote_id and appointment.quote.service_id:
        return appointment.quote.service.name
    line = appointment.lines.filter(kind="service").order_by("position").first()
    return line.description if line else "detail"


def estimate_total(appointment):
    """The job's total with its sales tax, as the booking showed it."""
    from billing.tax import tax_line_for_appointment

    total = appointment.total_before_tax
    tax = tax_line_for_appointment(appointment)
    return total + tax.sales_tax if tax else total


def booking_details(appointment):
    """The details every booking text may use. The address is the street
    only: no city, ZIP or unit, so a text never carries a full address."""
    local = timezone.localtime(appointment.scheduled_start)
    address = appointment.service_address
    return {
        "service": service_name(appointment),
        "day_and_date": f"{local:%A, %B} {local.day}",
        "arrival": f"{local:%-I:%M %p}",
        "street": address.line1 if address else "the address on your booking",
        "total": money(estimate_total(appointment)),
        "business_phone": business_phone(),
    }
