"""The text templates (text-messages.md, decision 0133).

The wording is the owner's to edit in the control app (Account, Texts,
Templates) and is kept in MessageTemplate, with its change history. The
rules the wording can't change are in data/message-templates.yaml: the
consent a text needs, whether it waits out quiet hours, the placeholders it
may use and whether it must keep the STOP line. A template with no saved
wording uses the file's text, which a migration copied in to start.

review makes curly quotes, apostrophes and dashes plain, and refuses
wording that breaks the rules or runs past two parts for the encoding it
will use, on the edit screen and in the tests.

The reminder's preparation notes (decision 0136) are edited the same way
(PreparationNote, review_note). Which services each covers is in the data
file; notes_for gives a job's.
"""

import re
import string
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache

import yaml
from django.conf import settings
from django.utils import timezone

from . import sms

PREFIX = "Dixie Detail:"
STOP_LINE = "Reply STOP to stop texts."
# The line before decision 0139; saving names the new one.
OLD_STOP_LINE = "Reply STOP to opt out."
# Put before the STOP line in an unconfirmed job's text, for a template
# with confirm_line (the reminder, decision 0136).
CONFIRM_LINE = "Reply YES to confirm."
# Every template stays within two parts with the long sample details below,
# counted for the encoding it will use (messaging.sms).
MOST_PARTS = 2
# Long but realistic details, for the preview and the length check.
SAMPLE = {
    "service": "Monthly Maintenance", "date": "Wednesday, Sep 30", "time": "8:30 AM",
    "street": "12345 Long Example Mountain Road", "price": "$1,234.56", "phone": "(423) 380-9120",
    "staff_name": "Jordan", "eta": "8:25 AM", "payment_link": "https://pay.example.com/abcdefghij",
    "customer_name": "Alexandra", "review": "https://g.page/r/example00000000000/review",
    "make": "Mercedes-Benz", "model": "Sprinter 2500 High Roof", "vehicle": "2024 Mercedes-Benz Sprinter 2500 High Roof",
}


class TemplateError(ValueError):
    """A template is missing, unwritten, or uses a placeholder it may not."""


@dataclass(frozen=True)
class Rules:
    """What the data file fixes for one template."""

    key: str
    consent: str
    # "wait", "send", or "customer": send when the customer's own action
    # caused it right then, otherwise wait (decision 0142).
    quiet_hours: str
    placeholders: frozenset
    stop_line: bool
    sent: str
    default_text: str
    confirm_line: bool = False

    @property
    def needs_consent(self):
        return self.consent != "none"

    def waits(self, trigger):
        """Whether a text with this trigger waits out quiet hours."""
        if self.quiet_hours == "customer":
            return trigger != "customer"
        return self.quiet_hours != "send"


@dataclass(frozen=True)
class Template:
    rules: Rules
    text: str

    key = property(lambda self: self.rules.key)
    consent = property(lambda self: self.rules.consent)
    quiet_hours = property(lambda self: self.rules.quiet_hours)
    needs_consent = property(lambda self: self.rules.needs_consent)

    def placeholders(self):
        return placeholders_in(self.text)

    def render(self, unconfirmed=False, **details):
        """The text with the details filled in. For an unconfirmed job, a
        template with confirm_line gets "Reply YES to confirm." before its
        STOP line."""
        missing = self.placeholders() - details.keys()
        if missing:
            raise TemplateError(f"{self.key} needs {', '.join(sorted(missing))}")
        # An empty detail, such as a customer with no first name, is left
        # out with the space and comma it would leave (drop_empty).
        filled = {name: value if str(value).strip() else EMPTY for name, value in details.items()}
        text = drop_empty(" ".join(self.text.format(**filled).split()))
        if unconfirmed and self.rules.confirm_line:
            body = text.removesuffix(STOP_LINE).rstrip()
            text = f"{body} {CONFIRM_LINE}" + (f" {STOP_LINE}" if text.endswith(STOP_LINE) else "")
        return text


# Stands in for an empty detail until drop_empty takes it out.
EMPTY = "\x00"


def drop_empty(text):
    """The text with each empty detail left out, and the space and comma
    around it: "Hi {customer_name}, see you" reads "Hi, see you", "Thanks,
    {customer_name}!" reads "Thanks!" and "Hi {customer_name}." reads "Hi." """
    text = re.sub(r"\s*,\s*\x00(?=\s*[.,!?;:]|\s*$)", "", text)
    text = re.sub(r"\s*\x00", "", text)
    return " ".join(text.split())


QUIET_RULES = ("wait", "send", "customer")


def quiet_rule(entry):
    rule = entry["quiet_hours"]
    if rule not in QUIET_RULES:
        raise TemplateError(f"{entry['key']}: quiet_hours is wait, send or customer, not {rule!r}")
    return rule


def load(path=None):
    return yaml.safe_load((path or settings.DATA_DIR / "message-templates.yaml").read_text())


@lru_cache
def all_rules():
    """{key: Rules} for every template in the data file, in its order."""
    return {
        entry["key"]: Rules(
            key=entry["key"], consent=entry["consent"], quiet_hours=quiet_rule(entry),
            placeholders=frozenset(entry.get("placeholders") or ()), stop_line=bool(entry.get("stop_line")),
            sent=entry.get("sent", ""), default_text=entry.get("text") or "",
            confirm_line=bool(entry.get("confirm_line")),
        )
        for entry in load()["templates"]
    }


def rules_for(key):
    try:
        return all_rules()[key]
    except KeyError:
        raise TemplateError(f"There is no {key} text") from None


def saved_text(key):
    from .models import MessageTemplate

    return MessageTemplate.objects.filter(key=key).values_list("text", flat=True).first() or ""


def get(key):
    """The template as it is now: the saved wording, or the file's."""
    rules = rules_for(key)
    text = saved_text(key) or rules.default_text
    if not text:
        raise TemplateError(f"No wording for the {key} text yet")
    return Template(rules, text)


def all_templates():
    """{key: Template} for every template with wording."""
    found = {}
    for key in all_rules():
        try:
            found[key] = get(key)
        except TemplateError:
            continue
    return found


def placeholders_in(text):
    """The names in braces in text. Raises ValueError for a stray brace."""
    return {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}


@dataclass
class Review:
    """What saving this wording would do: the wording as it would be saved,
    the curly quotes and dashes made plain, the reasons it can't be saved,
    warnings, and the preview with its parts."""

    text: str
    changes: list
    problems: list
    warnings: list
    preview: str = None
    parts: sms.Parts = None

    @property
    def ok(self):
        return not self.problems


# The placeholders the owner renamed (decision 0138): saving refuses an old
# name, naming the new one.
RENAMED = {
    "day_and_date": "date", "arrival": "time", "total": "price", "business_phone": "phone", "preparation": "prep",
    "staff_first_name": "staff_name", "first_name": "customer_name", "review_link": "review",
}

# {make} and {model} side by side, in either order (decision 0137).
MAKE_NEXT_TO_MODEL = re.compile(r"\{make\}\s*\{model\}|\{model\}\s*\{make\}")


def review(key, text):
    rules = rules_for(key)
    text, changes = sms.plain(" ".join((text or "").split()))
    problems, warnings = [], []
    if not text.startswith(PREFIX + " "):
        problems.append(f'Start with "{PREFIX}", then a space.')
    try:
        fields = [(name, conversion, spec) for _, name, spec, conversion in string.Formatter().parse(text) if name is not None]
    except ValueError:
        problems.append("A brace is unmatched. Placeholders are written in braces, such as {service}.")
        return Review(text, changes, problems, warnings)
    used = {name for name, _, _ in fields}
    if any(conversion or spec or not name.isidentifier() for name, conversion, spec in fields):
        problems.append("A placeholder is a name in braces, such as {service}, with nothing else inside.")
    for old in sorted(used & RENAMED.keys()):
        problems.append(f"{{{old}}} is now {{{RENAMED[old]}}}.")
    wrong = {name for name in used if name.isidentifier()} - rules.placeholders - RENAMED.keys()
    if wrong:
        allowed = ", ".join("{" + name + "}" for name in sorted(rules.placeholders))
        problems.append(f"{', '.join('{' + name + '}' for name in sorted(wrong))} can't be used here. This text can use {allowed}.")
    if rules.stop_line and not text.endswith(STOP_LINE):
        old = f' "{OLD_STOP_LINE}" is the old line.' if OLD_STOP_LINE in text else ""
        problems.append(f'This text must end with "{STOP_LINE}"{old}')
    if problems:
        return Review(text, changes, problems, warnings)
    if MAKE_NEXT_TO_MODEL.search(text):
        warnings.append(
            "{make} and {model} are next to each other: use {vehicle} instead. It gives the year, make and model "
            'from what is known, where {make} {model} reads "vehicle vehicle" when neither is known.'
        )
    # The longest it can be: an unconfirmed job's, with the longest note.
    shown = Template(rules, text).render(unconfirmed=True, **sample_for(key))
    return measured(Review(text, changes, problems, warnings), shown, "With long details")


def measured(checked, shown, what):
    """checked with the preview, its parts, the warning for a character
    outside GSM-7 and the problem past MOST_PARTS."""
    counted = sms.parts(shown)
    others = sms.not_gsm(shown)
    if others:
        checked.warnings.append(
            f"{' '.join(others)} {'is' if len(others) == 1 else 'are'} outside the standard text alphabet, so the whole "
            f"text is sent as UCS-2, {sms.UCS2_PART} characters a part instead of {sms.GSM_PART}."
        )
    if counted.count > MOST_PARTS:
        checked.problems.append(f"{what} this is {counted.describe()}; keep it to {MOST_PARTS} parts.")
    checked.preview, checked.parts = shown, counted
    return checked


def sample_for(key, preparation=None):
    """The long sample details; the reminder's preparation is the longest
    note, or the one given."""
    if key != "reminder":
        return SAMPLE
    if preparation is None:
        preparation = max((note_text(note) for note in all_notes()), key=len, default="")
    return {**SAMPLE, "prep": preparation}


def check_wording(key, text):
    """The reasons the wording can't be saved for this text, or []."""
    return review(key, text).problems


def preview(key, text):
    """The wording, made plain, with the sample details, or None when it
    can't be shown."""
    try:
        return Template(rules_for(key), sms.plain(" ".join(text.split()))[0]).render(**sample_for(key))
    except (ValueError, KeyError, IndexError):
        return None


# Preparation notes (decision 0136) -----------------------------------------


@dataclass(frozen=True)
class NoteRules:
    key: str
    label: str
    services: tuple
    default_text: str


GENERAL_NOTE = "general"


@lru_cache
def note_rules():
    """{key: NoteRules}, in the data file's order."""
    return {
        entry["key"]: NoteRules(entry["key"], entry["label"], tuple(entry.get("services") or ()), entry.get("text") or "")
        for entry in load()["preparation_notes"]
    }


def all_notes():
    return list(note_rules())


def note_text(key):
    """The note as it is now: the saved one (which may be empty), or the file's."""
    from .models import PreparationNote

    saved = PreparationNote.objects.filter(key=key).values_list("text", flat=True).first()
    return note_rules()[key].default_text if saved is None else saved


def note_key_for(service_name):
    for rules in note_rules().values():
        if service_name in rules.services:
            return rules.key
    return GENERAL_NOTE


def notes_for(appointment):
    """The job's preparation notes, one per main service in line order,
    each once: add-ons change nothing, and a job with no service line gets
    the general note."""
    from appointments.models import AppointmentLine

    names = [
        line.service.name if line.service_id else line.description
        for line in appointment.lines.filter(kind=AppointmentLine.Kind.SERVICE).select_related("service").order_by("position", "id")
    ]
    keys = list(dict.fromkeys(note_key_for(name) for name in names)) or [GENERAL_NOTE]
    return " ".join(text for text in (note_text(key) for key in keys) if text)


def review_note(key, text):
    """What saving this note would do, as review does for wording: plain
    punctuation, no braces, and the whole reminder, for an unconfirmed job
    with long details and this note, within MOST_PARTS."""
    text, changes = sms.plain(" ".join((text or "").split()))
    problems, warnings = [], []
    if "{" in text or "}" in text:
        problems.append("A note can't use braces or placeholders: it is put into the reminder as written.")
        return Review(text, changes, problems, warnings)
    try:
        reminder = get("reminder")
    except TemplateError:
        return Review(text, changes, problems, warnings)
    shown = reminder.render(unconfirmed=True, **sample_for("reminder", text))
    return measured(Review(text, changes, problems, warnings), shown, "With this note and long details, the reminder")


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


# What {make}, {model} and {vehicle} read when the job's vehicle doesn't
# say, and for a job with more than one vehicle.
ONE_VEHICLE, SEVERAL_VEHICLES = "vehicle", "vehicles"


def vehicle_details(vehicles):
    """{make}, {model} and {vehicle} for a job's vehicles. {vehicle} is the
    year, make and model as on the booking, such as "2019 Toyota RAV4", from
    what is known. A make or model not known reads "vehicle", and a job
    with more than one vehicle reads "vehicles", so a text never shows a
    blank or "None". A job has one vehicle today; the list is for a job
    that one day holds several."""
    vehicles = [vehicle for vehicle in vehicles if vehicle is not None]
    if len(vehicles) > 1:
        return dict.fromkeys(("make", "model", "vehicle"), SEVERAL_VEHICLES)
    vehicle = vehicles[0] if vehicles else None
    make = " ".join((vehicle.make or "").split()) if vehicle else ""
    model = " ".join((vehicle.model or "").split()) if vehicle else ""
    year = str(vehicle.year) if vehicle and vehicle.year else ""
    return {
        "make": make or ONE_VEHICLE,
        "model": model or ONE_VEHICLE,
        "vehicle": " ".join(part for part in (year, make, model) if part) or ONE_VEHICLE,
    }


def job_vehicles(appointment):
    return [appointment.vehicle] if appointment.vehicle_id else []


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def short_date(moment):
    """{date}: the weekday and the short month, "Thursday, Dec 3", with no
    period, whatever the server's locale."""
    return f"{WEEKDAYS[moment.weekday()]}, {MONTHS[moment.month - 1]} {moment.day}"


def customer_name(customer):
    """{customer_name}: the first name only, or "" when the record has
    none, which render leaves out: "Hi {customer_name}," reads "Hi,"."""
    return " ".join((customer.first_name or "").split()) if customer else ""


def booking_details(appointment):
    """The details every booking text may use. The address is the street
    only: no city, ZIP or unit, so a text never carries a full address."""
    local = timezone.localtime(appointment.scheduled_start)
    address = appointment.service_address
    return {
        **vehicle_details(job_vehicles(appointment)),
        "service": service_name(appointment),
        "date": short_date(local),
        "time": f"{local:%-I:%M %p}",
        "street": address.line1 if address else "the address on your booking",
        "price": money(estimate_total(appointment)),
        "phone": business_phone(),
        "customer_name": customer_name(appointment.customer),
    }
