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

import datetime
import re
import string
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache

import yaml
from django.conf import settings
from django.utils import timezone

from . import placeholders, sms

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
# The sample job the preview and the two-part check show, as raw facts that
# go through the same formatters as a real text (messaging.placeholders):
# realistic worst cases, a long street, the longest main service in the
# catalog, a long vehicle name, the longest weekday (decision 0143), and the
# short pay link and a receipt paid three ways with a tip (decision 0144).
SAMPLE_START = (2026, 9, 30, 10, 30)  # Wednesday, Sep 30 at 10:30 AM
SAMPLE_ETA = (2026, 9, 30, 10, 32)  # rounds up to 10:35
SAMPLE_STREET = "10450 Old Long Example Mountain Road NE"
SAMPLE_TOTAL = Decimal("1234.56")
SAMPLE_CUSTOMER = "Alexandra"
SAMPLE_STAFF = "Jordan"
SAMPLE_VEHICLE = (2024, "Mercedes-Benz", "Sprinter 2500 High Roof")
# The short pay link on the business's own domain (decision 0144).
SAMPLE_PAYMENT_LINK = "https://api.dixiedetail.com/pay/7KQ4M9XP"
# A job's receipt page has its pay link's code (decision 0190).
SAMPLE_RECEIPT = "https://api.dixiedetail.com/receipt/7KQ4M9XP"
# A receipt paid three ways, with a tip.
SAMPLE_METHODS = ("cash_app_direct", "paypal", "card")
SAMPLE_TIP = Decimal("123.45")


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
    # Placeholders the wording must keep, such as the receipt's link.
    required: tuple = ()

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
            confirm_line=bool(entry.get("confirm_line")), required=tuple(entry.get("required") or ()),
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
    for name in rules.required:
        if name not in used:
            problems.append(f"This text must keep {{{name}}}.")
    if rules.stop_line and not text.endswith(STOP_LINE):
        old = f' "{OLD_STOP_LINE}" is the old line.' if OLD_STOP_LINE in text else ""
        problems.append(f'This text must end with "{STOP_LINE}"{old}')
    if problems:
        return Review(text, changes, problems, warnings)
    if MAKE_NEXT_TO_MODEL.search(text):
        warnings.append(
            'Better to use {vehicle} instead: {make} {model} reads "vehicle vehicle" when neither is known.'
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
            f"{' '.join(others)} {'is' if len(others) == 1 else 'are'} outside the standard text alphabet: "
            f"{sms.UCS2_PART} characters a part, not {sms.GSM_PART}."
        )
    if counted.count > MOST_PARTS:
        checked.problems.append(f"{what} this is {counted.describe()}; keep it to {MOST_PARTS} parts.")
    checked.preview, checked.parts = shown, counted
    return checked


def sample_for(key, preparation=None):
    """The long sample details; for a text that may use {prep} (the
    reminders), the preparation is the longest note, or the one given."""
    if "prep" not in rules_for(key).placeholders:
        return sample()
    if preparation is None:
        preparation = max((note_text(note) for note in all_notes()), key=len, default="")
    return {**sample(), "prep": preparation}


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
    with long details and this note, within MOST_PARTS; the advance
    reminder too where its wording has {prep} (decision 0169)."""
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
    checked = measured(Review(text, changes, problems, warnings), shown, "With this note and long details, the reminder")
    try:
        advance = get("advance_reminder")
    except TemplateError:
        return checked
    if "prep" in advance.placeholders():
        counted = sms.parts(advance.render(unconfirmed=True, **sample_for("advance_reminder", text)))
        if counted.count > MOST_PARTS:
            checked.problems.append(
                f"With this note and long details, the early reminder is {counted.describe()}; keep it to {MOST_PARTS} parts.")
    return checked


@lru_cache
def carrier_keywords():
    """{word: "help", "opt_out" or "opt_in"}: the carrier's keywords, which
    it answers by itself in its own standard wording (decision 0162)."""
    words = load()["carrier_keywords"]
    return {
        **{word: "help" for word in words["help_words"]},
        **{word: "opt_out" for word in words["opt_out_words"]},
        **{word: "opt_in" for word in words["opt_in_words"]},
    }


@lru_cache
def business_phone():
    """{phone}: the business number in data/business.yaml, through its
    formatter, "(423) 380-9120"."""
    return placeholders.phone(yaml.safe_load((settings.DATA_DIR / "business.yaml").read_text())["phone"]["number"])


def main_services(appointment):
    """The job's main services, in line order, never its add-ons: its
    service lines', or the quote's service when it has none."""
    names = [
        line.service.name if line.service_id else line.description
        for line in appointment.lines.filter(kind="service").select_related("service").order_by("position", "id")
    ]
    if not names and appointment.quote_id and appointment.quote.service_id:
        names = [appointment.quote.service.name]
    return names


def service_name(appointment):
    """{service} for a job: "Full Detail", or two joined with " + "."""
    return placeholders.service(main_services(appointment))


def estimate_total(appointment):
    """The job's total with its sales tax, as the booking showed it."""
    from billing.tax import tax_line_for_appointment

    total = appointment.total_before_tax
    tax = tax_line_for_appointment(appointment)
    return total + tax.sales_tax if tax else total


def job_vehicles(appointment):
    return [appointment.vehicle] if appointment.vehicle_id else []


def booking_fields(*, start, services, street, total, first_name, vehicles):
    """The details every booking text may use, each from its formatter."""
    return {
        **placeholders.vehicle_details(vehicles),
        "service": placeholders.service(services),
        "date": placeholders.date(start),
        "time": placeholders.time(start),
        "street": street,
        "price": placeholders.price(total),
        "phone": business_phone(),
        "customer_name": placeholders.customer_name(first_name),
    }


def booking_details(appointment):
    """The details every booking text may use. The address is the street
    only: no city, ZIP or unit, so a text never carries a full address."""
    return booking_fields(
        start=appointment.scheduled_start, services=main_services(appointment),
        street=placeholders.address_street(appointment.service_address), total=estimate_total(appointment),
        first_name=appointment.customer.first_name if appointment.customer else "", vehicles=job_vehicles(appointment),
    )


@dataclass(frozen=True)
class SampleVehicle:
    year: int
    make: str
    model: str


@lru_cache
def longest_main_service():
    services = yaml.safe_load((settings.DATA_DIR / "services.yaml").read_text())["services"]
    return max((entry["name"] for entry in services if entry.get("kind") == "main"), key=len)


def local_moment(parts):
    return timezone.make_aware(datetime.datetime(*parts))


def sample():
    """The sample job's details, for the preview and the two-part check,
    made by the same formatters as a real text."""
    return {
        **booking_fields(
            start=local_moment(SAMPLE_START), services=[longest_main_service()],
            street=placeholders.street(SAMPLE_STREET), total=SAMPLE_TOTAL, first_name=SAMPLE_CUSTOMER,
            vehicles=[SampleVehicle(*SAMPLE_VEHICLE)],
        ),
        "staff_name": placeholders.staff_name(SAMPLE_STAFF),
        "eta": placeholders.eta(local_moment(SAMPLE_ETA)),
        "payment_link": SAMPLE_PAYMENT_LINK,
        "receipt": SAMPLE_RECEIPT,
        "method": placeholders.method(SAMPLE_METHODS),
        "tip": placeholders.tip(SAMPLE_TIP),
        "review": settings.GOOGLE_REVIEW_URL,
    }
