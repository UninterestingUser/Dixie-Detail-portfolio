"""Time on site, and the scheduling settings it reads.

Time on site = setup + service time + breakdown, rounded to the nearest 15
minutes (decision 0056). Setup and breakdown are minutes for one person,
divided by the number of people on the job. The values are the scheduling
settings in the database (scheduling.models), seeded from
data/booking-rules.yaml and changed on the control app's scheduling
settings screen. A booked job keeps the minutes it was booked with.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import cache

import yaml
from django.conf import settings


@dataclass(frozen=True)
class SchedulingValues:
    setup_minutes_one_person: int
    breakdown_minutes_one_person: int
    time_on_site_rounding_minutes: int


def current_values():
    """The setup, breakdown and rounding settings in effect now."""
    from scheduling.models import SchedulingSettings

    row = SchedulingSettings.get()
    return SchedulingValues(
        setup_minutes_one_person=row.setup_minutes_one_person,
        breakdown_minutes_one_person=row.breakdown_minutes_one_person,
        time_on_site_rounding_minutes=row.time_on_site_rounding_minutes,
    )


@cache
def automatic_assignment():
    """Whether, with no default staff (decision 0107), the only qualified
    active staff member is assigned to a one-person job (decision 0061),
    from data/booking-rules.yaml. On at launch."""
    rules = yaml.safe_load((settings.DATA_DIR / "booking-rules.yaml").read_text())
    return bool(rules["staff_assignment"]["automatic_when_one_qualified"])


def round_to_nearest(minutes, step):
    """Round minutes to the nearest step, an exact half step up."""
    steps = (Decimal(minutes) / step).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return int(steps) * step


@dataclass(frozen=True)
class TimeOnSite:
    setup_minutes: int
    service_minutes: int
    breakdown_minutes: int
    # The sum, rounded to the nearest rounding step.
    total_minutes: int

    @property
    def hours(self):
        return Decimal(self.total_minutes) / 60


def time_on_site(service_minutes, crew_size, values=None):
    """Setup and breakdown, divided by the number of people, around the crew's
    service time: 30 + 30 minutes for one person, 15 + 15 for two at launch.
    The total is rounded to the nearest 15 minutes (the rounding setting)."""
    if crew_size not in (1, 2):
        raise ValueError("A crew is one or two people.")
    values = values or current_values()
    setup = round_to_nearest(Decimal(values.setup_minutes_one_person) / crew_size, 1)
    breakdown = round_to_nearest(Decimal(values.breakdown_minutes_one_person) / crew_size, 1)
    total = round_to_nearest(setup + service_minutes + breakdown, values.time_on_site_rounding_minutes)
    return TimeOnSite(setup, service_minutes, breakdown, total)


def format_minutes(minutes):
    """A length of time in hours and minutes, never decimals (decision
    0176): 25 as "25 min", 60 as "1 hour", 420 as "7 hours" and 450 as
    "7 hours 30 min"."""
    hours, rest = divmod(minutes, 60)
    parts = [f"{hours} hour{'' if hours == 1 else 's'}"] if hours else []
    if rest or not hours:
        parts.append(f"{rest} min")
    return " ".join(parts)


def format_running(minutes):
    """A clock still running, on Today: 252 as "4 h 12 min"."""
    hours, rest = divmod(minutes, 60)
    return f"{hours} h {rest} min" if hours else f"{rest} min"


def format_job_hours(hours):
    """Hours as the pricebook stores them, such as 4.875, in the same words,
    to the nearest minute: "4 hours 53 min". For showing only."""
    return format_minutes(round_to_nearest(Decimal(hours) * 60, 1))


def format_table_hours(hours):
    """Stored hours in a table or its boxes, to the nearest minute: 6.5 as
    "6:30", 4.875 as "4:53" (decision 0184). For showing only."""
    whole, rest = divmod(round_to_nearest(Decimal(hours) * 60, 1), 60)
    return f"{whole}:{rest:02d}"
