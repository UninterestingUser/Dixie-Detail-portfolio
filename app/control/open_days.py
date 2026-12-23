"""The open days of a job, two weeks at a time, for Move, Price & book and
a quote request (decisions 0177, 0180 and 0186): each day in the control app's scheduling window
with its open start times, or why it has none, from the availability check."""

import datetime

from django.utils import timezone

from core import formats
from scheduling import availability
from scheduling.models import CONTROL_APP, SchedulingSettings

# The days in one batch of the list.
BATCH = datetime.timedelta(days=14)
DAY = datetime.timedelta(days=1)


def parse_day(text):
    try:
        return datetime.date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


class Picked:
    """The time chosen: one from the list ("2026-12-30T08:30"), or a day's
    Override ("override-2026-12-30") with its own time and reason."""

    def __init__(self, data):
        self.value = data.get("start", "")
        self.is_override = self.value.startswith("override-")
        self.start = self.day = self.time = None
        self.reason = ""
        if self.is_override:
            self.day = parse_day(self.value.removeprefix("override-"))
            if self.day:
                self.time = data.get(f"time-{self.day}", "")
                self.reason = data.get(f"reason-{self.day}", "").strip()
        elif "T" in self.value:
            day, self.time = self.value.split("T", 1)
            self.day = parse_day(day)
        try:
            clock = datetime.time.fromisoformat(self.time or "")
        except ValueError:
            return
        if self.day:
            self.start = timezone.make_aware(datetime.datetime.combine(self.day, clock.replace(second=0, microsecond=0, tzinfo=None)))


def short_reason(day):
    """The one or two words for a day with no open start time: Closed,
    Time off, Too soon, Too far ahead, Booked or Doesn't fit."""
    texts = [reason.text for reason in day.reasons]
    if any(text.startswith("Closed") or text.endswith("is a closed day") for text in texts):
        return "Closed"
    if any(text.startswith("Time Off") for text in texts):
        return "Time off"
    if any(text.startswith("Too soon") for text in texts):
        return "Too soon"
    if any(text.startswith("Past the") for text in texts):
        return "Too far ahead"
    if day.reasons or not day.slots:
        return "Closed"
    rules = [{reason.rule for reason in slot.reasons} for slot in day.closed_slots]
    if any("capacity" in found for found in rules):
        return "Booked"
    # A lead time in hours closes the start times before it, one by one.
    if all(any(reason.text.startswith("Too soon") for reason in slot.reasons) for slot in day.closed_slots):
        return "Too soon"
    if all("time_off" in found for found in rules):
        return "Time off"
    return "Doesn't fit"


def day_batch(job, first, *, through=None, exclude=None):
    """(rows, the day the next batch starts or None at the end) for the open
    days from first: two weeks, or through a later day, within the control
    app's scheduling window. Only those dates are checked."""
    today = timezone.localdate()
    end = SchedulingSettings.get().last_bookable_date(today, CONTROL_APP)
    first = max(first, today)
    last = min(max(first + BATCH - DAY, through or first), end)
    if first > end:
        return [], None
    rows = []
    for day in availability.open_times(job, first, last, channel=CONTROL_APP, exclude=exclude):
        times = [{"value": f"{slot.local_time:{day.date}T%H:%M}", "label": formats.button_clock(slot.start), "words": formats.clock(slot.start)}
                 for slot in day.open_slots]
        rows.append({"date": day.date, "key": day.date.isoformat(), "times": times, "many": len(times) > 3,
                     "reason": None if times else short_reason(day)})
    return rows, (last + DAY if last < end else None)
