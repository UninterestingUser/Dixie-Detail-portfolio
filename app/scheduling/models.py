"""The scheduling settings, the local copy of the Time Off calendar, and the
records the availability check leaves behind (decision 0056).

Every scheduling rule is a setting, seeded from data/booking-rules.yaml the
first time it is read and changed on the control app's scheduling settings
screen, with change history. A change applies to bookings made after it:
each appointment keeps its own start, setup, service and breakdown minutes
and crew size as booked.
"""

import calendar
import datetime

import yaml
from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models, transaction
from django.utils import timezone
from simple_history.models import HistoricalRecords

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
# Rounding steps divide the hour, so rounding a time up gives the same
# quarter hour in Eastern time as in UTC, on every day of the year.
ROUNDING_CHOICES = [(1, "No rounding"), (5, "5 minutes"), (10, "10 minutes"), (15, "15 minutes"),
                    (20, "20 minutes"), (30, "30 minutes"), (60, "The hour")]
# The first job of a day can start every half hour from the Open time to the
# Latest start (decision 0158).
START_EVERY_MINUTES = 30
# A day holds at most two jobs, of any services, when both fit (decision 0158).
MOST_JOBS_A_DAY = 2
# Who is booking, for the scheduling window (decision 0172): a customer on
# the website, or anyone in the control app.
WEBSITE, CONTROL_APP = "website", "control_app"
WINDOW_NAMES = {WEBSITE: "website scheduling window", CONTROL_APP: "control app scheduling window"}


def add_months(day, months):
    """The same date that many months ahead, or the month's last day when it
    is shorter: Jan 31 plus 1 month is Feb 28 (or 29)."""
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    return datetime.date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def half_hours(first, last):
    """Every half hour from first to last, inclusive, as times."""
    times, minutes = [], first.hour * 60 + first.minute
    while minutes <= last.hour * 60 + last.minute:
        times.append(datetime.time(minutes // 60, minutes % 60))
        minutes += START_EVERY_MINUTES
    return times


WEBSITE_WINDOW_HELP = "How far ahead a customer can book on the website."
CONTROL_APP_WINDOW_HELP = "How far ahead a job can be booked in the control app. A manager can still book past it, with a reason."


def window_spans(amount, unit):
    """(fewest, most) days a window reaches past today, over every date: a
    window in months reaches a different number of days from each date."""
    if unit != SchedulingSettings.WindowUnit.MONTHS:
        return amount, amount
    # Four years hold every pattern of month lengths, leap day included.
    start = datetime.date(2024, 1, 1)
    spans = [(add_months(day, amount) - day).days for day in (start + datetime.timedelta(days=n) for n in range(4 * 366))]
    return min(spans), max(spans)


def window_text(amount, unit):
    """3 months, or 90 days."""
    word = "month" if unit == SchedulingSettings.WindowUnit.MONTHS else "day"
    return f"{amount} {word}{'' if amount == 1 else 's'}"


def parse_time(text):
    return datetime.time.fromisoformat(str(text))


def launch_rules():
    """data/booking-rules.yaml, which seeds the settings."""
    return yaml.safe_load((settings.DATA_DIR / "booking-rules.yaml").read_text())


class SchedulingSettings(models.Model):
    """The one row of numeric scheduling settings (pk 1). The business hours
    and the date exceptions are their own records beside it."""

    class LeadUnit(models.TextChoices):
        HOURS = "hours", "Hours"
        DAYS = "days", "Days"

    class WindowUnit(models.TextChoices):
        DAYS = "days", "Days"
        MONTHS = "months", "Months"

    # Booking policies (decision 0158). Days count whole calendar days in
    # Eastern time; hours count from the moment of booking.
    lead_time = models.PositiveSmallIntegerField(
        help_text="How much notice is required before an appointment? Two days means no same-day or next-day appointments."
    )
    lead_time_unit = models.CharField(max_length=6, choices=LeadUnit.choices, default=LeadUnit.DAYS)
    # Two scheduling windows (decision 0172): customers on the website, and
    # anyone booking in the control app. The control app's is never the
    # shorter. A month is the same date that many months ahead.
    website_window = models.PositiveSmallIntegerField(help_text=WEBSITE_WINDOW_HELP)
    website_window_unit = models.CharField(max_length=6, choices=WindowUnit.choices, default=WindowUnit.DAYS)
    control_app_window = models.PositiveSmallIntegerField(help_text=CONTROL_APP_WINDOW_HELP)
    control_app_window_unit = models.CharField(max_length=6, choices=WindowUnit.choices, default=WindowUnit.DAYS)
    setup_minutes_one_person = models.PositiveSmallIntegerField(help_text="Minutes, divided by the number of people on the job.")
    breakdown_minutes_one_person = models.PositiveSmallIntegerField(help_text="Minutes, divided by the number of people on the job.")
    time_on_site_rounding_minutes = models.PositiveSmallIntegerField(
        choices=ROUNDING_CHOICES, help_text="Total time on site is rounded to the increment selected."
    )
    minimum_gap_minutes = models.PositiveSmallIntegerField(
        help_text=(
            "The minimum time, in minutes, between one job's scheduled end and the next job's scheduled start. "
            "Drive time determines the buffer between jobs, but is never less than the value set here."
        )
    )
    round_start_up_to_minutes = models.PositiveSmallIntegerField(
        choices=ROUNDING_CHOICES, help_text="A later job's earliest start is rounded up to the next step."
    )
    time_off_buffer_minutes = models.PositiveSmallIntegerField(
        help_text="Kept clear before and after a timed Time Off event."
    )
    time_off_check_minutes = models.PositiveSmallIntegerField(help_text="How often the Time Off calendar is copied.")
    stale_copy_warning_minutes = models.PositiveSmallIntegerField(
        help_text="The control app warns when the last Time Off copy is older than this."
    )
    leave_buffer_minutes = models.PositiveSmallIntegerField(
        default=10, help_text="Added to the drive time to set the leave time: the Drive to job block and the time-to-leave alert."
    )
    # The morning drive refresh (decision 0141).
    drive_refresh_time = models.TimeField(
        default=datetime.time(6, 0), help_text="Each morning, today's drive times are measured again with traffic, Eastern."
    )
    drive_change_note_minutes = models.PositiveSmallIntegerField(
        default=10, help_text="A drive that changes by more than this in the morning notes itself on the job."
    )
    # Confirming website bookings from new customers (decision 0112).
    unconfirmed_per_number = models.PositiveSmallIntegerField(
        default=1, help_text="Open unconfirmed bookings one new customer's number may hold. Past it, a booking becomes a request."
    )
    unconfirmed_new_customers = models.PositiveSmallIntegerField(
        default=5, help_text="Open unconfirmed bookings from new customers at once. Past it, a booking becomes a request."
    )
    unconfirmed_banner_hours = models.PositiveSmallIntegerField(
        default=48, help_text="The schedule's banner, and Alerts under Confirm, list unconfirmed jobs that start within this many hours."
    )
    # Assigned to every new booking, from the website or the control app,
    # whoever else qualifies (decision 0107). Seeded by name from
    # data/booking-rules.yaml (staff_assignment.default_staff).
    default_staff = models.ForeignKey(
        "staff.StaffMember", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        help_text="Assigned to every new booking. The crew can still be changed on the job.",
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = "scheduling settings"
        verbose_name_plural = "scheduling settings"

    def __str__(self):
        return "Scheduling settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def earliest_start(self, now):
        """The earliest moment a booking made at now can start: the start of
        the day that many days after today (Eastern), or now plus the hours."""
        if self.lead_time_unit == self.LeadUnit.HOURS:
            return now + datetime.timedelta(hours=self.lead_time)
        day = timezone.localdate(now) + datetime.timedelta(days=self.lead_time)
        return timezone.make_aware(datetime.datetime.combine(day, datetime.time()))

    def first_bookable_date(self, now):
        return timezone.localdate(self.earliest_start(now))

    def window(self, channel):
        """(amount, unit) of the website's or the control app's window."""
        if channel == WEBSITE:
            return self.website_window, self.website_window_unit
        if channel == CONTROL_APP:
            return self.control_app_window, self.control_app_window_unit
        raise ValueError(f"No scheduling window for {channel!r}")

    def last_bookable_date(self, today, channel):
        """The furthest date bookable on the website or in the control app:
        that many days, or months, after today."""
        amount, unit = self.window(channel)
        if unit == self.WindowUnit.MONTHS:
            return add_months(today, amount)
        return today + datetime.timedelta(days=amount)

    def furthest_bookable_date(self, today):
        """The later of the two windows' last dates."""
        return max(self.last_bookable_date(today, WEBSITE), self.last_bookable_date(today, CONTROL_APP))

    @property
    def lead_time_text(self):
        unit = "hour" if self.lead_time_unit == self.LeadUnit.HOURS else "day"
        return f"{self.lead_time} {unit}{'' if self.lead_time == 1 else 's'}"

    def window_text(self, channel):
        return window_text(*self.window(channel))

    @classmethod
    def get(cls):
        """The settings, seeded from data/booking-rules.yaml the first time."""
        found = cls.objects.filter(pk=1).first()
        return found or seed_from_launch_values()


class OpenWeekday(models.Model):
    """One weekday's business hours. The first job of the day can start every
    half hour from opens_at to latest_start; a second job is placed after
    it, ending by closes_at (decision 0158). A closed weekday has no hours."""

    weekday = models.PositiveSmallIntegerField(unique=True, choices=list(enumerate(WEEKDAYS)), help_text="0 is Monday.")
    is_open = models.BooleanField(default=False)
    opens_at = models.TimeField(null=True, blank=True)
    closes_at = models.TimeField(null=True, blank=True)
    # The start time is the arrival time, when setup starts.
    latest_start = models.TimeField(null=True, blank=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["weekday"]

    def __str__(self):
        return WEEKDAYS[self.weekday]


# How far ahead a yearly closure is written out: on the Jobs calendar and in
# the website's build, neither of which can hold "every year" (decision 0192).
REPEATS_AHEAD = datetime.timedelta(days=2 * 365)
# The most days one closure covers, so a yearly one never meets itself.
LONGEST_CLOSURE = 365


class DateException(models.Model):
    """One entry of Closed days (closed-days.md): a date or a range closed all
    day, every year if it repeats, or one date open with different hours, with
    its own Open, Close and Latest start. Read the days it closes through
    closed_days and exceptions_between, never by its date alone."""

    class Kind(models.TextChoices):
        CLOSED = "closed", "Closed all day"
        HOURS = "hours", "Different hours"

    # The first day, or the only one. For a yearly closure, the first year's.
    date = models.DateField(unique=True)
    # The last day of a range, inclusive; empty for one date (decision 0192).
    last_date = models.DateField(null=True, blank=True)
    repeats_yearly = models.BooleanField(default=False)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    opens_at = models.TimeField(null=True, blank=True)
    closes_at = models.TimeField(null=True, blank=True)
    latest_start = models.TimeField(null=True, blank=True)
    # Private: shown in the control app and on the Jobs calendar only.
    reason = models.CharField(max_length=200, blank=True)
    # Public: only the reason, such as Christmas. The website writes the
    # sentence around it (decision 0197).
    customer_note = models.CharField(max_length=120, blank=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["date"]

    def __str__(self):
        return f"{self.date}: {self.get_kind_display().lower()}"

    def occurrences(self, first=None, last=None):
        """[(first day, last day)] of each time it happens that touches first
        to last, in order. A yearly one needs last, or it never ends; Feb 29
        falls on Feb 28 in a year without one."""
        length = (self.last_date or self.date) - self.date
        if not self.repeats_yearly:
            spans = [(self.date, self.date + length)]
        else:
            from_year = max(self.date.year, first.year - 1) if first else self.date.year
            spans = []
            for year in range(from_year, last.year + 1):
                start = add_months(self.date, 12 * (year - self.date.year))
                end = self.last_date and add_months(self.last_date, 12 * (year - self.date.year))
                spans.append((start, end or start))
        return [(start, end) for start, end in spans if (first is None or end >= first) and (last is None or start <= last)]

    def next_occurrence(self, today):
        """(first day, last day) under way on today or next, or None when it is over."""
        # A yearly one happens again within a year and a day of any date.
        found = self.occurrences(today, max(today, self.date) + datetime.timedelta(days=367))
        return found[0] if found else None


def closed_days(first=None, last=None):
    """{date: DateException} of every day the Closed days list closes from
    first to last, each day of a range and of a yearly repeat. With no last,
    a yearly one reaches REPEATS_AHEAD. Where two cover a day, the one that
    started first has it."""
    found = {}
    today = first or timezone.localdate()
    for closure in DateException.objects.filter(kind=DateException.Kind.CLOSED).order_by("date"):
        until = last or (today + REPEATS_AHEAD if closure.repeats_yearly else None)
        for start, end in closure.occurrences(first, until):
            day, end = max(start, first or start), min(end, last or end)
            while day <= end:
                found.setdefault(day, closure)
                day += datetime.timedelta(days=1)
    return found


def exceptions_between(first, last):
    """{date: DateException} from first to last: the dates with different
    hours and the closed days. A closed day wins over different hours."""
    hours = DateException.objects.filter(kind=DateException.Kind.HOURS, date__gte=first, date__lte=last)
    return {**{row.date: row for row in hours}, **closed_days(first, last)}


class TimeOffEvent(models.Model):
    """The local copy of one event that blocks time: an event on the Dixie
    Detail Time Off calendar, or one added to the Jobs calendar by hand
    (decision 0057). The calendar sync fills it (calendars.sync). An all-day
    event closes every date from first_date to last_date; a timed event
    blocks only its own time, plus the buffer setting."""

    class Calendar(models.TextChoices):
        TIME_OFF = "time_off", "Time Off"
        JOBS = "jobs", "Jobs, added by hand"

    calendar = models.CharField(max_length=10, choices=Calendar.choices, default=Calendar.TIME_OFF)
    event_id = models.CharField(max_length=200)
    summary = models.CharField(max_length=300, blank=True)
    all_day = models.BooleanField(default=False)
    first_date = models.DateField(null=True, blank=True)
    last_date = models.DateField(null=True, blank=True, help_text="The last date covered, inclusive.")
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    # The event's page in Google Calendar, for the schedule's detail screen (decision 0167).
    link = models.URLField(max_length=1000, blank=True)
    copied_at = models.DateTimeField()

    class Meta:
        ordering = ["first_date", "starts_at"]
        constraints = [models.UniqueConstraint(fields=["calendar", "event_id"], name="one_copy_per_calendar_event")]

    def __str__(self):
        return self.summary or self.event_id


class RuleOverride(models.Model):
    """A manager booking or moving a job outside the scheduling rules in the
    control app, or adding an add-on that doesn't go with its service: the
    rules broken, as the warning named them, and the reason. The website can
    never override."""

    class Action(models.TextChoices):
        BOOKED = "booked", "Booked"
        MOVED = "moved", "Moved"
        CHANGED = "changed", "Services changed"
        # An add-on that doesn't go with the job's service (decision 0106).
        ADD_ONS = "add_ons", "Add-on outside the rules"

    appointment = models.ForeignKey("appointments.Appointment", on_delete=models.CASCADE, related_name="rule_overrides")
    action = models.CharField(max_length=10, choices=Action.choices, default=Action.BOOKED)
    # The start the job was booked or moved to, outside the rules.
    start = models.DateTimeField(null=True, blank=True)
    # The alert's lines, such as "Sunday is a closed day".
    rules_broken = ArrayField(models.CharField(max_length=300))
    reason = models.TextField()
    made_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    made_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-made_at"]

    def __str__(self):
        return f"Override on {self.appointment}"


class SettingsChange(models.Model):
    """One save of the scheduling settings that left booked jobs outside the
    new rules. Its affected jobs wait for the owner to keep or reschedule."""

    summary = models.CharField(max_length=300)
    made_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    made_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-made_at"]

    def __str__(self):
        return self.summary


class AffectedJob(models.Model):
    """A booked job a settings change left outside the rules, and the owner's
    choice. Keeping it changes nothing; rescheduling is done on the job's own
    screen, and is recorded when the job is moved or canceled."""

    class Choice(models.TextChoices):
        KEEP = "keep", "Kept as booked"
        RESCHEDULED = "rescheduled", "Rescheduled"
        CANCELED = "canceled", "Canceled"

    change = models.ForeignKey(SettingsChange, on_delete=models.CASCADE, related_name="affected_jobs")
    appointment = models.ForeignKey("appointments.Appointment", on_delete=models.CASCADE, related_name="settings_reviews")
    rules_broken = ArrayField(models.CharField(max_length=300))
    choice = models.CharField(max_length=12, choices=Choice.choices, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["appointment__scheduled_start"]
        constraints = [models.UniqueConstraint(fields=["change", "appointment"], name="one_review_per_change_and_job")]

    def __str__(self):
        return f"{self.appointment}: {self.get_choice_display() or 'waiting'}"


def launch_default_staff_name(rules=None):
    """The name data/booking-rules.yaml gives as the default staff, or ""."""
    return (((rules or launch_rules()).get("staff_assignment") or {}).get("default_staff") or "").strip()


def launch_default_staff(rules=None, staff_model=None):
    """The active staff member data/booking-rules.yaml names as the default
    staff, matched by name ignoring case, or None. staff_model is for a
    migration's historical model."""
    if staff_model is None:
        from staff.models import StaffMember as staff_model
    name = launch_default_staff_name(rules)
    return staff_model.objects.filter(name__iexact=name, active=True).order_by("pk").first() if name else None


@transaction.atomic
def seed_from_launch_values():
    """Create the settings and the business hours from
    data/booking-rules.yaml, where they do not exist yet."""
    rules = launch_rules()
    gap = rules["gap_between_jobs"]
    time_off = rules["calendars"]["time_off"]
    row, _ = SchedulingSettings.objects.get_or_create(pk=1, defaults={
        "lead_time": rules["lead_time"]["amount"],
        "lead_time_unit": rules["lead_time"]["unit"],
        "website_window": rules["website_scheduling_window"]["amount"],
        "website_window_unit": rules["website_scheduling_window"]["unit"],
        "control_app_window": rules["control_app_scheduling_window"]["amount"],
        "control_app_window_unit": rules["control_app_scheduling_window"]["unit"],
        "setup_minutes_one_person": rules["setup_minutes_one_person"],
        "breakdown_minutes_one_person": rules["breakdown_minutes_one_person"],
        "time_on_site_rounding_minutes": rules["time_on_site_rounding_minutes"],
        "minimum_gap_minutes": gap["minimum_minutes"],
        "round_start_up_to_minutes": gap["round_start_up_to_minutes"],
        "time_off_buffer_minutes": time_off["timed_event_buffer_minutes"],
        "time_off_check_minutes": time_off["check_every_minutes"],
        "stale_copy_warning_minutes": time_off["stale_copy_warning_minutes"],
        "leave_buffer_minutes": rules["time_to_leave_alert"]["buffer_minutes"],
        "drive_refresh_time": datetime.time.fromisoformat(rules["time_to_leave_alert"]["morning_refresh_time"]),
        "drive_change_note_minutes": rules["time_to_leave_alert"]["note_change_over_minutes"],
        "unconfirmed_per_number": rules["new_customer_confirmation"]["unconfirmed_per_number"],
        "unconfirmed_new_customers": rules["new_customer_confirmation"]["unconfirmed_new_customers"],
        "unconfirmed_banner_hours": rules["new_customer_confirmation"]["banner_hours"],
        "default_staff": launch_default_staff(rules),
    })
    for number, name in enumerate(WEEKDAYS):
        hours = rules["business_hours"].get(name) or {}
        is_open = bool(hours)
        OpenWeekday.objects.get_or_create(weekday=number, defaults={
            "is_open": is_open,
            "opens_at": parse_time(hours["open"]) if is_open else None,
            "closes_at": parse_time(hours["close"]) if is_open else None,
            "latest_start": parse_time(hours["latest_start"]) if is_open else None,
        })
    return row
