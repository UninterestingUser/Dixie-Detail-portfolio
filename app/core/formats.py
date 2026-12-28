"""How the control app writes a date or a time (docs/guides/control-app-ui.md):
one formatter for each, in Eastern time, date first.

- long_date: "Dec 19 – Saturday", where there's room.
- short_date: "Dec 19 – Sat", where there isn't.
- clock: "8:00 AM".
- full_date: "Dec 19, 2026", always with its year, on a receipt.

A date outside the current year carries its year: "Dec 19, 2025 – Friday".
"""

import datetime

from django.utils import timezone

DASH = "–"


def local_day(value):
    """The Eastern date of a moment, or the date itself."""
    if isinstance(value, datetime.datetime):
        return timezone.localtime(value).date() if timezone.is_aware(value) else value.date()
    return value


def month_day(day):
    text = f"{day:%b} {day.day}"
    if day.year != timezone.localdate().year:
        text += f", {day.year}"
    return text


def long_date(value):
    """ "Dec 19 – Saturday"."""
    if not value:
        return ""
    day = local_day(value)
    return f"{month_day(day)} {DASH} {day:%A}"


def short_date(value):
    """ "Dec 19 – Sat"."""
    if not value:
        return ""
    day = local_day(value)
    return f"{month_day(day)} {DASH} {day:%a}"


def full_date(value):
    """ "Dec 19, 2026", always with the year: a receipt is kept."""
    if not value:
        return ""
    day = local_day(value)
    return f"{day:%b} {day.day}, {day.year}"


def list_date(value):
    """ "Jan 2 – Sat", in a list of the days ahead, where the year is plain
    and the day's times need the room."""
    if not value:
        return ""
    day = local_day(value)
    return f"{day:%b} {day.day} {DASH} {day:%a}"


def clock(value):
    """ "8:00 AM", for a moment (in Eastern time) or a time of day."""
    if value is None or value == "":
        return ""
    if isinstance(value, datetime.datetime):
        value = timezone.localtime(value) if timezone.is_aware(value) else value
    return f"{value.hour % 12 or 12}:{value.minute:02d} {'AM' if value.hour < 12 else 'PM'}"


def time_span(start, end):
    """ "8:00 AM–3:00 PM", or "8:00–11:00 AM" within one half of the day."""
    first, last = clock(start), clock(end)
    if first[-2:] == last[-2:]:
        first = first[:-3]
    return f"{first}{DASH}{last}"


def button_clock(value):
    """ "8:00", without AM or PM: only on start-time buttons, where the day's
    times are side by side, and under a job's start in a list, "to 1:00"
    (the two exceptions in docs/guides/control-app-ui.md)."""
    text = clock(value)
    return text.rsplit(" ", 1)[0] if text else ""


def short_clock(value):
    """ "8 AM", or "8:30 AM" when the minutes matter: for a range such as quiet hours."""
    if value is None or value == "":
        return ""
    return f"{value.hour % 12 or 12} {'AM' if value.hour < 12 else 'PM'}" if value.minute == 0 else clock(value)


def short_when(value):
    """ "Dec 19 – Sat, 8:00 AM"."""
    if not value:
        return ""
    return f"{short_date(value)}, {clock(value)}"
