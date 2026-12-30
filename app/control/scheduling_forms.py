"""Forms for the scheduling settings screen."""

import datetime
import re

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from core.formats import DASH, button_clock
from scheduling.models import CONTROL_APP, LONGEST_CLOSURE, WEBSITE, DateException, SchedulingSettings, closed_days, window_spans, window_text

# The two scheduling windows (decision 0172): (amount field, unit field, channel).
WINDOWS = [("website_window", "website_window_unit", WEBSITE), ("control_app_window", "control_app_window_unit", CONTROL_APP)]
POLICY_FIELDS = ["lead_time", "lead_time_unit", "website_window", "website_window_unit", "control_app_window", "control_app_window_unit"]


def time_input():
    return forms.TimeInput(format="%H:%M", attrs={"type": "time"})


def half_hour_choices():
    """Every half hour of the day, as ("08:30", "8:30 AM")."""
    return [("", "Pick a time")] + [
        (f"{minutes // 60:02d}:{minutes % 60:02d}", datetime.time(minutes // 60, minutes % 60).strftime("%-I:%M %p"))
        for minutes in range(0, 24 * 60, 30)
    ]


class HalfHourField(forms.TypedChoiceField):
    """A time picked from every half hour of the day. A stored time off the
    half hour is offered too, so it shows as it is."""

    def __init__(self, **kwargs):
        super().__init__(choices=half_hour_choices(), coerce=datetime.time.fromisoformat, empty_value=None, required=False, **kwargs)

    def prepare_value(self, value):
        return value.strftime("%H:%M") if isinstance(value, datetime.time) else value

    def keep(self, value):
        """Offer a stored time that isn't on the half hour."""
        if isinstance(value, datetime.time) and value.minute % 30:
            text = value.strftime("%H:%M")
            blank, *times = self.choices
            self.choices = [blank, *sorted([*times, (text, value.strftime("%-I:%M %p"))])]


def check_hours(form, cleaned, needed):
    """Open before Close, and the Latest start from Open to before Close."""
    opens, closes, latest = cleaned.get("opens_at"), cleaned.get("closes_at"), cleaned.get("latest_start")
    if not needed:
        return
    if opens is None or closes is None:
        form.add_error("closes_at", "Pick the Open and Close times.")
    elif opens >= closes:
        form.add_error("closes_at", "Close comes after Open.")
    if latest is None:
        form.add_error("latest_start", "Pick the latest start.")
    elif opens and closes and not opens <= latest < closes:
        form.add_error("latest_start", "The latest start is from the Open time to before Close.")


def hours_words(opens_at, closes_at, latest_start):
    """ "8:00–6:00 · latest start 9:00": a day's hours in a list, with no AM or PM."""
    return f"{button_clock(opens_at)}{DASH}{button_clock(closes_at)} · latest start {button_clock(latest_start)}"


def reach(window):
    return "reaches" if window[0] == 1 else "reach"


class SchedulingSettingsForm(forms.ModelForm):
    class Meta:
        model = SchedulingSettings
        fields = [
            *POLICY_FIELDS,
            "setup_minutes_one_person", "breakdown_minutes_one_person", "time_on_site_rounding_minutes",
            "minimum_gap_minutes", "round_start_up_to_minutes",
            "time_off_buffer_minutes", "time_off_check_minutes", "stale_copy_warning_minutes",
            "leave_buffer_minutes", "drive_refresh_time", "drive_change_note_minutes", "default_staff",
            "unconfirmed_per_number", "unconfirmed_new_customers", "unconfirmed_banner_hours",
        ]
        # Digits only: a number keypad, and nothing but digits accepted.
        digits = {"inputmode": "numeric", "pattern": "[0-9]*"}
        widgets = {
            "drive_refresh_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "lead_time": forms.TextInput(attrs=digits),
            "website_window": forms.TextInput(attrs=digits),
            "control_app_window": forms.TextInput(attrs=digits),
        }
        # A short name and a few words under it (decision 0183), in place of the
        # models' longer help, which the Django admin still shows.
        labels = {
            "lead_time": "Lead time",
            "lead_time_unit": "Lead time in",
            "website_window": "Website window",
            "website_window_unit": "Website window in",
            "control_app_window": "App window",
            "control_app_window_unit": "App window in",
            "setup_minutes_one_person": "Setup",
            "breakdown_minutes_one_person": "Breakdown",
            "time_on_site_rounding_minutes": "Round to",
            "minimum_gap_minutes": "Shortest gap",
            "round_start_up_to_minutes": "Round start to",
            "time_off_buffer_minutes": "Buffer",
            "time_off_check_minutes": "Check every",
            "stale_copy_warning_minutes": "Warn after",
            "leave_buffer_minutes": "Extra time",
            "drive_refresh_time": "Recheck drives at",
            "drive_change_note_minutes": "Note changes over",
            "default_staff": "Staff",
            "unconfirmed_per_number": "Per number",
            "unconfirmed_new_customers": "In all",
            "unconfirmed_banner_hours": "Alert within",
        }
        help_texts = {
            "lead_time": "Minimum notice to book",
            "lead_time_unit": "",
            "website_window": "How far ahead customers book",
            "website_window_unit": "",
            "control_app_window": "How far ahead you book",
            "control_app_window_unit": "",
            "setup_minutes_one_person": "Minutes, split between the crew",
            "breakdown_minutes_one_person": "Minutes, split between the crew",
            "time_on_site_rounding_minutes": "Rounds total time on site",
            "minimum_gap_minutes": "Minutes; a longer drive wins",
            "round_start_up_to_minutes": "Rounds a second job’s start up",
            "time_off_buffer_minutes": "Minutes kept clear around Time Off",
            "time_off_check_minutes": "Minutes between calendar checks",
            "stale_copy_warning_minutes": "Minutes without a check",
            "leave_buffer_minutes": "Minutes added to the drive",
            "drive_refresh_time": "Each morning, with traffic",
            "drive_change_note_minutes": "Minutes a drive must change",
            "default_staff": "Assigned to every new job",
            "unconfirmed_per_number": "Unconfirmed jobs one number can hold",
            "unconfirmed_new_customers": "Unconfirmed jobs held at once",
            "unconfirmed_banner_hours": "Hours before the job",
        }

    # The folds of the screen: each one's name and the fields inside it.
    FOLDS = {
        "limits": ("Limits", POLICY_FIELDS),
        "setup": ("Setup and breakdown", ["setup_minutes_one_person", "breakdown_minutes_one_person", "time_on_site_rounding_minutes"]),
        "between": ("Between jobs", ["minimum_gap_minutes", "round_start_up_to_minutes"]),
        "leaving": ("Leaving", ["leave_buffer_minutes", "drive_refresh_time", "drive_change_note_minutes"]),
        "new_customers": ("New customers", ["unconfirmed_per_number", "unconfirmed_new_customers", "unconfirmed_banner_hours"]),
        "time_off": ("Time Off", ["time_off_buffer_minutes", "time_off_check_minutes", "stale_copy_warning_minutes"]),
        "default_staff": ("Default staff", ["default_staff"]),
    }

    def folds(self):
        """{fold: its name, its current value in a few words, and whether a
        mistake is inside it}. After a refused save the values are the ones
        typed, except where the mistake is."""
        now = self.instance
        lead = "hour" if now.lead_time_unit == now.LeadUnit.HOURS else "day"
        values = {
            "limits": f"{now.lead_time}-{lead} lead · {window_text(now.website_window, now.website_window_unit)}",
            "setup": f"{now.setup_minutes_one_person} + {now.breakdown_minutes_one_person} min",
            "between": f"{now.minimum_gap_minutes} min",
            "leaving": f"{now.leave_buffer_minutes} min early",
            "new_customers": f"Hold up to {now.unconfirmed_new_customers}",
            "time_off": f"Every {now.time_off_check_minutes} min",
            "default_staff": now.default_staff.name if now.default_staff else "Nobody",
        }
        return {
            fold: {"name": name, "value": values[fold], "wrong": any(field in self.errors for field in fields)}
            for fold, (name, fields) in self.FOLDS.items()
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from staff.models import StaffMember

        self.fields["default_staff"].queryset = StaffMember.objects.filter(active=True).order_by("name")
        self.fields["default_staff"].empty_label = "Nobody"
        for name in ("lead_time", "website_window", "control_app_window"):
            self.fields[name].error_messages["invalid"] = "Enter digits only, such as 2."

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("time_on_site_rounding_minutes") == 0:
            self.add_error("time_on_site_rounding_minutes", "Pick a step.")
        for amount, _, _ in WINDOWS:
            if cleaned.get(amount) == 0:
                self.add_error(amount, "The window is at least 1.")
        if self.errors:
            return cleaned
        # Each window must reach past the lead time.
        policies = SchedulingSettings(**{name: cleaned[name] for name in POLICY_FIELDS})
        now = timezone.now()
        for amount, _, channel in WINDOWS:
            if policies.last_bookable_date(timezone.localdate(now), channel) < policies.first_bookable_date(now):
                self.add_error(amount, "The window ends before the lead time allows a booking.")
        if not self.errors:
            self.check_control_app_reaches_the_website(cleaned)
        return cleaned

    def check_control_app_reaches_the_website(self, cleaned):
        """The control app's window reaches at least as far as the website's,
        from every date: in the same unit, at least the same number; in days
        against months, a month count's shortest reach against the longest."""
        website = (cleaned["website_window"], cleaned["website_window_unit"])
        control = (cleaned["control_app_window"], cleaned["control_app_window_unit"])
        fewest, most = window_spans(*control)[0], window_spans(*website)[1]
        mixed = website[1] != control[1]
        if (fewest < most) if mixed else (control[0] < website[0]):
            message = f"The control app window can't be shorter than the website window, {window_text(*website)}."
            months = SchedulingSettings.WindowUnit.MONTHS
            if mixed and control[1] == months:
                message += f" From some dates {window_text(*control)} {reach(control)} only {fewest} days ahead."
            elif mixed and website[1] == months:
                message += f" From some dates the website's {window_text(*website)} {reach(website)} {most} days ahead."
            self.add_error("control_app_window", message)


class WeekdayForm(forms.Form):
    """One day of the business hours: open or closed, Open, Close and the
    Latest start, each picked from every half hour."""

    is_open = forms.BooleanField(required=False, label="Open")
    opens_at = HalfHourField(label="Open")
    closes_at = HalfHourField(label="Close")
    latest_start = HalfHourField(label="Latest start")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        is_open = self["is_open"].value()
        for name in ("opens_at", "closes_at", "latest_start"):
            self.fields[name].keep(self.initial.get(name))
            # A closed day's times are grayed out (app.js turns them on with the day).
            if not is_open:
                self.fields[name].widget.attrs["disabled"] = True

    def clean(self):
        cleaned = super().clean()
        check_hours(self, cleaned, cleaned.get("is_open"))
        return cleaned

    def summary(self):
        """The day in a line: "8:00–6:00 · latest start 9:00", or Closed."""
        if self.errors:
            return "Check the hours"
        if not self["is_open"].value():
            return "Closed"
        hours = self.cleaned_data if self.is_bound else self.initial
        return hours_words(hours["opens_at"], hours["closes_at"], hours["latest_start"])


class DateExceptionForm(forms.ModelForm):
    """One entry of Closed days: a closed date or range, or one date with
    different hours, which has no last day, repeat or customer note."""

    opens_at = HalfHourField(label="Open")
    closes_at = HalfHourField(label="Close")
    latest_start = HalfHourField(label="Latest start")

    class Meta:
        model = DateException
        fields = ["date", "last_date", "repeats_yearly", "kind", "opens_at", "closes_at", "latest_start", "reason", "customer_note"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "last_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "repeats_yearly": forms.CheckboxInput(attrs={"class": "switch", "role": "switch"}),
            "kind": forms.RadioSelect,
        }
        labels = {"last_date": "Last day", "repeats_yearly": "Repeat every year", "reason": "Private reason", "customer_note": "Reason for customers"}
        help_texts = {
            "last_date": "Only for more than one day.",
            "reason": "Shown on Price & book, such as Thanksgiving.",
            "customer_note": "Such as Christmas. The website writes the sentence.",
        }

    def __init__(self, *args, form_id="closed-day", **kwargs):
        """The controls sit in the Closed days fold, inside the settings
        form, and belong to a form of their own by its id."""
        super().__init__(*args, auto_id=f"id_{form_id}_%s", **kwargs)
        self.form_id = form_id
        self.fields["kind"].choices = DateException.Kind.choices
        self.fields["kind"].initial = DateException.Kind.CLOSED
        for name in ("opens_at", "closes_at", "latest_start"):
            self.fields[name].keep(self.initial.get(name))
        for field in self.fields.values():
            field.widget.attrs["form"] = form_id

    def clean_customer_note(self):
        """Only the reason, when the whole phrase is typed out of habit."""
        return re.sub(r"^closed for(\s+|$)", "", self.cleaned_data["customer_note"], flags=re.IGNORECASE)

    def clean_date(self):
        """A new entry starts today or later. One already on the list keeps
        its first day, which has passed for a range under way or a yearly one."""
        date = self.cleaned_data["date"]
        if date < timezone.localdate() and not self.instance.pk:
            raise ValidationError("Pick today or a later date.")
        return date

    def clean(self):
        cleaned = super().clean()
        date, last = cleaned.get("date"), cleaned.get("last_date")
        if cleaned.get("kind") == DateException.Kind.HOURS:
            check_hours(self, cleaned, True)
            cleaned["last_date"], cleaned["repeats_yearly"], cleaned["customer_note"] = None, False, ""
            closure = closed_days(date, date).get(date) if date else None
            if closure and closure.pk != self.instance.pk:
                self.add_error("date", "Another entry closes that date.")
            elif date and date < timezone.localdate():
                self.add_error("date", "Pick today or a later date.")
            return cleaned
        cleaned["opens_at"] = cleaned["closes_at"] = cleaned["latest_start"] = None
        if not date or self.errors:
            return cleaned
        if last == date:
            cleaned["last_date"] = last = None
        if last and last < date:
            self.add_error("last_date", "The last day comes after the first.")
        elif last and (last - date).days >= LONGEST_CLOSURE:
            self.add_error("last_date", "Pick a last day within a year.")
        elif not cleaned.get("repeats_yearly") and (last or date) < timezone.localdate():
            self.add_error("last_date" if last else "date", "Pick today or a later date.")
        return cleaned
