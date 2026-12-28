from decimal import Decimal

from django import template

from appointments import day_of
from control.service_names import short_name
from core import formats
from core.fields import format_phone
from control import blocked_time, email_links, phone_links
from core.scheduling import format_job_hours, format_minutes, format_table_hours
from publicapi.models import QuoteRequest

register = template.Library()


@register.filter
def money(value):
    """$1,234.50, or -$5.00 for a negative amount."""
    if value is None or value == "":
        return ""
    amount = Decimal(value)
    sign = "-" if amount < 0 else ""
    return f"{sign}${abs(amount):,.2f}"


@register.filter
def dollars(value):
    """A pricebook price in whole dollars, $330, or with its cents when it
    has any, $330.50 (decision 0184). Jobs and payments use money."""
    return money(value).removesuffix(".00")


@register.filter
def phone(value):
    """10 stored digits as (423) 555-0142."""
    return format_phone(value)


@register.filter
def duration(minutes):
    """90 as "1 hour 30 min", 30 as "30 min"."""
    if minutes is None or minutes == "":
        return ""
    return format_minutes(int(minutes))


@register.filter
def hours_duration(hours):
    """Stored hours, such as 7.5, as "7 hours 30 min"."""
    if hours is None or hours == "":
        return ""
    return format_job_hours(hours)


@register.filter
def table_hours(hours):
    """Stored hours in the pricebook's tables: 6.5 as "6:30"."""
    if hours is None or hours == "":
        return ""
    return format_table_hours(hours)


# A size in the pricebook's tables, "2 rows", where every table is about seats
# or cabs; anything else keeps its own words.
ROW_MEASURES = ("seats", "seat rows", "cab style")


@register.filter
def table_size(size):
    if size is None:
        return ""
    if size.vehicle_class.size_variant_measures in ROW_MEASURES:
        return f"{size.value} row{'' if size.value == 1 else 's'}"
    return size.label


@register.filter
def local_time(moment):
    """8:00 AM, in Eastern time: core.formats.clock."""
    return formats.clock(moment)


# The one formatter for each date and time (docs/guides/control-app-ui.md).
register.filter("long_date", formats.long_date)
register.filter("short_date", formats.short_date)
register.filter("list_date", formats.list_date)
register.filter("short_service", short_name)
register.filter("clock", formats.clock)
register.filter("short_clock", formats.short_clock)
register.filter("button_clock", formats.button_clock)
register.filter("short_when", formats.short_when)


register.filter("change_words", day_of.change_words)


@register.filter
def push_kind(entry):
    """A notification's kind, "Completed?" where the stored choice says Departed?."""
    return day_of.push_words(entry.get_category_display())


register.filter("push_words", day_of.push_words)


@register.simple_tag
def time_span(start, end):
    """8:00 AM–3:00 PM: core.formats.time_span."""
    return formats.time_span(start, end)


SERVICE_KINDS = ("service", "add_on", "custom")


@register.filter
def services(appointment, how=""):
    """What the job is, "Full Detail, Carpet Extraction", or with "short"
    in the names the chips use."""
    lines = [line.description for line in appointment.lines.all() if line.kind in SERVICE_KINDS]
    return ", ".join(short_name(line) if how == "short" else line for line in lines)


# Words shown in place of a status's own label: saving a price sends nothing.
REQUEST_STATUS = {QuoteRequest.Status.REPLIED: "Quoted"}


@register.filter
def request_status(item):
    """A website request's status in words. One with a saved price is Quoted,
    also when it is open again after its job was removed as a mistake."""
    status = item.status
    if status == QuoteRequest.Status.NEW and getattr(item, "is_quoted", False):
        status = QuoteRequest.Status.REPLIED
    return REQUEST_STATUS.get(status) or item.get_status_display()


@register.filter
def rule_text(text, is_manager):
    """A broken rule's words, with a Time Off event's title only for managers (decision 0167)."""
    return blocked_time.rule_text(text, is_manager)


@register.filter
def get_item(mapping, key):
    return mapping.get(key) if mapping else None


@register.filter
def percent(value):
    """9.750 as "9.75", 7.000 as "7", for a tax rate."""
    if value is None:
        return ""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


@register.filter
def notice_given(delta):
    """How much notice a cancellation gave, from the time between it and
    the job's start: "3 days, 4 hours' notice", "5 hours' notice"."""
    if delta is None:
        return ""
    if delta.total_seconds() <= 0:
        return "Canceled after the start time"
    hours = int(delta.total_seconds() // 3600)
    if hours < 1:
        return "Less than an hour's notice"
    days, hours = divmod(hours, 24)
    parts = [f"{days} day{'' if days == 1 else 's'}"] if days else []
    if hours:
        parts.append(f"{hours} hour{'' if hours == 1 else 's'}")
    text = ", ".join(parts)
    return text + ("' notice" if text.endswith("s") else "'s notice")


@register.filter
def pretty_json(value):
    """A stored JSON value, indented for reading."""
    import json

    return json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True)


@register.simple_tag(takes_context=True)
def call_url(context, number):
    """A call link for 10 stored digits: Quo's dialer on Android (decision 0149)."""
    return phone_links.call_url(number, context.get("request"))


@register.simple_tag(takes_context=True)
def text_url(context, number, body=""):
    """A text link for 10 stored digits: Quo's conversation on Android (decision 0149)."""
    return phone_links.text_url(number, body, context.get("request"))


@register.simple_tag(takes_context=True)
def email_url(context, address):
    """A link to write to address: the mail app on a phone, Gmail on a computer (decision 0190)."""
    return email_links.compose_url(context.get("request"), address)


@register.simple_tag(takes_context=True)
def on_phone(context):
    """Whether an email link opens here rather than in a new tab."""
    return email_links.is_phone(context.get("request"))
